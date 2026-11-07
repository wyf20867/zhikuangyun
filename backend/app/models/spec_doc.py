"""上传资料与其分块表 t_spec_document / t_spec_chunk / t_spec_chunk_vec

用于 RAG 的「资料导入 → 分块 → 向量化 → 检索 → 引用」链路：
- SpecDocument：一份导入的资料（txt / md）
- SpecChunk：资料切分后的片段，是检索与引用的最小单位
- SpecChunkVec：片段的语义向量
"""
from datetime import datetime

from sqlalchemy import BigInteger, Integer, String, Text, DateTime, LargeBinary, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, BigIntPK


class SpecDocument(Base):
    """导入的资料文档"""
    __tablename__ = "t_spec_document"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False, comment="资料名称/文件名")
    source_format: Mapped[str] = mapped_column(String(20), nullable=False, comment="来源格式 txt/md")
    char_count: Mapped[int] = mapped_column(Integer, default=0, comment="原文字符数")
    content_hash: Mapped[str | None] = mapped_column(
        String(64), index=True, comment="原始文件 SHA-256，用于重复导入校验"
    )
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, comment="分块数")
    chunk_size: Mapped[int] = mapped_column(Integer, default=300, comment="分块长度")
    chunk_overlap: Mapped[int] = mapped_column(Integer, default=60, comment="分块重叠字符数")
    indexed: Mapped[int] = mapped_column(Integer, default=0, comment="已建向量的片段数")
    created_by: Mapped[int | None] = mapped_column(BigInteger, comment="上传人 t_user.id")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class SpecChunk(Base):
    """资料片段（检索与引用的最小单位，chunk_index 从 0 开始）"""
    __tablename__ = "t_spec_chunk"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    doc_id: Mapped[int] = mapped_column(BigInteger, index=True, comment="t_spec_document.id")
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, comment="片段序号，从 0 开始")
    content: Mapped[str] = mapped_column(Text, nullable=False, comment="片段正文")
    char_len: Mapped[int] = mapped_column(Integer, default=0, comment="片段字符数")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class SpecChunkVec(Base):
    """资料片段的语义向量（bge-small-zh-v1.5，512 维 float32）"""
    __tablename__ = "t_spec_chunk_vec"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    chunk_id: Mapped[int] = mapped_column(BigInteger, index=True, unique=True, comment="t_spec_chunk.id")
    model: Mapped[str] = mapped_column(String(64), nullable=False, comment="向量模型名")
    dim: Mapped[int] = mapped_column(Integer, nullable=False, comment="向量维度")
    vec: Mapped[bytes] = mapped_column(LargeBinary, nullable=False, comment="float32 向量字节")
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
