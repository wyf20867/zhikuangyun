"""RAG 评估运行记录与人工复核（验收项 1.7.3 / 1.7.4）

- EvalRun：每次跑批冻结一份结果 + kb_snapshot，用于历史对比与重跑
- EvalReview：双轨评价中的「人工评价」一轨（认可 / 需改进）
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Integer, String, Text, Column, ForeignKey
from sqlalchemy.orm import relationship

from app.database import Base, BigIntPK


class EvalRun(Base):
    __tablename__ = "t_eval_run"

    id = Column(BigIntPK, primary_key=True, autoincrement=True)
    created_at = Column(DateTime, default=datetime.now, nullable=False, index=True)
    mode = Column(String(20), nullable=False, default="hybrid")
    top_k = Column(Integer, nullable=False, default=5)
    with_answer = Column(Boolean, nullable=False, default=True)
    run_name = Column(String(200), nullable=True)  # 运行名称（可选，如「调整分块后」）
    case_count = Column(Integer, nullable=True)  # 本次运行的用例数
    case_ids = Column(JSON, nullable=True)  # 本次运行的用例 id 范围（None 表示全部已启用）
    dataset_name = Column(String(100), nullable=True)
    dataset_version = Column(String(50), nullable=True)
    # 概览指标（answerable / hit / hit_rate / grounded / grounded_rate / oos_ok / machine_pass_rate）
    summary = Column(JSON, nullable=True)
    # 逐题结果（含 rules 机器规则矩阵与 answer 文本，供对比视图 diff）
    rows = Column(JSON, nullable=True)
    elapsed_ms = Column(Integer, nullable=True)
    # 1.7.3 冻结快照：文档列表 / 切块版本 / 模型名 / embedding 版本 / prompt 版本
    kb_snapshot = Column(JSON, nullable=True)

    review = relationship(
        "EvalReview",
        primaryjoin="EvalRun.id == EvalReview.run_id",
        uselist=False,
        cascade="all, delete-orphan",
    )


class EvalReview(Base):
    __tablename__ = "t_eval_review"

    id = Column(BigIntPK, primary_key=True, autoincrement=True)
    run_id = Column(BigIntPK, ForeignKey("t_eval_run.id"), nullable=False, index=True)
    human_verdict = Column(String(20), nullable=True)  # approved / needs_improvement / null
    human_note = Column(Text, nullable=True)
    reviewed_by = Column(String(50), nullable=True)
    reviewed_at = Column(DateTime, default=datetime.now)


class EvalCase(Base):
    """评估用例（R-09）：固定问题集的落库形态，支持增删改 / 启停 / 单条运行

    首次访问时从 backend/eval/rag_eval_set.json 自动播种，之后以数据库为准。
    """

    __tablename__ = "t_eval_case"

    id = Column(BigIntPK, primary_key=True, autoincrement=True)
    question = Column(String(500), nullable=False)
    type = Column(String(20), nullable=False, default="direct")  # direct / paraphrase / out_of_scope
    expect_spec = Column(String(100), nullable=True)  # 预期依据：规程名
    expect_article_no = Column(String(100), nullable=True)  # 预期依据：条号
    expected_basis = Column(String(200), nullable=True)  # 展示用预期依据说明
    min_sources = Column(Integer, nullable=False, default=1)  # 最低来源要求：需命中的依据条数
    enabled = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.now)
