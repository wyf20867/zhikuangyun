"""规范知识库表 t_spec_article / 问答日志表 t_qa_log"""
from datetime import datetime
from sqlalchemy import BigInteger, String, Integer, Text, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, BigIntPK


class SpecArticle(Base):
    """施工/安全规范条文（知识库）"""
    __tablename__ = "t_spec_article"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    spec_name: Mapped[str] = mapped_column(String(100), nullable=False, comment="规程/标准名称")
    article_no: Mapped[str] = mapped_column(String(50), nullable=False, comment="条号")
    title: Mapped[str] = mapped_column(String(200), nullable=False, comment="条文标题")
    category: Mapped[str | None] = mapped_column(String(50), index=True, comment="分类")
    content: Mapped[str] = mapped_column(Text, nullable=False, comment="条文正文")
    keywords: Mapped[str | None] = mapped_column(String(255), comment="关键词，逗号分隔")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class QaLog(Base):
    """问答历史记录"""
    __tablename__ = "t_qa_log"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(BigInteger, index=True, comment="提问人 t_user.id")
    question: Mapped[str] = mapped_column(String(500), nullable=False, comment="问题")
    answer: Mapped[str | None] = mapped_column(Text, comment="回答")
    matched: Mapped[int] = mapped_column(Integer, default=0, comment="命中条文数")
    source: Mapped[str] = mapped_column(
        String(20), default="offline", server_default="offline",
        comment="问答来源：offline=本地离线检索 / online=在线大模型",
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
