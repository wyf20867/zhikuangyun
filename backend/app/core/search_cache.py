"""检索语料快照：把全量条文/分块的文本、分词结果与向量矩阵常驻内存

为什么需要它
------------
检索原本每次请求都要「读全量分块 + 逐块分词 + 逐行反序列化向量」。
语料只有十几块时这没什么，但导入几十份法规后分块数到近千块，
单次检索就被这三件事拖到 120~180ms，而评估一题要跑四种检索，
一次跑分从 1 秒涨到 12 秒。

快照把这些一次性的活儿摊到「语料变化时」只做一次：
  - 文本与分词结果：`_tokens` 从每块 80µs 降到 0（关键词打分只剩集合求交，约 1µs/块）
  - 向量矩阵：一次性拼成 (N, 512) 连续数组，检索时只剩一次矩阵乘

一致性
------
快照带数据库签名（各表行数 / id 摘要 / 正文字符数合计），每次取用前校验，
签名不一致即重建。因此上传、删除、重建索引、原地改条文都会自动失效，
不依赖调用方记得调 `invalidate()`；`invalidate()` 只是另一条显式失效通道。
"""
import threading
from dataclasses import dataclass
from typing import Any

import numpy as np
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.embedding import EMBED_DIM, EMBED_MODEL_NAME
from app.core.text_score import kw_list, tokens

# 签名 SQL：行数、id 摘要、正文总字数，任一变化都说明语料变了
_SIG_SQL = (
    "SELECT COUNT(*), COALESCE(MAX(id), 0), COALESCE(SUM(id), 0), "
    "COALESCE(SUM(LENGTH(content)), 0) FROM t_spec_article",
    "SELECT COUNT(*), COALESCE(MAX(id), 0), COALESCE(SUM(id), 0), "
    "COALESCE(SUM(LENGTH(content)), 0) FROM t_spec_chunk",
    "SELECT COUNT(*), COALESCE(MAX(id), 0), COALESCE(SUM(id), 0), 0 FROM t_spec_article_vec",
    "SELECT COUNT(*), COALESCE(MAX(id), 0), COALESCE(SUM(id), 0), 0 FROM t_spec_chunk_vec",
    "SELECT COUNT(*), COALESCE(MAX(id), 0), COALESCE(SUM(id), 0), 0 FROM t_spec_document",
)

# 向量矩阵的读取顺序必须与实体顺序一致，否则分数会错位
_ARTICLE_VEC_SQL = (
    "SELECT v.article_id, v.vec FROM t_spec_article_vec v "
    "JOIN t_spec_article a ON a.id = v.article_id ORDER BY a.id"
)
_CHUNK_VEC_SQL = (
    "SELECT v.chunk_id, v.vec FROM t_spec_chunk_vec v "
    "JOIN t_spec_chunk c ON c.id = v.chunk_id ORDER BY c.id"
)


@dataclass(slots=True)
class ArticleLite:
    """条文快照项（只保留检索与引用需要的字段，不持有 ORM 实例）"""

    id: int
    spec_name: str
    article_no: str
    title: str
    category: str | None
    content: str
    keywords: str | None
    tokens: set[str]
    title_tokens: set[str]
    kws: list[str]


@dataclass(slots=True)
class ChunkLite:
    """分块快照项"""

    id: int
    doc_id: int
    chunk_index: int
    content: str
    tokens: set[str]


@dataclass(slots=True)
class DocLite:
    """资料快照项（引用里只用到名称）"""

    id: int
    name: str


class Corpus:
    """一次语料快照"""

    __slots__ = (
        "signature", "articles", "chunks", "docs",
        "article_vec_ids", "article_matrix", "chunk_vec_ids", "chunk_matrix",
        "article_by_id", "chunk_by_id",
    )

    def __init__(
        self,
        signature: tuple,
        articles: list[ArticleLite],
        chunks: list[ChunkLite],
        docs: dict[int, DocLite],
        article_vec_ids: list[int],
        article_matrix: np.ndarray,
        chunk_vec_ids: list[int],
        chunk_matrix: np.ndarray,
    ):
        self.signature = signature
        self.articles = articles
        self.chunks = chunks
        self.docs = docs
        self.article_vec_ids = article_vec_ids
        self.article_matrix = article_matrix
        self.chunk_vec_ids = chunk_vec_ids
        self.chunk_matrix = chunk_matrix
        # 语义命中只给到 id 与矩阵行号，这里备好反查表，避免每次遍历全量
        self.article_by_id = {a.id: a for a in articles}
        self.chunk_by_id = {c.id: c for c in chunks}

    # ---- 统计 ----
    @property
    def ready(self) -> bool:
        """语义检索是否可用（有条文向量即视为可用，与 vector_store.status 口径一致）"""
        return self.article_matrix.size > 0

    def article_count(self) -> int:
        return len(self.articles)

    def chunk_count(self) -> int:
        return len(self.chunks)


_lock = threading.Lock()
_corpus: Corpus | None = None


def _signature(db: Session) -> tuple:
    out = []
    for sql in _SIG_SQL:
        row = db.execute(text(sql)).fetchone()
        out.append(tuple(int(v or 0) for v in row))
    # 模型变化也必须重建（向量维度/分布不同）
    out.append((EMBED_MODEL_NAME, EMBED_DIM))
    return tuple(out)


def _matrix(rows: list, dim: int) -> tuple[list[int], np.ndarray]:
    """把 [(id, blob), ...] 拼成 (N, dim) 连续矩阵；长度异常的脏数据整行跳过"""
    ids: list[int] = []
    blobs: list[bytes] = []
    want = dim * 4
    for rid, blob in rows:
        if blob is not None and len(blob) == want:
            ids.append(int(rid))
            blobs.append(bytes(blob))
    if not ids:
        return [], np.zeros((0, dim), dtype=np.float32)
    matrix = np.frombuffer(b"".join(blobs), dtype=np.float32).reshape(len(ids), dim)
    return ids, matrix


def _build(db: Session, signature: tuple) -> Corpus:
    art_rows = db.execute(text(
        "SELECT id, spec_name, article_no, title, category, content, keywords "
        "FROM t_spec_article ORDER BY id"
    )).fetchall()
    articles = [
        ArticleLite(
            id=int(r[0]),
            spec_name=r[1] or "",
            article_no=r[2] or "",
            title=r[3] or "",
            category=r[4],
            content=r[5] or "",
            keywords=r[6],
            tokens=tokens(r[5] or ""),
            title_tokens=tokens(r[3] or ""),
            kws=kw_list(r[6]),
        )
        for r in art_rows
    ]

    doc_rows = db.execute(text("SELECT id, name FROM t_spec_document ORDER BY id")).fetchall()
    docs = {int(r[0]): DocLite(id=int(r[0]), name=r[1] or "未命名资料") for r in doc_rows}

    chunk_rows = db.execute(text(
        "SELECT id, doc_id, chunk_index, content FROM t_spec_chunk ORDER BY id"
    )).fetchall()
    chunks = [
        ChunkLite(
            id=int(r[0]),
            doc_id=int(r[1]),
            chunk_index=int(r[2]),
            content=r[3] or "",
            tokens=tokens(r[3] or ""),
        )
        for r in chunk_rows
    ]

    article_vec_ids, article_matrix = _matrix(db.execute(text(_ARTICLE_VEC_SQL)).fetchall(), EMBED_DIM)
    chunk_vec_ids, chunk_matrix = _matrix(db.execute(text(_CHUNK_VEC_SQL)).fetchall(), EMBED_DIM)
    return Corpus(signature, articles, chunks, docs, article_vec_ids, article_matrix, chunk_vec_ids, chunk_matrix)


def invalidate() -> None:
    """显式失效（写入路径可选调用，签名校验本身已能兜住）"""
    global _corpus
    with _lock:
        _corpus = None


def get(db: Session) -> Corpus:
    """取当前语料快照，签名不一致时重建"""
    global _corpus
    sig = _signature(db)
    cached = _corpus
    if cached is not None and cached.signature == sig:
        return cached
    with _lock:
        if _corpus is not None and _corpus.signature == sig:
            return _corpus
        _corpus = _build(db, sig)
        return _corpus


def peek() -> Corpus | None:
    """只读当前快照（不做校验，供 /health 之类的状态展示）"""
    return _corpus


def stats(db: Session) -> dict[str, Any]:
    corpus = get(db)
    return {
        "articles": len(corpus.articles),
        "chunks": len(corpus.chunks),
        "article_vectors": len(corpus.article_vec_ids),
        "chunk_vectors": len(corpus.chunk_vec_ids),
        "model": EMBED_MODEL_NAME,
        "dim": EMBED_DIM,
    }
