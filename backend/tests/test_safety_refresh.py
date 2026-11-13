"""安全监测「每日自动刷新 + 3000 条上限」测试

服务层用独立内存库验证裁剪顺序、幂等与容量；
接口层用 TestClient 验证状态查询、手动触发、权限与来源标记。
"""
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.database import Base
from app.models import Mine, SafetyMetric, SafetyRefreshLog
from app.models.alert import Alert
from app.services import safety_refresh


@pytest.fixture
def iso_db():
    """独立内存库，避免污染 conftest 的共享测试库。"""
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autocommit=False, autoflush=False)()
    session.add(Mine(mine_code="T-MINE", mine_name="测试矿", mine_type="煤矿", status=0))
    session.commit()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _add(session, when, source="manual", value="0.50"):
    session.add(SafetyMetric(
        mine_id=1, zone_code="采区A", metric_type="瓦斯",
        metric_value=Decimal(value), unit="%",
        collect_time=when, source=source,
    ))


# ---------- 服务层：上限裁剪 ----------

def test_trim_removes_oldest_by_collect_time(iso_db):
    """超过上限时，删的一定是采集时间最旧的记录，且 ID 重排为 1..N。"""
    base = datetime(2026, 1, 1, 0, 0, 0)
    for i in range(12):
        _add(iso_db, base + timedelta(hours=i), source="auto" if i < 6 else "manual")
    iso_db.commit()

    removed = safety_refresh.trim_metrics(iso_db, limit=8)
    assert removed == 4

    rows = iso_db.query(SafetyMetric).order_by(SafetyMetric.collect_time).all()
    assert len(rows) == 8
    assert [r.collect_time for r in rows] == [base + timedelta(hours=i) for i in range(4, 12)]
    ids = sorted(r.id for r in rows)
    assert ids == list(range(1, 9))
    # 最新时间对应 ID=1
    newest = iso_db.query(SafetyMetric).order_by(SafetyMetric.collect_time.desc()).first()
    assert newest.id == 1


def test_trim_same_time_prefers_auto_over_manual(iso_db):
    """同一采集时刻才用来源做次级排序：优先删自动数据，保留人工录入。"""
    t = datetime(2026, 3, 1, 8, 0, 0)
    for _ in range(3):
        _add(iso_db, t, source="auto")
    for _ in range(3):
        _add(iso_db, t, source="manual")
    iso_db.commit()

    assert safety_refresh.trim_metrics(iso_db, limit=3) == 3
    assert {r.source for r in iso_db.query(SafetyMetric).all()} == {"manual"}


def test_trim_noop_when_below_limit(iso_db):
    t = datetime(2026, 3, 1, 8, 0, 0)
    for i in range(3):
        _add(iso_db, t + timedelta(minutes=i))
    iso_db.commit()
    assert safety_refresh.trim_metrics(iso_db, limit=3000) == 0
    assert iso_db.query(func.count(SafetyMetric.id)).scalar() == 3


# ---------- 服务层：每日刷新 ----------

def test_refresh_daily_is_idempotent(iso_db):
    """同一天自动刷新只生成一批；重启/重复调用不会把数据翻倍。"""
    r1 = safety_refresh.refresh_daily(iso_db, run_type="auto", batch=5)
    assert r1["skipped"] is False and r1["created"] == 5
    assert iso_db.query(func.count(SafetyMetric.id)).scalar() == 5

    r2 = safety_refresh.refresh_daily(iso_db, run_type="auto", batch=5)
    assert r2["skipped"] is True and r2["created"] == 0
    assert iso_db.query(func.count(SafetyMetric.id)).scalar() == 5
    assert iso_db.query(func.count(SafetyRefreshLog.id)).scalar() == 1
    assert {m.source for m in iso_db.query(SafetyMetric).all()} == {"auto"}


def test_manual_refresh_without_force_is_idempotent(iso_db):
    """普通「刷新数据」当天只补跑一次；只有 force 才会再生成一批。

    防止把「刷新」按钮做成点一次加 40 条的误操作。
    """
    r1 = safety_refresh.refresh_daily(iso_db, run_type="manual", batch=5)
    r2 = safety_refresh.refresh_daily(iso_db, run_type="manual", batch=5)
    assert r1["skipped"] is False and r1["created"] == 5
    assert r2["skipped"] is True and r2["created"] == 0
    assert r2["total_after"] == 5
    assert iso_db.query(func.count(SafetyMetric.id)).scalar() == 5
    assert iso_db.query(func.count(SafetyRefreshLog.id)).scalar() == 1

    r3 = safety_refresh.refresh_daily(iso_db, run_type="manual", force=True, batch=5)
    assert r3["skipped"] is False and r3["created"] == 5
    assert iso_db.query(func.count(SafetyMetric.id)).scalar() == 10


def test_force_refresh_keeps_rows_within_cap(iso_db, monkeypatch):
    """手动连续触发也不会突破上限，且日志记录清理条数。"""
    monkeypatch.setattr(settings, "SAFETY_METRIC_MAX_ROWS", 6)
    results = [
        safety_refresh.refresh_daily(iso_db, run_type="manual", force=True, batch=5)
        for _ in range(3)
    ]
    assert iso_db.query(func.count(SafetyMetric.id)).scalar() == 6
    assert any(r["deleted"] > 0 for r in results)
    assert iso_db.query(func.count(SafetyRefreshLog.id)).scalar() == 3
    assert iso_db.query(SafetyRefreshLog).order_by(SafetyRefreshLog.id.desc()).first().total_after == 6


# ---------- 服务层：每批自动生成报警 ----------

def test_daily_batch_creates_over_limit_metrics_and_alerts(iso_db):
    """每批按配置挑几条改成超限数据，并同步写入未处理报警。"""
    expected = min(safety_refresh.alert_batch_size(), 5)
    r = safety_refresh.refresh_daily(iso_db, run_type="auto", batch=5)
    assert r["created"] == 5
    assert r["alerts_created"] == expected

    alerts = iso_db.query(Alert).all()
    assert len(alerts) == expected
    assert all(a.status == 0 and a.level == 3 for a in alerts)
    assert all(a.content.startswith(safety_refresh.AUTO_ALERT_PREFIX) for a in alerts)

    over = [
        m for m in iso_db.query(SafetyMetric).all()
        if m.metric_type in safety_refresh.ALERT_THRESHOLDS
        and float(m.metric_value) > safety_refresh.ALERT_THRESHOLDS[m.metric_type]
    ]
    assert len(over) == expected


def test_alerts_not_duplicated_on_repeated_refresh(iso_db):
    """当日重复刷新 / 服务重启补跑不会重复插报警。"""
    r1 = safety_refresh.refresh_daily(iso_db, run_type="auto", batch=5)
    r2 = safety_refresh.refresh_daily(iso_db, run_type="auto", batch=5)
    assert r2["skipped"] is True and r2["alerts_created"] == 0
    assert iso_db.query(func.count(Alert.id)).scalar() == r1["alerts_created"]


def test_auto_alerts_capped_without_touching_manual_alerts(iso_db, monkeypatch):
    """自动报警超上限时只删最旧的自动报警，种子/人工上报的报警不受影响。"""
    monkeypatch.setattr(settings, "SAFETY_REFRESH_ALERTS", 2)
    monkeypatch.setattr(settings, "SAFETY_ALERT_MAX_ROWS", 3)
    iso_db.add(Alert(
        mine_id=1, alert_type="瓦斯超限", level=3,
        content="人工上报报警", status=0,
        alert_time=datetime(2020, 1, 1),
    ))
    iso_db.commit()

    for _ in range(3):
        safety_refresh.refresh_daily(iso_db, run_type="manual", force=True, batch=5)

    marked = Alert.content.like(f"{safety_refresh.AUTO_ALERT_PREFIX}%")
    assert iso_db.query(func.count(Alert.id)).filter(marked).scalar() == 3
    assert iso_db.query(Alert).filter(Alert.content == "人工上报报警").count() == 1


# ---------- 接口层 ----------

def test_refresh_status_endpoint_fields(client, auth_header):
    r = client.get("/api/v1/safety/refresh-status", headers=auth_header)
    assert r.status_code == 200
    d = r.json()["data"]
    for key in (
        "enabled", "refresh_time", "batch_size", "max_rows", "current_rows",
        "auto_rows", "refreshed_today", "last_refresh", "next_refresh_at",
        "today_batches", "last_auto_refresh",
        "alert_batch_size", "alert_max_rows", "auto_alert_rows",
    ):
        assert key in d
    assert d["max_rows"] == 3000
    assert d["current_rows"] <= 3000
    # 未登录不可查看
    assert client.get("/api/v1/safety/refresh-status").status_code == 401


def test_manual_refresh_endpoint_and_role_guard(client, auth_header):
    # 默认刷新是幂等的：连点两次，第二次绝不新增记录
    r1 = client.post("/api/v1/safety/refresh", headers=auth_header)
    r2 = client.post("/api/v1/safety/refresh", headers=auth_header)
    assert r1.status_code == 200 and r2.status_code == 200
    d1, d2 = r1.json()["data"], r2.json()["data"]
    assert d2["skipped"] is True and d2["created"] == 0
    assert d2["total_after"] == d1["total_after"]
    assert d2["run_type"] == "manual"

    # 只有显式 force=true 才生成一批（前端「生成一批数据」按钮）
    r3 = client.post("/api/v1/safety/refresh?force=true", headers=auth_header)
    assert r3.status_code == 200
    d3 = r3.json()["data"]
    assert d3["skipped"] is False and d3["created"] > 0
    assert d3["total_after"] <= 3000
    assert d3["run_type"] == "manual"
    assert "alerts_created" in d3 and "alerts_deleted" in d3

    status = client.get("/api/v1/safety/refresh-status", headers=auth_header).json()["data"]
    assert status["current_rows"] == d3["total_after"]
    assert status["last_refresh"]["run_type"] == "manual"
    assert status["today_batches"] >= 2

    # dispatcher 无安全监测权限：状态与两种刷新都应被拒绝
    login = client.post("/api/v1/auth/login", json={"username": "dispatcher", "password": "disp123"})
    assert login.status_code == 200
    h = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    assert client.get("/api/v1/safety/refresh-status", headers=h).status_code == 403
    assert client.post("/api/v1/safety/refresh", headers=h).status_code == 403
    assert client.post("/api/v1/safety/refresh?force=true", headers=h).status_code == 403

    # 安全员可以普通刷新，但不能强制造演示数据
    s_login = client.post("/api/v1/auth/login", json={"username": "safety", "password": "safety123"})
    assert s_login.status_code == 200
    sh = {"Authorization": "Bearer " + s_login.json()["data"]["access_token"]}
    assert client.post("/api/v1/safety/refresh", headers=sh).status_code == 200
    assert client.post("/api/v1/safety/refresh?force=true", headers=sh).status_code == 403


def test_manual_metric_is_marked_manual(client, auth_header):
    """页面手工新增的记录标记 manual，不会被误认成自动刷新数据。"""
    r = client.post("/api/v1/safety/metrics", headers=auth_header, json={
        "mine_id": 1, "zone_code": "采区A", "metric_type": "瓦斯",
        "metric_value": 0.42, "unit": "%",
    })
    assert r.status_code == 200
    items = client.get(
        "/api/v1/safety/metrics", headers=auth_header,
        params={"page": 1, "page_size": 5},
    ).json()["data"]["list"]
    assert items
    assert items[0]["source"] == "manual"


def test_report_over_limit_uses_shared_threshold(client, auth_header):
    """上报接口改用共用阈值后，超限仍会自动生成一条报警。"""
    before = client.get("/api/v1/safety/alerts", headers=auth_header).json()["data"]["total"]
    r = client.post("/api/v1/safety/report", headers=auth_header, json={
        "mine_id": 1, "zone_code": "采区A", "metric_type": "瓦斯",
        "metric_value": 1.25, "unit": "%",
        "collect_time": "2026-11-10T00:00:00",
    })
    assert r.status_code == 200
    after = client.get("/api/v1/safety/alerts", headers=auth_header).json()["data"]["total"]
    assert after == before + 1
