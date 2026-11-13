"""安全监测路由：环境数据上报、总览、报警列表"""
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.database import get_db
from app.core.deps import get_current_user, require_roles, effective_mine
from app.models.user import User
from app.models.safety import SafetyMetric
from app.models.alert import Alert
from app.schemas.safety import (
    SafetyReportRequest, AlertHandleRequest,
    SafetyMetricCreate, SafetyMetricUpdate, AlertCreate, AlertUpdate,
)
from app.schemas.common import ok, page_result
from app.services.renumber import renumber_by_time
from app.services import safety_refresh

router = APIRouter(prefix="/safety", tags=["安全监测"])

_guard = require_roles("admin", "safety")


@router.post("/report")
def report(
    body: SafetyReportRequest,
    db: Session = Depends(get_db),
    user: User = Depends(_guard),
):
    """环境监测数据上报（需安全监测角色；非 admin 强制归属到自身所属矿山）"""
    metric = SafetyMetric(
        mine_id=effective_mine(user, body.mine_id),
        zone_code=body.zone_code,
        metric_type=body.metric_type,
        metric_value=body.metric_value,
        unit=body.unit,
        collect_time=body.collect_time,
    )
    db.add(metric)
    db.commit()
    db.refresh(metric)
    # 超限自动生成报警
    limit = safety_refresh.ALERT_THRESHOLDS.get(body.metric_type)
    if limit and float(body.metric_value) > limit:
        alert = Alert(
            mine_id=effective_mine(user, body.mine_id),
            alert_type=f"{body.metric_type}超限",
            level=3,
            content=f"{body.zone_code} {body.metric_type}={body.metric_value}{body.unit or ''} 超过限值 {limit}",
            zone_code=body.zone_code,
            alert_time=datetime.utcnow(),
        )
        db.add(alert)
        db.commit()
    # 编号规则：按采集时间倒序重排，最新记录成为 ID=1
    renumber_by_time(db, SafetyMetric, "collect_time")
    renumber_by_time(db, Alert, "alert_time")
    # 容量上限：任何写入口都不得让监测记录超过 3000 条，超出按采集时间删最旧
    safety_refresh.trim_metrics(db)
    return ok({"id": db.query(SafetyMetric).order_by(SafetyMetric.id).first().id})


@router.get("/overview")
def overview(
    mine_id: int | None = None,
    zone: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(_guard),
):
    """安全监测总览：环境实时指标 + 历史曲线 + 最近报警"""
    em = effective_mine(user, mine_id)
    q = db.query(SafetyMetric)
    if em is not None:
        q = q.filter(SafetyMetric.mine_id == em)
    if zone:
        q = q.filter(SafetyMetric.zone_code == zone)
    latest = q.order_by(desc(SafetyMetric.collect_time)).limit(200).all()

    # 各指标阈值：超过为超标(2)，达到 70% 为预警(1)，否则正常(0)
    limits = {"瓦斯": (0.7, 1.0), "一氧化碳": (16.8, 24.0), "粉尘": (2.8, 4.0)}

    # environment：每类指标取最新一条
    env_map = {}
    for m in latest:
        if m.metric_type not in env_map:
            env_map[m.metric_type] = m
    key_alias = {"瓦斯": "gas", "一氧化碳": "co", "粉尘": "dust", "水位": "water",
                 "温度": "temp", "湿度": "humidity", "氧气": "o2"}
    environment = {}
    for mtype, m in env_map.items():
        key = key_alias.get(mtype, mtype)
        val = float(m.metric_value)
        lo, hi = limits.get(mtype, (None, None))
        status = 0
        if hi is not None:
            status = 2 if val > hi else (1 if val >= lo else 0)
        environment[key] = val
        environment[f"{key}_status"] = status
    # 未采集的常见指标补默认值
    for k, default in [("temp", 22.5), ("humidity", 45.0), ("o2", 20.8)]:
        environment.setdefault(k, default)
        environment.setdefault(f"{k}_status", 0)

    # env_history：按类型取最近 20 个点组成时间序列
    history_types = [("gas", "瓦斯"), ("co", "一氧化碳"), ("dust", "粉尘"), ("temp", None)]
    all_times = sorted({m.collect_time for m in latest}, reverse=True)[:20]
    all_times = sorted(all_times)
    env_history = {"times": [t.strftime("%H:%M") for t in all_times]}
    for key, mtype in history_types:
        if mtype is None:
            # 无温度传感器时用模拟平稳曲线
            env_history[key] = [22.5 for _ in all_times]
            continue
        by_time = {m.collect_time: float(m.metric_value) for m in latest if m.metric_type == mtype}
        env_history[key] = [by_time.get(t, 0) for t in all_times]

    metrics = [
        {
            "id": m.id, "zone_code": m.zone_code, "metric_type": m.metric_type,
            "metric_value": float(m.metric_value), "unit": m.unit,
            "collect_time": m.collect_time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        for m in latest[:50]
    ]
    alerts_q = db.query(Alert)
    if em is not None:
        alerts_q = alerts_q.filter(Alert.mine_id == em)
    if zone:
        alerts_q = alerts_q.filter(Alert.zone_code == zone)
    recent_alerts = alerts_q.order_by(desc(Alert.created_at)).limit(10).all()
    alert_list = [
        {
            "id": a.id, "alert_type": a.alert_type, "level": a.level,
            "content": a.content, "status": a.status, "zone_code": a.zone_code,
            "alert_time": a.alert_time.strftime("%Y-%m-%d %H:%M:%S") if a.alert_time else None,
        }
        for a in recent_alerts
    ]
    # 数据更新时间 = 最新一条监测数据的采集时间（无数据则取当前时间）
    last_time = max((m.collect_time for m in latest), default=None)
    return ok({
        "metrics": metrics,
        "environment": environment,
        "env_history": env_history,
        "recent_alerts": alert_list,
        "updated_at": (last_time or datetime.now()).strftime("%Y-%m-%d %H:%M:%S"),
    })


@router.get("/alerts")
def alerts(
    status_filter: int | None = Query(default=None, alias="status"),
    mine_id: int | None = None,
    zone: str | None = None,
    page: int = 1,
    page_size: int = 20,
    db: Session = Depends(get_db),
    user: User = Depends(_guard),
):
    """安全报警列表"""
    em = effective_mine(user, mine_id)
    q = db.query(Alert)
    if status_filter is not None:
        q = q.filter(Alert.status == status_filter)
    if em is not None:
        q = q.filter(Alert.mine_id == em)
    if zone:
        q = q.filter(Alert.zone_code == zone)
    total = q.count()
    # ID 已按「最新=1」编码时间顺序，固定按 ID 升序（1→N）= 时间由新到旧
    rows = q.order_by(Alert.id).offset((page - 1) * page_size).limit(page_size).all()
    items = [
        {
            "id": a.id, "mine_id": a.mine_id, "alert_type": a.alert_type, "level": a.level,
            "content": a.content, "status": a.status, "handler_id": a.handler_id,
            "zone_code": a.zone_code,
            "alert_time": a.alert_time.strftime("%Y-%m-%d %H:%M:%S") if a.alert_time else None,
            "created_at": a.created_at.strftime("%Y-%m-%d %H:%M:%S") if a.created_at else None,
        }
        for a in rows
    ]
    return page_result(items, total, page, page_size)


@router.put("/alerts/{alert_id}/handle")
def handle_alert(
    alert_id: int,
    body: AlertHandleRequest,
    db: Session = Depends(get_db),
    user=Depends(_guard),
):
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        return ok(None, "报警不存在")
    alert.status = body.status
    alert.handler_id = user.id
    db.commit()
    return ok({"id": alert.id, "status": alert.status})


# ============ 报警的增删改 ============


@router.post("/alerts")
def create_alert(
    body: AlertCreate,
    db: Session = Depends(get_db),
    user: User = Depends(_guard),
):
    """手动登记报警（非 admin 强制归属到自身所属矿山）"""
    alert = Alert(
        mine_id=effective_mine(user, body.mine_id),
        alert_type=body.alert_type,
        level=body.level,
        content=body.content,
        zone_code=body.zone_code,
        alert_time=datetime.utcnow(),
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    # 编号规则：按报警时间倒序重排，最新报警成为 ID=1
    renumber_by_time(db, Alert, "alert_time")
    return ok({"id": db.query(Alert).order_by(Alert.id).first().id})


@router.put("/alerts/{alert_id}")
def update_alert(
    alert_id: int,
    body: AlertUpdate,
    db: Session = Depends(get_db),
    _=Depends(_guard),
):
    """编辑报警（类型/级别/内容/状态）"""
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="报警不存在")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(alert, k, v)
    db.commit()
    db.refresh(alert)
    return ok({"id": alert.id, "status": alert.status})


@router.delete("/alerts/{alert_id}")
def delete_alert(
    alert_id: int,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    """删除报警"""
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="报警不存在")
    db.delete(alert)
    db.commit()
    # 删除后重新连续编号（1→N 不留空号）
    renumber_by_time(db, Alert, "alert_time")
    return ok({"message": "报警已删除"})


# ============ 环境指标的增删改查 ============


@router.get("/metrics")
def list_metrics(
    mine_id: int | None = None,
    zone_code: str | None = None,
    metric_type: str | None = None,
    page: int = 1,
    page_size: int = 20,
    db: Session = Depends(get_db),
    user: User = Depends(_guard),
):
    """环境监测指标分页列表"""
    em = effective_mine(user, mine_id)
    q = db.query(SafetyMetric)
    if em is not None:
        q = q.filter(SafetyMetric.mine_id == em)
    if zone_code:
        q = q.filter(SafetyMetric.zone_code == zone_code)
    if metric_type:
        q = q.filter(SafetyMetric.metric_type == metric_type)
    total = q.count()
    # ID 为自增主键，固定按 ID 升序（1→N）
    rows = q.order_by(SafetyMetric.id).offset((page - 1) * page_size).limit(page_size).all()
    items = [
        {
            "id": m.id, "mine_id": m.mine_id, "zone_code": m.zone_code,
            "metric_type": m.metric_type, "metric_value": float(m.metric_value),
            "unit": m.unit, "source": m.source or "manual",
            "collect_time": m.collect_time.strftime("%Y-%m-%d %H:%M:%S") if m.collect_time else None,
        }
        for m in rows
    ]
    return page_result(items, total, page, page_size)


@router.post("/metrics")
def create_metric(
    body: SafetyMetricCreate,
    db: Session = Depends(get_db),
    user: User = Depends(_guard),
):
    """新增环境指标（超限同样自动生成报警；非 admin 强制归属到自身所属矿山）"""
    metric = SafetyMetric(
        mine_id=effective_mine(user, body.mine_id),
        zone_code=body.zone_code,
        metric_type=body.metric_type,
        metric_value=body.metric_value,
        unit=body.unit,
        collect_time=body.collect_time or datetime.utcnow(),
    )
    db.add(metric)
    db.commit()
    db.refresh(metric)

    limit = safety_refresh.ALERT_THRESHOLDS.get(body.metric_type)
    if limit and float(body.metric_value) > limit:
        db.add(Alert(
            mine_id=effective_mine(user, body.mine_id),
            alert_type=f"{body.metric_type}超限",
            level=3,
            content=f"{body.zone_code} {body.metric_type}={body.metric_value}{body.unit or ''} 超过限值 {limit}",
            zone_code=body.zone_code,
            alert_time=datetime.utcnow(),
        ))
        db.commit()
    # 编号规则：按采集时间倒序重排，最新记录成为 ID=1
    renumber_by_time(db, SafetyMetric, "collect_time")
    renumber_by_time(db, Alert, "alert_time")
    # 容量上限：任何写入口都不得让监测记录超过 3000 条，超出按采集时间删最旧
    safety_refresh.trim_metrics(db)
    return ok({"id": db.query(SafetyMetric).order_by(SafetyMetric.id).first().id})


@router.put("/metrics/{metric_id}")
def update_metric(
    metric_id: int,
    body: SafetyMetricUpdate,
    db: Session = Depends(get_db),
    _=Depends(_guard),
):
    """编辑环境指标"""
    metric = db.query(SafetyMetric).filter(SafetyMetric.id == metric_id).first()
    if not metric:
        raise HTTPException(status_code=404, detail="指标记录不存在")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(metric, k, v)
    db.commit()
    db.refresh(metric)
    return ok({"id": metric.id})


@router.delete("/metrics/{metric_id}")
def delete_metric(
    metric_id: int,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    """删除环境指标"""
    metric = db.query(SafetyMetric).filter(SafetyMetric.id == metric_id).first()
    if not metric:
        raise HTTPException(status_code=404, detail="指标记录不存在")
    db.delete(metric)
    db.commit()
    return ok({"message": "指标记录已删除"})


# ============ 每日自动刷新与 3000 条容量上限 ============


@router.get("/refresh-status", summary="查询监测数据自动刷新状态")
def get_refresh_status(_=Depends(_guard)):
    """开关、每日时间、批量、上限、当前/自动生成条数、上次与下次刷新时间。"""
    return ok(safety_refresh.refresh_status())


@router.post("/refresh", summary="刷新监测数据（当日批次补跑，幂等）")
def refresh_now(
    force: bool = Query(False, description="true=强制再生成一批演示数据，仅 admin 可用"),
    db: Session = Depends(get_db),
    user: User = Depends(_guard),
):
    """普通刷新不会新增记录：当天已有批次就跳过，只做上限裁剪与列表重载。

    force=true 才生成一批，专门用于演示「超过 3000 条删最旧」，
    且仅 admin 可用，避免安全员误点把演示数据越刷越多。
    """
    if force and user.role != "admin":
        raise HTTPException(status_code=403, detail="只有管理员可以生成演示数据")
    result = safety_refresh.refresh_daily(db, run_type="manual", force=force)
    message = "今日已刷新过，未新增记录" if result.get("skipped") else "监测数据已生成一批"
    if result.get("alerts_created"):
        message += f"，新增 {result['alerts_created']} 条超限报警"
    return ok(result, message)
