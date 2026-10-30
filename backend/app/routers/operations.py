"""无人化作业路由：任务创建、列表、状态流转"""
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.database import get_db
from app.core.deps import get_current_user, require_roles, effective_mine
from app.models.operation import OperationTask
from app.schemas.operation import OperationTaskCreate, OperationStatusUpdate, OperationTaskUpdate
from app.schemas.common import ok, page_result
from app.services.operation import (
    TASK_TYPES, EquipmentCodeError, type_label, validate_equipment_no,
    next_equipment_no, default_route, advance_tasks,
)

router = APIRouter(prefix="/operations", tags=["无人化作业"])

_guard = require_roles("admin", "dispatcher")


def _gen_task_no(db: Session) -> str:
    today = datetime.utcnow().strftime("%Y%m%d")
    count = db.query(OperationTask).filter(OperationTask.task_no.like(f"OP{today}%")).count()
    return f"OP{today}{count + 1:04d}"


@router.post("/tasks")
def create_task(
    body: OperationTaskCreate,
    db: Session = Depends(get_db),
    user=Depends(_guard),
):
    """创建无人化作业任务（设备编号必须符合所属作业类型的前缀规范）"""
    equipment_no = body.equipment_no
    spec = TASK_TYPES.get(body.task_type)
    # 未指定编号或只填了前缀 → 自动生成该类型的下一个编号（最新任务编号最大）
    if spec and (not equipment_no or equipment_no.strip() == spec["prefix"]):
        equipment_no = next_equipment_no(db, body.task_type)
    try:
        validate_equipment_no(body.task_type, equipment_no)
    except EquipmentCodeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    # 路线留空 → 按该类型预设路线自动生成（同类型轮换，避免千篇一律）
    route = (body.route or "").strip()
    if not route:
        route = default_route(body.task_type, db.query(OperationTask).filter(
            OperationTask.task_type == body.task_type).count())
    task = OperationTask(
        task_no=_gen_task_no(db),
        mine_id=effective_mine(user, body.mine_id),
        task_type=body.task_type,
        equipment_no=equipment_no,
        route=route,
        shift=body.shift,
        operator_id=user.id,
        status=0,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return ok({
        "task_no": task.task_no, "vehicle_no": task.equipment_no,
        "status": task.status, "route": task.route,
        "start_time": task.start_time.strftime("%Y-%m-%d %H:%M") if task.start_time else None,
    })


@router.get("/tasks")
def list_tasks(
    status_filter: int | None = Query(default=None, alias="status"),
    mine_id: int | None = None,
    task_type: str | None = None,
    page: int = 1,
    page_size: int = 20,
    db: Session = Depends(get_db),
    user=Depends(_guard),
):
    """作业任务列表"""
    em = effective_mine(user, mine_id)
    q = db.query(OperationTask)
    if status_filter is not None:
        q = q.filter(OperationTask.status == status_filter)
    if em is not None:
        q = q.filter(OperationTask.mine_id == em)
    if task_type:
        q = q.filter(OperationTask.task_type == task_type)
    total = q.count()
    # 按创建时间倒序：最新创建的任务在最上面（其设备编号也最大）
    rows = q.order_by(desc(OperationTask.created_at), desc(OperationTask.id)).offset((page - 1) * page_size).limit(page_size).all()
    # 惰性结算：创建满 2 天的任务自动置「已完成」
    advance_tasks(rows, db)
    items = [
        {
            "id": t.id, "task_no": t.task_no, "mine_id": t.mine_id, "task_type": t.task_type,
            "equipment_no": t.equipment_no, "route": t.route, "shift": t.shift,
            "status": t.status, "operator_id": t.operator_id,
            "start_time": t.start_time.strftime("%Y-%m-%d %H:%M:%S") if t.start_time else None,
            "end_time": t.end_time.strftime("%Y-%m-%d %H:%M:%S") if t.end_time else None,
            "created_at": t.created_at.strftime("%Y-%m-%d %H:%M:%S") if t.created_at else None,
        }
        for t in rows
    ]
    return page_result(items, total, page, page_size)


@router.put("/tasks/{task_id}/status")
def update_status(
    task_id: int,
    body: OperationStatusUpdate,
    db: Session = Depends(get_db),
    _=Depends(_guard),
):
    """作业状态流转：0待执行→1执行中→2已完成 / 3已取消"""
    task = db.query(OperationTask).filter(OperationTask.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    task.status = body.status
    if body.status == 1 and not task.start_time:
        task.start_time = datetime.utcnow()
    if body.status == 2 and not task.end_time:
        task.end_time = datetime.utcnow()
    db.commit()
    return ok({"id": task.id, "status": task.status})


@router.put("/tasks/{task_id}")
def update_task(
    task_id: int,
    body: OperationTaskUpdate,
    db: Session = Depends(get_db),
    _=Depends(_guard),
):
    """编辑任务内容（类型/设备号/路线/班次；设备编号需符合变更后类型的前缀规范）"""
    task = db.query(OperationTask).filter(OperationTask.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    data = body.model_dump(exclude_none=True)
    # 用「变更后的最终值」校验：只改类型或只改编号也要拦得住
    final_type = data.get("task_type", task.task_type)
    final_equipment = data.get("equipment_no", task.equipment_no)
    try:
        validate_equipment_no(final_type, final_equipment)
    except EquipmentCodeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    for k, v in data.items():
        setattr(task, k, v)
    db.commit()
    db.refresh(task)
    return ok({"id": task.id, "task_no": task.task_no, "status": task.status})


@router.delete("/tasks/{task_id}")
def delete_task(
    task_id: int,
    db: Session = Depends(get_db),
    _=Depends(_guard),
):
    """删除任务"""
    task = db.query(OperationTask).filter(OperationTask.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    task_no = task.task_no
    db.delete(task)
    db.commit()
    return ok({"message": f"已删除任务 {task_no}"})
