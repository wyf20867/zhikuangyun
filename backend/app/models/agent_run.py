"""Agent 运行记录表 t_agent_run（项目三 A-07 / 项目四 C-05）

落库每一次智能体问答的完整轨迹：问题、最终回答、工具调用链
（JSON：轮次/工具名/脱敏参数/状态/结果摘要/耗时/错误）、
循环轮数、总耗时、执行状态与终止原因。
成功、失败、超时、达到轮数上限都会留痕，任务状态与真实执行保持一致。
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
    tool_calls: Mapped[int] = mapped_column(Integer, default=0, comment="工具调用总次数")
    status: Mapped[str] = mapped_column(
        String(16), default="success", comment="success / failed / timeout / max_rounds"
    )
    termination_reason: Mapped[str | None] = mapped_column(
        String(32), comment="model_done / max_rounds / timeout / exception / client_abort"
    )
    error_message: Mapped[str | None] = mapped_column(Text, comment="失败原因（脱敏后）")
    elapsed_ms: Mapped[int] = mapped_column(Integer, default=0, comment="总耗时毫秒")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
