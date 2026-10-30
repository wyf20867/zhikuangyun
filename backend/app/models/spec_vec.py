"""规范条文向量表 t_spec_article_vec：存放离线知识库的语义向量"""
from datetime import datetime

from sqlalchemy import BigInteger, Integer, String, LargeBinary, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, BigIntPK


class SpecArticleVec(Base):
    """条文的语义向量（bge-small-zh-v1.5，512 维 float32）"""
    __tablename__ = "t_spec_article_vec"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    article_id: Mapped[int] = mapped_column(BigInteger, index=True, unique=True, comment="t_spec_article.id")
    model: Mapped[str] = mapped_column(String(64), nullable=False, comment="向量模型名")
    dim: Mapped[int] = mapped_column(Integer, nullable=False, comment="向量维度")
    vec: Mapped[bytes] = mapped_column(LargeBinary, nullable=False, comment="float32 向量字节")
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
