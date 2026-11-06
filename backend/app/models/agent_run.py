"""Agent 运行记录表 t_agent_run（项目三 A-07）

落库每一次智能体问答的完整轨迹：问题、最终回答、工具调用链
（JSON：轮次/工具名/参数/结果摘要/是否成功）、循环轮数、耗时。
便于复盘"模型为什么这么调工具"与演示可追溯。
"""
from datetime import datetime

from sqlalchemy import BigInteger, Integer, String, Text, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, BigIntPK


class AgentRun(Base):
    __tablename__ = "t_agent_run"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(BigInteger, comment="提问人 t_user.id")
    question: Mapped[str] = mapped_column(String(500), nullable=False, comment="用户问题")
    answer: Mapped[str | None] = mapped_column(Text, comment="最终回答")
    tool_trace: Mapped[str | None] = mapped_column(Text, comment="工具调用链 JSON 数组")
    tool_rounds: Mapped[int] = mapped_column(Integer, default=0, comment="工具调用轮数")
    elapsed_ms: Mapped[int] = mapped_column(Integer, default=0, comment="总耗时毫秒")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
