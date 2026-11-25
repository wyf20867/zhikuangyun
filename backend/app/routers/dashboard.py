"""运营看板路由：矿山运营总览"""
from datetime import date, datetime, timedelta
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.database import get_db
from app.core.deps import get_current_user, effective_mine
from app.models.user import User
from app.models.mine import Mine
from app.models.alert import Alert
from app.models.operation import OperationTask
from app.models.personnel import PersonnelTrack
from app.models.production import ProductionPlan
from app.schemas.common import ok
from app.services.production import advance_plans

router = APIRouter(prefix="/dashboard", tags=["运营看板"])


@router.get("/overview")
def overview(
    mine_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """矿山运营看板总览（非 admin 强制只看自身所属矿山）"""
    em = effective_mine(user, mine_id)
    mine = db.query(Mine).filter(Mine.id == em).first() if em is not None else db.query(Mine).first()
    mine_name = mine.mine_name if mine else "—"

    today = date.today()
    seven_days_ago = today - timedelta(days=6)

    # 安全天数：最近一次「真实」严重报警距今天数。
    # 自动刷新服务每天生成的模拟超限报警带 [自动监测] 前缀，属于演示数据，
    # 若计入会把连续安全生产天数清零（今天生成 → 天数=0）。这里排除掉，
    # 只按种子/人工上报的真实事故计算，避免大屏出现「0 天」。
    real_alert = db.query(Alert).filter(Alert.level == 3)
    real_alert = real_alert.filter(
        (Alert.content.is_(None)) | (~Alert.content.like('[自动监测]%'))
    )
    if em is not None:
        real_alert = real_alert.filter(Alert.mine_id == em)
    last_alert = real_alert.order_by(Alert.alert_time.desc()).first()
    if last_alert and last_alert.alert_time:
        safety_days = (datetime.utcnow().date() - last_alert.alert_time.date()).days
    else:
        safety_days = 365

    # 井下人数：与人员定位页"实时位置"同口径 = 有定位记录的 distinct 工号
    pos_q = db.query(PersonnelTrack.worker_id).distinct()
    if em is not None:
        pos_q = pos_q.join(User, PersonnelTrack.worker_id == User.id).filter(User.mine_id == em)
    underground_workers = pos_q.count()

    # 进行中作业任务
    task_q = db.query(OperationTask).filter(OperationTask.status == 1)
    if em is not None:
        task_q = task_q.filter(OperationTask.mine_id == em)
    active_tasks = task_q.count()

    # 本月产量（当月 1 号至今的计划合计；先推进进度，保证实际产量为最新）
    month_start = today.replace(day=1)
    month_q = db.query(ProductionPlan).filter(ProductionPlan.plan_date >= month_start)
    if em is not None:
        month_q = month_q.filter(ProductionPlan.mine_id == em)
    month_plans = month_q.all()
    advance_plans(month_plans, db)
    month_plan_output = sum(float(p.plan_output) for p in month_plans)
    month_actual_output = sum(float(p.actual_output or 0) for p in month_plans)

    # 未处理报警
    alert_q = db.query(Alert).filter(Alert.status == 0)
    if em is not None:
        alert_q = alert_q.filter(Alert.mine_id == em)
    pending_alerts = alert_q.count()

    # 报警级别统计：统计全部报警，与图表标题「报警级别统计」口径一致。
    # 原来按 created_at >= 今天-6天 过滤，但演示库是静态种子数据，日期一过窗口
    # 就只剩最后批量写入的那批「严重」报警，提示/一般被全部过滤 → 图上只有一根柱；
    # 再往后所有级别都会变成 0。这里改为全量按级别聚合，结果稳定且不会误导。
    alert_base_q = db.query(Alert)
    if em is not None:
        alert_base_q = alert_base_q.filter(Alert.mine_id == em)
    alert_stat_map = {1: 0, 2: 0, 3: 0}
    for lv, cnt in (
        alert_base_q.with_entities(Alert.level, func.count(Alert.id))
        .group_by(Alert.level)
        .all()
    ):
        if lv in alert_stat_map:
            alert_stat_map[lv] = cnt
    alert_stat = [
        {"name": "提示", "value": alert_stat_map[1]},
        {"name": "一般", "value": alert_stat_map[2]},
        {"name": "严重", "value": alert_stat_map[3]},
    ]

    # 产量趋势（近7天）
    prod_q = db.query(ProductionPlan).filter(ProductionPlan.plan_date >= seven_days_ago)
    if em is not None:
        prod_q = prod_q.filter(ProductionPlan.mine_id == em)
    by_date = {str(p.plan_date): p for p in prod_q.all()}
    dates = []
    plan_outputs = []
    actual_outputs = []
    cur = seven_days_ago
    while cur <= today:
        ds = str(cur)
        dates.append(ds)
        p = by_date.get(ds)
        plan_outputs.append(float(p.plan_output) if p else 0)
        actual_outputs.append(float(p.actual_output) if p else 0)
        cur += timedelta(days=1)

    return ok({
        "mine_name": mine_name,
        "safety_days": safety_days,
        "safe_days": safety_days,
        "total_workers_underground": underground_workers,
        "underground_count": underground_workers,
        "active_tasks": active_tasks,
        "month_plan_output": month_plan_output,
        "month_actual_output": month_actual_output,
        "plan_output": month_plan_output,
        "actual_output": month_actual_output,
        "pending_alerts": pending_alerts,
        "alert_trend": [{"date": d, "plan": p, "actual": a} for d, p, a in zip(dates, plan_outputs, actual_outputs)],
        "output_trend": {"dates": dates, "plan": plan_outputs, "actual": actual_outputs},
        "trend": {"dates": dates, "plan": plan_outputs, "actual": actual_outputs},
        "alert_stat": alert_stat,
        "alert_stats": {
            "info": alert_stat_map[1],
            "warning": alert_stat_map[2],
            "danger": alert_stat_map[3],
        },
        "recent_alerts": [
            {
                "id": a.id, "alert_type": a.alert_type, "level": a.level,
                "zone": "", "message": a.content or a.alert_type,
                "occurred_at": a.alert_time.strftime("%Y-%m-%d %H:%M:%S") if a.alert_time else None,
                "status": a.status,
            }
            for a in alert_base_q.order_by(Alert.created_at.desc()).limit(8).all()
        ],
    })
