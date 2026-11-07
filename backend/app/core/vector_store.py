"""条文向量库：建索引 / 加载 / 语义检索（向量存于 SQLite 表 t_spec_article_vec）"""
from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from app.core import search_cache
from app.core.embedding import EMBED_DIM, EMBED_MODEL_NAME, embed_query, embed_texts, cosine_matrix
from app.models.spec import SpecArticle
from app.models.spec_vec import SpecArticleVec
from app.models.spec_doc import SpecChunk, SpecChunkVec, SpecDocument


def build_doc_text(a: SpecArticle) -> str:
    """参与向量化的文本：标题 + 关键词 + 正文（标题与关键词权重靠拼接在前体现）"""
    return f"{a.title}。{a.keywords or ''}。{a.content}"


def to_blob(vec: np.ndarray) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def from_blob(blob: bytes, dim: int = EMBED_DIM) -> np.ndarray:
    return np.frombuffer(blob, dtype=np.float32).astype(np.float32)


def reindex(db: Session) -> dict:
    """重建全部条文的向量索引"""
    articles = db.query(SpecArticle).order_by(SpecArticle.id).all()
    if not articles:
        return {"total": 0, "indexed": 0, "message": "知识库为空，无需建索引"}

    vecs = embed_texts([build_doc_text(a) for a in articles])

    # 先清空旧索引，保证模型切换后向量一致
    db.query(SpecArticleVec).delete()
    for a, v in zip(articles, vecs):
        db.add(SpecArticleVec(
            article_id=a.id,
            model=EMBED_MODEL_NAME,
            dim=EMBED_DIM,
            vec=to_blob(v),
        ))
    db.commit()
    search_cache.invalidate()
    return {"total": len(articles), "indexed": len(articles), "model": EMBED_MODEL_NAME, "dim": EMBED_DIM}


def status(db: Session) -> dict:
    total = db.query(SpecArticle).count()
    indexed = db.query(SpecArticleVec).count()
    return {
        "model": EMBED_MODEL_NAME,
        "dim": EMBED_DIM,
        "total": total,
        "indexed": indexed,
        "ready": indexed > 0,
        "missing": max(total - indexed, 0),
    }


def load_matrix(db: Session) -> tuple[list[SpecArticle], np.ndarray]:
    """加载全部已索引的条文与其向量矩阵"""
    rows = (
        db.query(SpecArticleVec, SpecArticle)
        .join(SpecArticle, SpecArticle.id == SpecArticleVec.article_id)
        .order_by(SpecArticle.id)
        .all()
    )
    if not rows:
        return [], np.zeros((0, EMBED_DIM), dtype=np.float32)
    articles = [r[1] for r in rows]
    matrix = np.vstack([from_blob(r[0].vec) for r in rows]).astype(np.float32)
    return articles, matrix


def search(db: Session, question: str, top_k: int = 5) -> list[dict[str, Any]]:
    """语义检索：返回 [{article, score}]，score 为余弦相似度（0~1）

    注意：这是「单次直读数据库」的实现，每次都会全表读取并反序列化向量，
    适合脚本/调试；线上检索路径（run_search / hybrid_answer / search_all）走
    core/search_cache 的语料快照，速度更快且结果一致。
    """
    articles, matrix = load_matrix(db)
    if not articles:
        return []
    sims = cosine_matrix(embed_query(question), matrix)
    order = np.argsort(-sims)[:top_k]
    return [{"article": articles[i], "score": float(sims[i])} for i in order]


# ============ 上传资料的片段向量（R-02 / R-03 / R-08） ============


def index_chunks(db: Session, chunks: list[SpecChunk]) -> int:
    """为指定片段建立（或更新）向量，用于导入后的增量索引"""
    if not chunks:
        return 0
    vecs = embed_texts([c.content for c in chunks])
    existing = {
        r.chunk_id: r
        for r in db.query(SpecChunkVec).filter(SpecChunkVec.chunk_id.in_([c.id for c in chunks])).all()
    }
    for c, v in zip(chunks, vecs):
        row = existing.get(c.id)
        if row:
            row.model = EMBED_MODEL_NAME
            row.dim = EMBED_DIM
            row.vec = to_blob(v)
        else:
            db.add(SpecChunkVec(chunk_id=c.id, model=EMBED_MODEL_NAME, dim=EMBED_DIM, vec=to_blob(v)))
    db.commit()
    search_cache.invalidate()
    return len(chunks)


def delete_doc_vecs(db: Session, doc_id: int, commit: bool = True) -> int:
    """删除某份资料的全部片段向量（资料更新或删除时同步索引）

    commit=False 时不提交事务，交由调用方与「删除分块 / 删除资料」合并为单次提交，
    避免中途失败留下「资料还在、向量已没」的中间态。
    """
    chunk_ids = [r[0] for r in db.query(SpecChunk.id).filter(SpecChunk.doc_id == doc_id).all()]
    removed = 0
    if chunk_ids:
        removed = (
            db.query(SpecChunkVec)
            .filter(SpecChunkVec.chunk_id.in_(chunk_ids))
            .delete(synchronize_session=False)
        )
    if commit:
        db.commit()
        search_cache.invalidate()
    return removed


def reindex_chunks(db: Session) -> dict:
    """重建全部资料片段的向量索引"""
    chunks = db.query(SpecChunk).order_by(SpecChunk.id).all()
    if not chunks:
        return {"total": 0, "indexed": 0, "message": "暂无上传资料片段"}
    vecs = embed_texts([c.content for c in chunks])
    db.query(SpecChunkVec).delete()
    for c, v in zip(chunks, vecs):
        db.add(SpecChunkVec(chunk_id=c.id, model=EMBED_MODEL_NAME, dim=EMBED_DIM, vec=to_blob(v)))
    db.commit()
    search_cache.invalidate()
    return {"total": len(chunks), "indexed": len(chunks), "model": EMBED_MODEL_NAME, "dim": EMBED_DIM}


def load_chunk_matrix(db: Session) -> tuple[list[SpecChunk], list[SpecDocument], np.ndarray]:
    rows = (
        db.query(SpecChunkVec, SpecChunk, SpecDocument)
        .join(SpecChunk, SpecChunk.id == SpecChunkVec.chunk_id)
        .join(SpecDocument, SpecDocument.id == SpecChunk.doc_id)
        .order_by(SpecChunk.id)
        .all()
    )
    if not rows:
        return [], [], np.zeros((0, EMBED_DIM), dtype=np.float32)
    chunks = [r[1] for r in rows]
    docs = [r[2] for r in rows]
    matrix = np.vstack([from_blob(r[0].vec) for r in rows]).astype(np.float32)
    return chunks, docs, matrix


def search_chunks(db: Session, question: str, top_k: int = 5) -> list[dict[str, Any]]:
    """片段语义检索：返回 [{chunk, doc, score}]

    同为单次直读实现，线上路径请用语料快照（见 search 的说明）。
    """
    chunks, docs, matrix = load_chunk_matrix(db)
    if not chunks:
        return []
    sims = cosine_matrix(embed_query(question), matrix)
    order = np.argsort(-sims)[:top_k]
    return [{"chunk": chunks[i], "doc": docs[i], "score": float(sims[i])} for i in order]


def search_all(db: Session, question: str, top_k: int = 5) -> list[dict[str, Any]]:
    """统一检索：合并条文与上传资料片段，按语义分排序后取 top_k

    返回 [{"kind": "article"|"chunk", "score": float, "article"|"chunk"/"doc": ...}]
    走语料快照取向量矩阵，避免每次调用重新读库并逐行反序列化。
    """
    from app.core import search_cache

    items: list[dict[str, Any]] = []
    try:
        corpus = search_cache.get(db)
    except Exception:  # noqa: BLE001  快照不可用时退化为无结果，由调用方提示资料不足
        return []
    try:
        if corpus.article_matrix.size:
            sims = cosine_matrix(embed_query(question), corpus.article_matrix)
            for i in np.argsort(-sims)[:top_k]:
                items.append({
                    "kind": "article",
                    "score": float(sims[i]),
                    "article": corpus.article_by_id[corpus.article_vec_ids[i]],
                })
    except Exception:  # noqa: BLE001  条文索引不可用时跳过
        pass
    try:
        if corpus.chunk_matrix.size:
            sims = cosine_matrix(embed_query(question), corpus.chunk_matrix)
            for i in np.argsort(-sims)[:top_k]:
                c = corpus.chunk_by_id.get(corpus.chunk_vec_ids[i])
                if c is None:
                    continue
                items.append({
                    "kind": "chunk",
                    "score": float(sims[i]),
                    "chunk": c,
                    "doc": corpus.docs.get(c.doc_id),
                })
    except Exception:  # noqa: BLE001
        pass
    items.sort(key=lambda x: -x["score"])
    return items[:top_k]


def to_citation(item: dict[str, Any]) -> dict[str, Any]:
    """把检索结果统一成引用结构；片段来源带 chunk_index，便于定位到片段"""
    score = round(float(item.get("score", 0.0)), 3)
    if item["kind"] == "article":
        a: SpecArticle = item["article"]
        return {
            "id": a.id,
            "source_type": "article",
            "doc_name": a.spec_name,
            "spec": a.spec_name,
            "article_no": a.article_no,
            "title": a.title,
            "category": a.category,
            "content": a.content,
            "score": score,
            "chunk_index": None,
        }
    c: SpecChunk = item["chunk"]
    d: SpecDocument | None = item.get("doc")
    doc_name = d.name if d else "未知资料"
    return {
        "id": c.id,
        "source_type": "doc",
        "doc_name": doc_name,
        "spec": doc_name,
        "article_no": f"片段#{c.chunk_index + 1}",
        "title": doc_name,
        "category": "上传资料",
        "content": c.content,
        "score": score,
        "chunk_index": c.chunk_index,
    }
