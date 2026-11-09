"""操作日志查询：回答「谁在什么时候干了什么事」。日志由中间件自动生成，只增不改。"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, func, or_
from sqlalchemy.orm import Session

from app.core.audit import ACTION_LABELS
from app.core.deps import require_roles
from app.database import get_db
from app.models.operation_log import OperationLog
from app.schemas.common import ok, page_result

router = APIRouter(prefix="/logs", tags=["操作日志"])
_guard = require_roles("admin")


@router.get("/actions", summary="日志动作字典（按实际数据动态统计）")
def list_actions(db: Session = Depends(get_db), _=Depends(_guard)):
    rows = (
        db.query(OperationLog.action, func.count(OperationLog.id).label("cnt"))
        .group_by(OperationLog.action)
        .order_by(desc("cnt"))
        .all()
    )
    return ok([
        {"value": action, "label": ACTION_LABELS.get(action, action), "count": count}
        for action, count in rows
    ])


@router.get("", summary="分页查询操作日志")
def list_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    keyword: str | None = None,
    action: str | None = None,
    result: str | None = None,
    start: str | None = None,
    end: str | None = None,
    db: Session = Depends(get_db),
    _=Depends(_guard),
):
    q = db.query(OperationLog)
    if keyword:
        like = f"%{keyword}%"
        q = q.filter(or_(
            OperationLog.description.like(like),
            OperationLog.target.like(like),
            OperationLog.username.like(like),
            OperationLog.real_name.like(like),
            OperationLog.path.like(like),
            OperationLog.detail.like(like),
        ))
    if action:
        q = q.filter(OperationLog.action == action)
    if result:
        q = q.filter(OperationLog.result == result)
    if start:
        q = q.filter(OperationLog.created_at >= start)
    if end:
        # 前端只传日期时补全到当天最后一秒
        q = q.filter(OperationLog.created_at <= (end if " " in end else end + " 23:59:59"))

    total = q.count()
    rows = (
        q.order_by(desc(OperationLog.id))
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    items = [
        {
            "id": r.id,
            "created_at": r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else None,
            "user_id": r.user_id,
            "username": r.username,
            "real_name": r.real_name,
            "role": r.role,
            "ip": r.ip,
            "action": r.action,
            "action_label": ACTION_LABELS.get(r.action, r.action),
            "description": r.description,
            "module": r.module,
            "target": r.target,
            "detail": r.detail,
            "method": r.method,
            "path": r.path,
            "status_code": r.status_code,
            "result": r.result,
            "error": r.error,
            "latency_ms": r.latency_ms,
            "trace_id": r.trace_id,
        }
        for r in rows
    ]
    return page_result(items, total, page, page_size)
