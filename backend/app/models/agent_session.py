"""智能问答会话表 t_agent_session

一次对话（提问 → 新建对话前）= 一条记录，存完整消息数组（JSON）。
按 user_id 隔离，替代原来只存在浏览器 localStorage、换浏览器/清缓存即丢失的方案。

id 由前端生成（毫秒时间戳），服务端按 id + user_id 做 upsert，
保证前端会话 id 与服务端主键一致，刷新/换设备都能接着聊。
"""
from datetime import datetime

from sqlalchemy import BigInteger, String, Text, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, BigIntPK


class AgentSession(Base):
    __tablename__ = "t_agent_session"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, comment="会话 id（前端生成的毫秒时间戳）")
    user_id: Mapped[int | None] = mapped_column(BigInteger, index=True, comment="所属用户 t_user.id")
    title: Mapped[str] = mapped_column(String(200), nullable=False, comment="会话标题（第一句提问）")
    messages: Mapped[str] = mapped_column(Text, nullable=False, default="[]", comment="完整消息数组 JSON")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
