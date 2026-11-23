"""可视化编排图：一套可被激活的方案，画布节点与连线以 JSON 存储。"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, BigIntPK


class AgentFlow(Base):
    __tablename__ = "t_agent_flow"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False, default="默认编排", comment="编排图名称")
    nodes_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", comment="节点数组 JSON")
    edges_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", comment="连线数组 JSON")
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, comment="当前启用的方案（同时只有一个）")
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
