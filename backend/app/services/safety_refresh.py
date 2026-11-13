"""安全监测数据「每日自动刷新 + 容量上限」服务

需求对应：
- 每天自动生成一批模拟采集记录，让安全监测页的数据保持更新；
- 每批按配置挑若干条改成超限数据，同步写入 t_alert，让报警列表一起滚动更新；
- t_safety_metric 最多保留 3000 条，超出时严格按采集时间删除最旧的记录
  （同一时刻才优先删自动数据，保护用户手工录入的演示记录）；
- 自动报警单独设保留上限，只清理自动批次产生的，不碰种子数据与用户上报的报警；
- 无论从哪个入口写入（自动刷新 / 页面新增 / 上报接口），都不允许超过上限。

实现要点：
- 幂等：t_safety_refresh_log 记录每天 auto 批次，服务重启不会重复生成数据或报警；
- 补跑：服务在刷新时间点之后才启动（或停机跨天）时，启动检查会立即补当天批次；
- 调度：标准库守护线程，不引入 APScheduler/Celery 等新依赖，随应用生命周期启停；
- 时间：统一使用服务器本地时间（Asia/Shanghai），配置 SAFETY_REFRESH_TIME。
"""
from __future__ import annotations

import logging
import random
import threading
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import case, desc, func
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models.alert import Alert
from app.models.mine import Mine
from app.models.safety import SafetyMetric
from app.models.safety_refresh import SafetyRefreshLog
from app.services.renumber import renumber_by_time

logger = logging.getLogger(__name__)

# 与 safety.py 的 /report、/metrics 两个写入口共用同一份阈值，避免两处硬编码漂移
ALERT_THRESHOLDS = {"瓦斯": 1.0, "一氧化碳": 24.0, "粉尘": 4.0}
ALERT_METRIC_UNITS = {"瓦斯": "%", "一氧化碳": "ppm", "粉尘": "mg/m³"}
# 自动批次报警的内容前缀：既是页面上「演示数据」的标识，也是清理时区分来源的依据
AUTO_ALERT_PREFIX = "[自动监测] "

# 常规采集值域均低于阈值；超限记录由 _build_rows 单独改写生成
METRIC_SPECS = [
    ("瓦斯", "%", 0.10, 0.85),
    ("一氧化碳", "ppm", 1.0, 18.0),
    ("粉尘", "mg/m³", 0.3, 3.5),
    ("水位", "m", 0.05, 0.55),
    ("温度", "°C", 18.0, 28.0),
    ("湿度", "%", 35.0, 70.0),
]
ZONES = ["采区A", "采区B", "主巷道", "回风巷", "主溜井"]

_CHECK_INTERVAL_SECONDS = 30
_run_lock = threading.Lock()
_stop_event = threading.Event()
_scheduler_thread: threading.Thread | None = None


def max_rows() -> int:
    """记录上限，至少 1 条，防止误配置成 0 把表清空。"""
    try:
        return max(1, int(settings.SAFETY_METRIC_MAX_ROWS))
    except (TypeError, ValueError):
        return 3000


def alert_batch_size() -> int:
    """每批生成几条超限报警；配置非法或为负时关闭，上限 50 防止刷屏。"""
    try:
        return max(0, min(50, int(settings.SAFETY_REFRESH_ALERTS)))
    except (TypeError, ValueError):
        return 0


def max_alerts() -> int:
    """自动报警保留上限，至少 1 条。"""
    try:
        return max(1, int(settings.SAFETY_ALERT_MAX_ROWS))
    except (TypeError, ValueError):
        return 200


def trim_alerts(db: Session, limit: int | None = None) -> int:
    """把自动批次报警裁到上限，按报警时间删最旧，返回删除条数。

    只处理 content 带 AUTO_ALERT_PREFIX 的记录：init_db 的种子报警、
    用户通过 /report 与 /metrics 上报产生的报警一律不动。
    调用方在删除后需自行 renumber_by_time(db, Alert, "alert_time")。
    """
    cap = limit if limit is not None else max_alerts()
    marked = Alert.content.like(f"{AUTO_ALERT_PREFIX}%")
    total = db.query(func.count(Alert.id)).filter(marked).scalar() or 0
    overflow = total - cap
    if overflow <= 0:
        return 0

    old_ids = [
        row[0]
        for row in db.query(Alert.id)
        .filter(marked)
        .order_by(Alert.alert_time.asc(), Alert.id.desc())
        .limit(overflow)
        .all()
    ]
    if not old_ids:
        return 0
    db.query(Alert).filter(Alert.id.in_(old_ids)).delete(synchronize_session=False)
    db.commit()
    return len(old_ids)


def trim_metrics(db: Session, limit: int | None = None, renumber: bool = True) -> int:
    """把监测记录裁到上限以内，返回删除条数。

    删除顺序：严格按 collect_time 升序（最旧优先）；同一时刻才优先删
    自动生成的（source='auto'），避免把用户手工录入的记录刷掉。
    删除后重建连续编号，保持「最新=ID 1」的项目列表规则。
    """
    cap = limit if limit is not None else max_rows()
    total = db.query(func.count(SafetyMetric.id)).scalar() or 0
    overflow = total - cap
    if overflow <= 0:
        return 0

    same_time_priority = case((SafetyMetric.source == "auto", 0), else_=1)
    old_ids = [
        row[0]
        for row in db.query(SafetyMetric.id)
        .order_by(
            SafetyMetric.collect_time.asc(),   # 第一优先：最旧的先删
            same_time_priority.asc(),          # 同一时刻：自动数据先删
            SafetyMetric.id.desc(),
        )
        .limit(overflow)
        .all()
    ]
    if not old_ids:
        return 0
    db.query(SafetyMetric).filter(SafetyMetric.id.in_(old_ids)).delete(synchronize_session=False)
    db.commit()
    if renumber:
        renumber_by_time(db, SafetyMetric, "collect_time")
    return len(old_ids)


def _build_rows(
    db: Session, batch: int, alert_count: int = 0
) -> tuple[list[SafetyMetric], list[SafetyMetric]]:
    """按矿山生成一批「过去 24 小时」分散采样的模拟记录。

    返回 (全部记录, 被改成超限值的记录)。超限记录是本批次里挑出来的，
    不是额外追加，所以记录总数、容量上限与 created_count 的口径都不变；
    它们同时是 t_alert 的数据来源，两边能对得上。

    采集时间沿用项目的 UTC 口径（safety.py / init_db.py 都用 datetime.utcnow()），
    保证与手工录入的记录在同一时间轴上，按采集时间重排 ID 时不会错乱；
    「每天几点刷新 / 今天是哪天」仍按服务器本地时间判定。
    """
    mines = db.query(Mine).all()
    if not mines:
        return [], []
    now = datetime.utcnow()
    rows: list[SafetyMetric] = []
    for mine in mines:
        for _ in range(batch):
            mtype, unit, low, high = random.choice(METRIC_SPECS)
            rows.append(
                SafetyMetric(
                    mine_id=mine.id,
                    zone_code=random.choice(ZONES),
                    metric_type=mtype,
                    metric_value=Decimal(str(round(random.uniform(low, high), 2))),
                    unit=unit,
                    collect_time=now - timedelta(minutes=random.randint(1, 1440)),
                    source="auto",
                )
            )

    over: list[SafetyMetric] = []
    n = min(max(0, alert_count), len(rows))
    if n:
        specs = list(ALERT_THRESHOLDS.items())
        # 均匀取样，避免多条报警全落在同一个矿山
        for i, metric in enumerate([rows[j * len(rows) // n] for j in range(n)]):
            name, limit = specs[i % len(specs)]
            metric.metric_type = name
            metric.unit = ALERT_METRIC_UNITS[name]
            metric.metric_value = Decimal(str(round(limit * random.uniform(1.05, 1.60), 2)))
            # 报警对应的是刚采到的数据，放在最近几分钟；裁剪时不会被当作最旧先删掉
            metric.collect_time = now - timedelta(minutes=random.randint(1, 10))
            over.append(metric)
    return rows, over


def _make_alerts(metrics: list[SafetyMetric]) -> list[Alert]:
    """把超限监测记录转成未处理报警，格式与 /report 自动生成的报警保持一致。"""
    return [
        Alert(
            mine_id=m.mine_id,
            alert_type=f"{m.metric_type}超限",
            level=3,
            content=(
                f"{AUTO_ALERT_PREFIX}{m.zone_code} {m.metric_type}="
                f"{m.metric_value}{m.unit or ''} 超过限值 {ALERT_THRESHOLDS[m.metric_type]}"
            ),
            zone_code=m.zone_code,
            status=0,
            alert_time=datetime.utcnow(),
        )
        for m in metrics
    ]


def refresh_daily(
    db: Session,
    run_type: str = "auto",
    force: bool = False,
    batch: int | None = None,
) -> dict:
    """执行一批刷新；当日已刷新过则默认跳过（force 才会再生成一批）。

    语义区分（对应前端两个按钮）：
    - 「刷新数据」= 不带 force：只补跑当天缺失的批次 + 裁剪超限 + 重载列表，
      重复点击不会往库里塞数据，这是普通用户理解的「刷新」；
    - 「生成一批数据」= force=True：显式再生成一批，仅用于演示容量上限与报警生成，
      由路由层限制只有 admin 能调用。

    每批同时按 SAFETY_REFRESH_ALERTS 生成若干条超限数据与未处理报警；
    只在真正生成批次时写报警，跳过（当日已刷新）时不会再插，保证幂等。

    返回摘要：{skipped, reason, created, deleted, alerts_created, alerts_deleted,
              total_after, run_type, run_date}
    """
    with _run_lock:
        today = date.today()
        if not force:
            done_q = db.query(SafetyRefreshLog.id).filter(
                SafetyRefreshLog.run_date == today
            )
            # 自动调度只认 auto 批次；手动「刷新」当天已有任何批次即视为已刷新
            if run_type == "auto":
                done_q = done_q.filter(SafetyRefreshLog.run_type == "auto")
            if done_q.first():
                # 即使没有新数据，也顺手兜底一次上限裁剪（正常入口已裁剪，这里只是保底）
                deleted = trim_metrics(db, renumber=False)
                if deleted:
                    renumber_by_time(db, SafetyMetric, "collect_time")
                return {
                    "skipped": True,
                    "reason": (
                        "今日已自动刷新"
                        if run_type == "auto"
                        else "今日已刷新过，未新增记录；需要造数据请用「生成一批数据」"
                    ),
                    "created": 0,
                    "deleted": deleted,
                    "alerts_created": 0,
                    "alerts_deleted": 0,
                    "total_after": db.query(func.count(SafetyMetric.id)).scalar() or 0,
                    "run_type": run_type,
                    "run_date": today.isoformat(),
                }

        try:
            size = int(batch if batch is not None else settings.SAFETY_REFRESH_BATCH)
        except (TypeError, ValueError):
            size = 40
        size = max(1, min(size, 1000))

        rows, over = _build_rows(db, size, alert_batch_size())
        created = 0
        alerts_created = 0
        if rows:
            db.add_all(rows)
            alerts = _make_alerts(over)
            if alerts:
                db.add_all(alerts)
                alerts_created = len(alerts)
            db.commit()
            created = len(rows)

        # 生成后统一裁剪 + 重排编号：只做一次全表重写，避免 3000 行反复扫。
        deleted = trim_metrics(db, renumber=False)
        if created or deleted:
            renumber_by_time(db, SafetyMetric, "collect_time")

        # 自动报警单独按上限裁剪，删完重排一次，保持「最新=ID 1」的列表顺序。
        alerts_deleted = trim_alerts(db)
        if alerts_created or alerts_deleted:
            renumber_by_time(db, Alert, "alert_time")

        total_after = db.query(func.count(SafetyMetric.id)).scalar() or 0
        log = SafetyRefreshLog(
            run_date=today,
            run_type=run_type,
            created_count=created,
            deleted_count=deleted,
            total_after=total_after,
            note=None if rows else "无可用矿山，未生成数据",
            # 显式写本地时间：SQLite 的 CURRENT_TIMESTAMP 是 UTC，
            # 会让「上次刷新」与按本地时间显示的「下次刷新」差 8 小时。
            executed_at=datetime.now(),
        )
        db.add(log)
        db.commit()
        return {
            "skipped": False,
            "reason": None,
            "created": created,
            "deleted": deleted,
            "alerts_created": alerts_created,
            "alerts_deleted": alerts_deleted,
            "total_after": total_after,
            "run_type": run_type,
            "run_date": today.isoformat(),
        }


def refresh_status() -> dict:
    """给前端状态条用：开关、时间、批量、上限、当前条数、上次/下次刷新。"""
    db = SessionLocal()
    try:
        hour, minute = settings.safety_refresh_hm
        now = datetime.now()
        scheduled = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        today = date.today()

        current_rows = db.query(func.count(SafetyMetric.id)).scalar() or 0
        last = (
            db.query(SafetyRefreshLog)
            .order_by(desc(SafetyRefreshLog.executed_at), desc(SafetyRefreshLog.id))
            .first()
        )
        auto_done = (
            db.query(func.count(SafetyRefreshLog.id))
            .filter(
                SafetyRefreshLog.run_date == today,
                SafetyRefreshLog.run_type == "auto",
            )
            .scalar()
            or 0
        ) > 0
        today_batches = (
            db.query(func.count(SafetyRefreshLog.id))
            .filter(SafetyRefreshLog.run_date == today)
            .scalar()
            or 0
        )
        last_auto = (
            db.query(SafetyRefreshLog)
            .filter(SafetyRefreshLog.run_type == "auto")
            .order_by(desc(SafetyRefreshLog.executed_at), desc(SafetyRefreshLog.id))
            .first()
        )

        def _brief(log: SafetyRefreshLog | None) -> dict | None:
            if not log:
                return None
            return {
                "run_type": log.run_type,
                "created_count": log.created_count,
                "deleted_count": log.deleted_count,
                "total_after": log.total_after,
                "executed_at": log.executed_at.strftime("%Y-%m-%d %H:%M:%S")
                if log.executed_at else None,
            }

        if settings.SAFETY_REFRESH_ENABLED:
            if now >= scheduled and auto_done:
                nxt = scheduled + timedelta(days=1)
            elif now >= scheduled:
                nxt = now  # 已过点但当天还没跑，后台线程会立即补跑
            else:
                nxt = scheduled
        else:
            nxt = None

        return {
            "enabled": bool(settings.SAFETY_REFRESH_ENABLED),
            "refresh_time": f"{hour:02d}:{minute:02d}",
            "batch_size": int(settings.SAFETY_REFRESH_BATCH),
            "max_rows": max_rows(),
            "current_rows": current_rows,
            "auto_rows": db.query(func.count(SafetyMetric.id))
            .filter(SafetyMetric.source == "auto").scalar() or 0,
            "alert_batch_size": alert_batch_size(),
            "alert_max_rows": max_alerts(),
            "auto_alert_rows": db.query(func.count(Alert.id))
            .filter(Alert.content.like(f"{AUTO_ALERT_PREFIX}%")).scalar() or 0,
            "refreshed_today": auto_done,
            "today_batches": today_batches,
            "last_refresh": _brief(last),
            "last_auto_refresh": _brief(last_auto),
            "next_refresh_at": nxt.strftime("%Y-%m-%d %H:%M:%S") if nxt else None,
        }
    finally:
        db.close()


def _tick() -> None:
    """一次调度检查：常驻裁剪 + 到点生成（幂等由 refresh_daily 保证）。"""
    db = SessionLocal()
    try:
        # 即使关闭了自动生成，也保证任何途径写入后不超上限
        trim_metrics(db)
        if trim_alerts(db):
            renumber_by_time(db, Alert, "alert_time")
        if not settings.SAFETY_REFRESH_ENABLED:
            return
        hour, minute = settings.safety_refresh_hm
        now = datetime.now()
        scheduled = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if now < scheduled:
            return
        # CATCH_UP=false 时只允许在准点附近执行，避免停机数天后启动补跑历史批次
        if not settings.SAFETY_REFRESH_CATCH_UP and now - scheduled > timedelta(minutes=2):
            return
        result = refresh_daily(db, run_type="auto")
        if not result.get("skipped"):
            logger.info(
                "[safety-refresh] 每日刷新完成 created=%s deleted=%s alerts=%s total=%s",
                result["created"], result["deleted"],
                result["alerts_created"], result["total_after"],
            )
    except Exception:  # noqa: BLE001
        logger.exception("[safety-refresh] 调度执行失败，下个周期重试")
    finally:
        db.close()


def _loop() -> None:
    # 启动后稍稍等一下，让 lifespan 的建表/预热先完成
    if _stop_event.wait(2):
        return
    _tick()
    while not _stop_event.wait(_CHECK_INTERVAL_SECONDS):
        _tick()


def start_scheduler() -> None:
    """在 FastAPI lifespan 启动时调用：先按上限清理，再拉起守护线程。"""
    global _scheduler_thread
    _stop_event.clear()

    db = SessionLocal()
    try:
        removed = trim_metrics(db)
        if removed:
            logger.info("[safety-refresh] 启动清理历史超限记录 %s 条", removed)
        removed_alerts = trim_alerts(db)
        if removed_alerts:
            renumber_by_time(db, Alert, "alert_time")
            logger.info("[safety-refresh] 启动清理超限自动报警 %s 条", removed_alerts)
    except Exception:  # noqa: BLE001
        logger.exception("[safety-refresh] 启动清理失败")
    finally:
        db.close()

    if _scheduler_thread and _scheduler_thread.is_alive():
        return
    _scheduler_thread = threading.Thread(
        target=_loop, name="safety-daily-refresh", daemon=True
    )
    _scheduler_thread.start()


def stop_scheduler() -> None:
    """在 FastAPI lifespan 关闭时调用。"""
    _stop_event.set()
    if _scheduler_thread and _scheduler_thread.is_alive():
        _scheduler_thread.join(timeout=2)
