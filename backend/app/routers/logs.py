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


@router.get("/suggest", summary="搜索框候选值（按实际日志去重聚合）")
def suggest_keywords(db: Session = Depends(get_db), _=Depends(_guard)):
    """给搜索框提供「可选择」的真实候选：操作内容 / 对象 / 账号 / 操作人 / 模块 / 接口。

    候选全部来自日志表本身，按出现次数聚合去重，不预置、不伪造；
    可见范围与日志列表一致（仅 admin），每类最多 60 个、合计最多 200 条。
    """
    fields = [
        (OperationLog.description, "操作内容"),
        (OperationLog.target, "对象"),
        (OperationLog.username, "账号"),
        (OperationLog.real_name, "操作人"),
        (OperationLog.module, "模块"),
        (OperationLog.path, "接口"),
    ]
    merged: dict[str, dict] = {}
    for column, label in fields:
        rows = (
            db.query(column, func.count(OperationLog.id).label("cnt"))
            .filter(column.isnot(None), column != "")
            .group_by(column)
            .order_by(desc("cnt"))
            .limit(60)
            .all()
        )
        for value, count in rows:
            text = str(value).strip()
            if not text:
                continue
            item = merged.get(text)
            if item is None:
                merged[text] = {"value": text, "type": label, "count": int(count)}
            elif int(count) > item["count"]:
                item["count"] = int(count)
                item["type"] = label
    items = sorted(merged.values(), key=lambda x: (-x["count"], x["value"]))[:200]
    return ok(items)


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
