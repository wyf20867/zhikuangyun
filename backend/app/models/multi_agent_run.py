"""多智能体协同研判运行记录（扩展能力，不改项目三 A-01~A-08 单 Agent 链路）

一次协同 = 1 条主记录 t_multi_agent_run + N 条子记录 t_multi_agent_step：
- 主记录：问题、协调 Agent 的派发计划、共享事实板、最终答复、状态与终止原因
- 子记录：每个智能体（含协调与审核）各自的任务、工具调用、结果摘要、耗时、失败原因
- parent_step_id 指向协调 Agent 的步骤，形成可展开的父子运行链

刻意不复用 t_agent_run：单 Agent 的工具轮次轨迹与多 Agent 的角色/依赖轨迹
是两种不同结构，分开存才不会破坏原有 A-07 运行记录页的数据口径。
"""
from datetime import datetime

from sqlalchemy import BigInteger, Integer, String, Text, DateTime, func, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, BigIntPK


class MultiAgentRun(Base):
    __tablename__ = "t_multi_agent_run"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(BigInteger, comment="提问人 t_user.id")
    question: Mapped[str] = mapped_column(String(500), nullable=False, comment="用户问题")
    scenario: Mapped[str | None] = mapped_column(String(200), comment="协调 Agent 判定的场景")
    plan: Mapped[str | None] = mapped_column(Text, comment="派发计划 JSON")
    plan_source: Mapped[str] = mapped_column(
        String(16), default="model", comment="model / rule：计划是否由模型产出"
    )
    blackboard: Mapped[str | None] = mapped_column(Text, comment="共享事实板 JSON")
    final_answer: Mapped[str | None] = mapped_column(Text, comment="审核 Agent 汇总答复")
    status: Mapped[str] = mapped_column(
        String(16), default="success", comment="success / partial / failed / timeout"
    )
    termination_reason: Mapped[str | None] = mapped_column(
        String(32), comment="review_done / plan_fallback / timeout / exception / client_abort"
    )
    error_message: Mapped[str | None] = mapped_column(Text, comment="失败原因")
    agent_count: Mapped[int] = mapped_column(Integer, default=0, comment="参与的智能体数量")
    tool_calls: Mapped[int] = mapped_column(Integer, default=0, comment="真实工具调用次数")
    elapsed_ms: Mapped[int] = mapped_column(Integer, default=0, comment="总耗时毫秒")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class MultiAgentStep(Base):
    __tablename__ = "t_multi_agent_step"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("t_multi_agent_run.id"), index=True)
    parent_step_id: Mapped[int | None] = mapped_column(BigInteger, comment="父步骤（协调 Agent）")
    seq: Mapped[int] = mapped_column(Integer, default=0, comment="执行顺序")
    agent_role: Mapped[str] = mapped_column(String(32), comment="coordinator / data_agent / ...")
    agent_name: Mapped[str] = mapped_column(String(50), comment="中文角色名")
    phase: Mapped[str] = mapped_column(String(16), comment="plan / work / review")
    task: Mapped[str | None] = mapped_column(Text, comment="协调 Agent 派发的子任务")
    depends_on: Mapped[str | None] = mapped_column(String(100), comment="依赖的角色，逗号分隔")
    status: Mapped[str] = mapped_column(String(16), default="running", comment="success / failed / skipped")
    tool_trace: Mapped[str | None] = mapped_column(Text, comment="该智能体的工具调用 JSON")
    result_brief: Mapped[str | None] = mapped_column(Text, comment="该智能体写入事实板的结论")
    citations: Mapped[str | None] = mapped_column(Text, comment="引用 JSON")
    error: Mapped[str | None] = mapped_column(Text, comment="失败原因")
    elapsed_ms: Mapped[int] = mapped_column(Integer, default=0, comment="耗时毫秒")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
