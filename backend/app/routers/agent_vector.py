"""施工规范问答助手 · 向量语义检索（离线混合模式：语义向量 + 关键词打分融合）

- 向量模型：bge-small-zh-v1.5（本地 ONNX，离线推理）
- 向量存储：SQLite 表 t_spec_article_vec
- 索引未建立时自动降级为纯关键词检索，接口永不失败
"""
import time

import numpy as np
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core import search_cache
from app.core.deps import get_current_user, require_roles
from app.core.embedding import cosine_matrix, embed_query
from app.core.text_score import score_tokens, tokens as _tokens
from app.core.vector_store import reindex, reindex_chunks, status, to_citation
from app.database import get_db
from app.models.spec import QaLog
from app.models.spec_doc import SpecChunk, SpecDocument
from app.models.spec_doc import SpecChunkVec
from app.routers.agent import _build_answer  # 复用现有离线回答组织逻辑
from app.schemas.common import ok

router = APIRouter(prefix="/agent", tags=["施工规范问答助手-向量检索"])

# 融合权重：语义 0.55 + 关键词 0.45
W_VEC = 0.55
W_KW = 0.45
# 语义相似度阈值：低于该值认为语义不可靠，仅保留关键词结果
VEC_FLOOR = 0.30


def _hybrid_confidence(scored, vec_scores: dict, kw_raw: dict, coverage_map: dict) -> str:
    """混合模式置信度：语义相似度为主，关键词命中为辅"""
    if not scored:
        return "low"
    top = scored[0][2]
    top_vec = vec_scores.get(top.id, 0.0)
    top_kw = kw_raw.get(top.id, 0.0)
    top_cov = coverage_map.get(top.id, 0.0)
    if top_vec >= 0.62 or (top_kw >= 15 and top_cov >= 0.3):
        return "high"
    if top_vec >= 0.45:
        return "medium"
    return "low"


class AgentHybridRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500, description="用户问题")
    top_k: int = Field(default=3, ge=1, le=5, description="返回条文数")


@router.get("/vector-status")
def vector_status(_=Depends(get_current_user)):
    """语义索引状态（条文与上传资料各自的覆盖情况）"""
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        st = status(db)
        st["doc_count"] = db.query(SpecDocument).count()
        st["chunk_total"] = db.query(SpecChunk).count()
        st["chunk_indexed"] = db.query(SpecChunkVec).count()
        return ok(st)
    finally:
        db.close()


@router.post("/reindex")
def rebuild_index(user=Depends(require_roles("admin"))):
    """重建语义向量索引（仅管理员）"""
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        result = reindex(db)
        # 同时重建上传资料的片段向量，保证两部分索引一致
        result["chunks"] = reindex_chunks(db)
        return ok(result)
    finally:
        db.close()


def hybrid_answer(
    db: Session,
    question: str,
    top_k: int = 3,
    user_id: int | None = None,
) -> dict:
    """混合问答核心实现（HTTP 接口与评估接口共用）

    user_id 为 None 时不写问答日志——评估跑分不应污染用户的问答历史。
    """
    started = time.perf_counter()
    question = (question or "").strip()
    q_lower = question.lower()
    q_tokens = _tokens(question)

    # 检索统一走语料快照：条文/片段文本与分词结果已预先生成，向量矩阵也是连续数组，
    # 这里不再逐条读库、逐条反序列化；快照由数据库签名校验，内容变了会自动重建。
    corpus = search_cache.get(db)
    articles = corpus.articles
    ready = corpus.ready
    used_vector = False

    # 1) 语义向量打分
    vec_scores: dict[int, float] = {}
    try:
        if ready:
            sims = cosine_matrix(embed_query(question), corpus.article_matrix)
            for i in np.argsort(-sims)[: max(top_k * 4, 10)]:
                if sims[i] >= VEC_FLOOR:
                    vec_scores[corpus.article_vec_ids[i]] = float(sims[i])
            used_vector = bool(vec_scores)
    except Exception:  # noqa: BLE001  向量不可用时静默降级
        vec_scores = {}

    # 2) 关键词打分（复用离线逻辑，保证兜底）
    kw_raw: dict[int, float] = {}
    hits_map: dict[int, list] = {}
    coverage_map: dict[int, float] = {}
    for a in articles:
        score, coverage, hits = score_tokens(q_lower, q_tokens, a.kws, a.title_tokens, a.tokens)
        if score > 0:
            kw_raw[a.id] = score
            hits_map[a.id] = hits
            coverage_map[a.id] = coverage

    kw_max = max(kw_raw.values()) if kw_raw else 0.0

    # 3) 融合排序
    merged: dict[int, float] = {}
    for a in articles:
        vec = vec_scores.get(a.id, 0.0)
        kw = (kw_raw.get(a.id, 0.0) / kw_max) if kw_max else 0.0
        final = W_VEC * vec + W_KW * kw
        if final > 0:
            merged[a.id] = final

    ranked_ids = sorted(merged, key=lambda i: -merged[i])[:top_k]
    id_to_article = {a.id: a for a in articles}
    scored = [
        (
            merged[i],
            coverage_map.get(i, 0.0),
            id_to_article[i],
            hits_map.get(i, []),
        )
        for i in ranked_ids
    ]

    # 4) 已上传资料片段（语义召回，与条文并行，使上传资料也能被问答引用）
    chunk_citations = []
    try:
        if ready and corpus.chunk_matrix.size:
            sims = cosine_matrix(embed_query(question), corpus.chunk_matrix)
            for i in np.argsort(-sims)[:3]:
                if sims[i] < VEC_FLOOR:
                    continue
                c = corpus.chunk_by_id.get(corpus.chunk_vec_ids[i])
                if c is None:
                    continue
                chunk_citations.append(to_citation({
                    "kind": "chunk",
                    "score": float(sims[i]),
                    "chunk": c,
                    "doc": corpus.docs.get(c.doc_id),
                }))
    except Exception:  # noqa: BLE001  片段索引不可用时忽略
        chunk_citations = []
    if chunk_citations:
        used_vector = True

    # _build_answer 的置信度基于关键词原始分（0~数十），对融合分不适用，这里单独判定
    answer, _ = _build_answer(scored)
    confidence = _hybrid_confidence(scored, vec_scores, kw_raw, coverage_map)

    def _chunk_block(items, limit=None) -> str:
        return "\n\n".join(
            f"[{i}] 《{c['doc_name']}》片段 #{c['chunk_index'] + 1}（语义分 {c['score']}）\n"
            f"{c['content'][:limit] if limit else c['content']}"
            for i, c in enumerate(items, 1)
        )

    if confidence == "low":
        # 资料不足：明确说明，不把弱匹配当依据展示（R-07，避免伪造出处）
        if chunk_citations:
            answer = (
                "规范条文库中未检索到可靠依据，仅在已上传资料中找到以下片段，请核对原文确认：\n\n"
                + _chunk_block(chunk_citations)
            )
            citations = chunk_citations
        else:
            answer = (
                "抱歉，规范知识库中未检索到与您问题相关的可靠依据，无法给出带条号的结论。\n"
                "建议换一种说法（例如直接说“瓦斯超限”“爆破警戒距离”），"
                "或先在右侧「资料管理」导入相关资料后再提问。"
            )
            citations = []
    else:
        if not scored and chunk_citations:
            answer = (
                "规范条文库未检索到匹配条文，但在已上传资料中找到以下内容：\n\n"
                + _chunk_block(chunk_citations)
            )
            confidence = "medium"
        elif chunk_citations:
            answer += "\n\n【相关资料片段】\n" + _chunk_block(chunk_citations, limit=220)
        citations = [
            {
                "id": s[2].id,
                "spec": s[2].spec_name,
                "article_no": s[2].article_no,
                "title": s[2].title,
                "category": s[2].category,
                "content": s[2].content,
                "score": round(s[0], 3),
                "vector_score": round(vec_scores.get(s[2].id, 0.0), 3),
                "keyword_score": round(kw_raw.get(s[2].id, 0.0), 1),
                "matched_keywords": s[3],
            }
            for s in scored
        ] + chunk_citations

    # 评估跑分（user_id 为 None）不落问答日志，避免污染用户问答历史
    if user_id is not None:
        log = QaLog(user_id=user_id, question=question[:500], answer=answer, matched=len(scored), source="offline")
        db.add(log)
        db.commit()

    return {
        "question": question,
        "answer": answer,
        "confidence": confidence,
        "citations": citations,
        # 本次实际召回的条目 id 集合（条文 id + 片段 id），供评估「防编造引用」规则校验
        "recall_ids": [s[2].id for s in scored] + [c["id"] for c in chunk_citations],
        "used_vector": used_vector,
        "elapsed_ms": int((time.perf_counter() - started) * 1000),
    }


@router.post("/ask-hybrid")
def ask_hybrid(
    body: AgentHybridRequest,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    """混合问答：语义向量 + 关键词融合检索；索引未就绪时自动降级为纯关键词"""
    return ok(hybrid_answer(db, body.question, body.top_k, user_id=user.id))
