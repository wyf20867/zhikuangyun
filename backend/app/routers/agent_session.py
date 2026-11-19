"""智能问答会话历史：服务端读写，按用户隔离

替代原「仅存浏览器 localStorage」的方案：换浏览器 / 清缓存 / 换设备都不再丢失。
- GET    /agent/sessions            当前用户会话列表（最新在前）
- GET    /agent/sessions/{sid}      单个会话完整消息（兼容前端按 id 打开）
- PUT    /agent/sessions/{sid}      新增或整体更新（upsert，前端 id = 毫秒时间戳）
- DELETE /agent/sessions/{sid}      删除当前用户的一条会话
"""
import json

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.database import get_db
from app.models.agent_session import AgentSession
from app.schemas.common import ok, fail

router = APIRouter(prefix="/agent/sessions", tags=["智能问答-会话历史"])

MAX_SESSIONS = 100          # 单用户最多保留会话数，超出删最旧的
MAX_MESSAGES = 120          # 单会话最多消息数（与前端 MAX_STORED 对齐留余量）


class SessionIn(BaseModel):
    title: str = Field(default="新会话", max_length=200)
    messages: list = Field(default_factory=list)


def _to_dict(r: AgentSession, with_messages: bool = True) -> dict:
    item = {
        "id": r.id,
        "title": r.title,
        "created_at": r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else None,
        "updated_at": r.updated_at.strftime("%Y-%m-%d %H:%M:%S") if r.updated_at else None,
    }
    if with_messages:
        try:
            item["messages"] = json.loads(r.messages or "[]")
        except (json.JSONDecodeError, TypeError):
            item["messages"] = []
    return item


@router.get("")
def list_sessions(
    limit: int = 30,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    """当前用户的会话列表（含完整消息，供前端直接恢复画布）"""
    limit = max(1, min(limit, MAX_SESSIONS))
    rows = (
        db.query(AgentSession)
        .filter(AgentSession.user_id == user.id)
        .order_by(AgentSession.updated_at.desc(), AgentSession.id.desc())
        .limit(limit)
        .all()
    )
    return ok({"list": [_to_dict(r) for r in rows]})


@router.get("/{sid}")
def get_session(
    sid: int,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    r = (
        db.query(AgentSession)
        .filter(AgentSession.id == sid, AgentSession.user_id == user.id)
        .first()
    )
    if not r:
        return fail("会话不存在", 404)
    return ok(_to_dict(r))


@router.put("/{sid}")
def upsert_session(
    sid: int,
    body: SessionIn,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    """按 id + user_id upsert；消息数组整体覆盖，前端保证携带最新全量。"""
    r = (
        db.query(AgentSession)
        .filter(AgentSession.id == sid, AgentSession.user_id == user.id)
        .first()
    )
    messages = (body.messages or [])[:MAX_MESSAGES]
    payload = json.dumps(messages, ensure_ascii=False)
    if r:
        r.title = body.title
        r.messages = payload
    else:
        r = AgentSession(
            id=sid, user_id=user.id, title=body.title, messages=payload
        )
        db.add(r)
    db.commit()
    db.refresh(r)

    # 超出上限：删掉最旧的多余会话（只动当前用户自己的）
    ids = [
        x[0] for x in (
            db.query(AgentSession.id)
            .filter(AgentSession.user_id == user.id)
            .order_by(AgentSession.updated_at.desc(), AgentSession.id.desc())
            .all()
        )
    ]
    for old in ids[MAX_SESSIONS:]:
        db.query(AgentSession).filter(
            AgentSession.id == old, AgentSession.user_id == user.id
        ).delete(synchronize_session=False)
    db.commit()
    return ok(_to_dict(r))


@router.delete("/{sid}")
def delete_session(
    sid: int,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    r = (
        db.query(AgentSession)
        .filter(AgentSession.id == sid, AgentSession.user_id == user.id)
        .first()
    )
    if not r:
        return fail("会话不存在", 404)
    db.delete(r)
    db.commit()
    return ok({"id": sid})
