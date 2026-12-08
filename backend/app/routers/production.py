"""生产调度路由：产量计划、产量统计

业务规则（进度引擎）在 app/services/production.py，本层只做校验与响应包装。
"""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc
from fastapi import HTTPException

from app.database import get_db
from app.core.deps import get_current_user, require_roles, effective_mine
from app.models.user import User
from app.models.production import ProductionPlan
from app.schemas.production import ProductionPlanCreate, ProductionPlanUpdate
from app.schemas.common import ok, page_result
from app.services.production import apply_progress, advance_plans
from app.services.renumber import renumber_by_time

router = APIRouter(prefix="/production", tags=["生产调度"])

_guard = require_roles("admin", "dispatcher")


def _ensure_one_shift_per_day(
    db: Session, mine_id: int, plan_date: date, exclude_id: int | None = None
) -> None:
    """同一矿山同一天只允许一条产量计划，早/中/夜班不能同时存在"""
    q = db.query(ProductionPlan).filter(
        ProductionPlan.mine_id == mine_id,
        ProductionPlan.plan_date == plan_date,
    )
    if exclude_id is not None:
        q = q.filter(ProductionPlan.id != exclude_id)
    if q.first():
        raise HTTPException(status_code=400, detail=f"{plan_date} 已有产量计划，一天只能有一班")


@router.post("/plans")
def create_plan(
    body: ProductionPlanCreate,
    db: Session = Depends(get_db),
    user: User = Depends(_guard),
):
    """创建产量计划（非 admin 强制归属到自身所属矿山；一天只允许一班）"""
    mine_id = effective_mine(user, body.mine_id)
    _ensure_one_shift_per_day(db, mine_id, body.plan_date)
    plan = ProductionPlan(
        mine_id=mine_id,
        plan_date=body.plan_date,
        plan_output=body.plan_output,
        shift=body.shift,
    )
    # 实际产量/状态由进度引擎统一初始化（创建当天完成率 0% → 待执行）
    apply_progress(plan)
    db.add(plan)
    db.commit()
    db.refresh(plan)
    # 编号规则：按计划日期倒序重排，最新日期的这条成为 ID=1
    renumber_by_time(db, ProductionPlan, "plan_date")
    new_id = (
        db.query(ProductionPlan)
        .filter(ProductionPlan.plan_date == plan.plan_date)
        .order_by(ProductionPlan.id)
        .first()
        .id
    )
    return ok({"id": new_id, "plan_date": str(plan.plan_date)})


@router.put("/plans/{plan_id}")
def update_plan(
    plan_id: int,
    body: ProductionPlanUpdate,
    db: Session = Depends(get_db),
    _=Depends(_guard),
):
    """编辑产量计划（仅矿山/日期/计划产量/班次可改；实际产量与状态由进度引擎维护）"""
    plan = db.query(ProductionPlan).filter(ProductionPlan.id == plan_id).first()
    if not plan:
        raise HTTPException(status_code=404, detail="计划不存在")
    mine_id = body.mine_id if body.mine_id is not None else plan.mine_id
    plan_date = body.plan_date if body.plan_date is not None else plan.plan_date
    _ensure_one_shift_per_day(db, mine_id, plan_date, exclude_id=plan_id)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(plan, k, v)
    apply_progress(plan)
    db.commit()
    # 日期可能变化，重排后仍保持 ID=1 为最新
    renumber_by_time(db, ProductionPlan, "plan_date")
    current = (
        db.query(ProductionPlan)
        .filter(
            ProductionPlan.mine_id == mine_id,
            ProductionPlan.plan_date == plan_date,
            ProductionPlan.shift == plan.shift,
        )
        .order_by(ProductionPlan.id)
        .first()
    )
    return ok({"id": current.id if current else plan_id, "plan_date": str(plan_date)})


@router.delete("/plans/{plan_id}")
def delete_plan(
    plan_id: int,
    db: Session = Depends(get_db),
    _=Depends(_guard),
):
    """删除产量计划"""
    plan = db.query(ProductionPlan).filter(ProductionPlan.id == plan_id).first()
    if not plan:
        raise HTTPException(status_code=404, detail="计划不存在")
    plan_date = plan.plan_date
    db.delete(plan)
    db.commit()
    # 删除后重新连续编号（1→N 不留空号）
    renumber_by_time(db, ProductionPlan, "plan_date")
    return ok({"message": f"已删除 {plan_date} 的产量计划"})


@router.get("/outputs")
def outputs(
    mine_id: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    page: int = 1,
    page_size: int = 20,
    db: Session = Depends(get_db),
    user: User = Depends(_guard),
):
    """产量统计查询"""
    em = effective_mine(user, mine_id)
    q = db.query(ProductionPlan)
    if em is not None:
        q = q.filter(ProductionPlan.mine_id == em)
    if start_date:
        q = q.filter(ProductionPlan.plan_date >= start_date)
    if end_date:
        q = q.filter(ProductionPlan.plan_date <= end_date)
    total = q.count()
    # ID 按计划日期倒序重排为 1→N，固定按 ID 升序展示即「最新日期在前」
    rows = q.order_by(ProductionPlan.id).offset((page - 1) * page_size).limit(page_size).all()
    # 惰性推进：每天首次查询时按「每天 +10%」刷新实际产量与状态
    advance_plans(rows, db)
    items = [
        {
            "id": p.id, "mine_id": p.mine_id, "plan_date": str(p.plan_date),
            "plan_output": float(p.plan_output), "actual_output": float(p.actual_output),
            "shift": p.shift, "status": p.status,
        }
        for p in rows
    ]
    return page_result(items, total, page, page_size)


@router.get("/trend")
def trend(
    mine_id: int | None = None,
    days: int = 7,
    db: Session = Depends(get_db),
    user: User = Depends(_guard),
):
    """近 N 天产量趋势（供 ECharts 折线图）"""
    em = effective_mine(user, mine_id)
    end = date.today()
    start = end - timedelta(days=days - 1)
    q = db.query(ProductionPlan).filter(ProductionPlan.plan_date >= start, ProductionPlan.plan_date <= end)
    if em is not None:
        q = q.filter(ProductionPlan.mine_id == em)
    rows = q.all()
    # 惰性推进，与列表口径一致
    advance_plans(rows, db)
    by_date = {str(p.plan_date): p for p in rows}
    dates = []
    plan_outputs = []
    actual_outputs = []
    cur = start
    while cur <= end:
        ds = str(cur)
        dates.append(ds)
        p = by_date.get(ds)
        plan_outputs.append(float(p.plan_output) if p else 0)
        actual_outputs.append(float(p.actual_output) if p else 0)
        cur += timedelta(days=1)
    return ok({"dates": dates, "plan": plan_outputs, "actual": actual_outputs})
