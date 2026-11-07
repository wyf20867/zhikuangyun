"""施工规范问答助手 · 资料入库、分块、索引同步与独立检索

对应 RAG 验收项：
- R-01 支持明确声明的文档格式（.txt / .md / .pdf / .docx / .doc），空文件、超限、不支持格式有明确反馈
- R-02 提取文本并分块（长度与重叠可调，可查看分块内容）
- R-03 生成并存储向量及来源信息（片段可追溯到资料与片段编号）
- R-04 可独立调用和检查的检索流程（top_k / 模式 / 权重 / 阈值均可调，便于对比）
- R-08 资料更新或删除后的索引同步（失效内容不再进入新检索结果）
"""
import hashlib
import time
from typing import Any

import numpy as np
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, or_
from sqlalchemy.orm import Session

from app.core import search_cache
from app.core.chunker import (
    DEFAULT_CHUNK_SIZE,
    DEFAULT_OVERLAP,
    MAX_CHUNK_SIZE,
    MIN_CHUNK_SIZE,
    chunk_text,
    validate_params,
)
from app.core.deps import get_current_user, require_roles
from app.core.embedding import cosine_matrix, embed_query
from app.core.text_score import score_tokens, tokens
from app.core.vector_store import (
    build_doc_text,
    delete_doc_vecs,
    embed_texts,
    EMBED_DIM,
    EMBED_MODEL_NAME,
    index_chunks,
    reindex_chunks,
    to_blob,
    to_citation,
)
from app.database import get_db
from app.models.spec import SpecArticle
from app.models.spec_doc import SpecChunk, SpecDocument
from app.models.spec_vec import SpecArticleVec
from app.schemas.common import ok

router = APIRouter(prefix="/agent", tags=["施工规范问答助手-资料入库"])

# 明确声明支持的文档格式（覆盖纯文本与常见办公/PDF 文档）
ALLOWED_EXT = {".txt", ".md", ".markdown", ".pdf", ".docx", ".doc"}
MAX_FILE_BYTES = 20 * 1024 * 1024     # 单文件 20MB 上限
MAX_TEXT_CHARS = 2_000_000            # 正文字符数上限


def _bad(msg: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)


def _ext_of(filename: str) -> str:
    idx = filename.rfind(".")
    return filename[idx:].lower() if idx > 0 else ""


def _extract_text(ext: str, data: bytes) -> str:
    """按扩展名选择解析器，把上传文件转换为纯文本（解析失败抛 400）"""
    if ext in (".txt", ".md", ".markdown"):
        # 纯文本：多编码容错解码
        text = None
        for enc in ("utf-8", "gbk", "utf-16"):
            try:
                text = data.decode(enc)
                break
            except (UnicodeDecodeError, LookupError):
                continue
        if text is None:
            raise _bad("文件编码无法识别，请转换为 UTF-8 编码后重试")
        return text
    if ext == ".pdf":
        try:
            import fitz  # PyMuPDF
        except ImportError:
            raise _bad("服务端未安装 PDF 解析依赖（pymupdf），请联系管理员")
        try:
            doc = fitz.open(stream=data, filetype="pdf")
            parts = [page.get_text() for page in doc]
            doc.close()
            return "\n".join(parts)
        except Exception as e:  # noqa: BLE001
            raise _bad(f"PDF 解析失败：{e}")
    if ext in (".docx", ".doc"):
        try:
            from docx import Document
        except ImportError:
            raise _bad("服务端未安装 Word 解析依赖（python-docx），请联系管理员")
        try:
            doc = Document(__import__("io").BytesIO(data))
            parts = [p.text for p in doc.paragraphs if p.text.strip()]
            for table in doc.tables:
                for row in table.rows:
                    parts.append(" | ".join(c.text for c in row.cells))
            return "\n".join(parts)
        except Exception as e:  # noqa: BLE001
            raise _bad(f"Word 文档解析失败：{e}")
    raise _bad(f"不支持的文件格式：{ext}")


async def _read_upload(file: UploadFile) -> tuple[str, str, str]:
    """读取并校验上传文件，返回 (纯文本, 扩展名, 原始文件 SHA-256)；不合法时抛 400"""
    ext = _ext_of(file.filename or "")
    if ext not in ALLOWED_EXT:
        raise _bad(f"不支持的文件格式：{ext or '未知'}，当前支持 {', '.join(sorted(ALLOWED_EXT))}")
    data = await file.read()
    if not data:
        raise _bad("文件内容为空，请上传包含正文的文档")
    if len(data) > MAX_FILE_BYTES:
        raise _bad(f"文件超过 {MAX_FILE_BYTES // 1024 // 1024}MB 上限（当前 {len(data) // 1024}KB）")

    digest = hashlib.sha256(data).hexdigest()
    text = _extract_text(ext, data)
    if not text.strip():
        raise _bad("文件内容为空或仅含空白字符（PDF/Word 中未提取到可见文字）")
    if len(text) > MAX_TEXT_CHARS:
        raise _bad(f"正文超过 {MAX_TEXT_CHARS} 字上限（当前 {len(text)} 字），请拆分或精简后上传")
    return text, ext.replace(".", ""), digest


def _write_document(
    db: Session,
    name: str,
    fmt: str,
    text: str,
    chunk_size: int,
    overlap: int,
    user_id: int | None,
    doc: SpecDocument | None = None,
    content_hash: str | None = None,
) -> SpecDocument:
    """写入或替换一份资料：重建分块并同步向量索引"""
    try:
        chunks = chunk_text(text, chunk_size=chunk_size, overlap=overlap)
    except ValueError as e:
        raise _bad(str(e))
    if not chunks:
        raise _bad("分块结果为空，请检查文件内容")

    if doc is not None:
        # 覆盖更新：先删除旧分块及其向量，保证失效内容不再被检索到（R-08）
        # 两步合并为一次提交，避免中途失败留下"旧分块还在、向量已删"的不一致状态
        db.query(SpecChunk).filter(SpecChunk.doc_id == doc.id).delete(synchronize_session=False)
        delete_doc_vecs(db, doc.id, commit=False)
        db.commit()
        doc.name = name
        doc.source_format = fmt
        doc.char_count = len(text)
        doc.content_hash = content_hash
        doc.chunk_size = chunk_size
        doc.chunk_overlap = overlap
    else:
        doc = SpecDocument(
            name=name, source_format=fmt, char_count=len(text), content_hash=content_hash,
            chunk_size=chunk_size, chunk_overlap=overlap, created_by=user_id,
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)

    chunk_objs = [
        SpecChunk(doc_id=doc.id, chunk_index=i, content=c, char_len=len(c))
        for i, c in enumerate(chunks)
    ]
    db.add_all(chunk_objs)
    db.commit()

    indexed = index_chunks(db, chunk_objs)
    doc.chunk_count = len(chunk_objs)
    doc.indexed = indexed
    db.commit()
    db.refresh(doc)
    return doc


def _doc_brief(d: SpecDocument) -> dict[str, Any]:
    return {
        "id": d.id,
        "name": d.name,
        "source_format": d.source_format,
        "char_count": d.char_count,
        "chunk_count": d.chunk_count,
        "chunk_size": d.chunk_size,
        "chunk_overlap": d.chunk_overlap,
        "indexed": d.indexed,
        "created_at": d.created_at.strftime("%Y-%m-%d %H:%M:%S") if d.created_at else None,
        "updated_at": d.updated_at.strftime("%Y-%m-%d %H:%M:%S") if d.updated_at else None,
    }


# ============ 资料导入与维护（R-01 / R-02 / R-08） ============


def _find_duplicate(
    db: Session, digest: str, name: str, char_count: int, exclude_id: int | None = None
) -> SpecDocument | None:
    """查找重复资料：优先按文件内容哈希；历史数据（无哈希）按「同名 + 同字数」兜底"""
    q = db.query(SpecDocument).filter(SpecDocument.content_hash == digest)
    if exclude_id is not None:
        q = q.filter(SpecDocument.id != exclude_id)
    dup = q.first()
    if dup:
        return dup
    q2 = db.query(SpecDocument).filter(
        SpecDocument.content_hash.is_(None),
        SpecDocument.name == name,
        SpecDocument.char_count == char_count,
    )
    if exclude_id is not None:
        q2 = q2.filter(SpecDocument.id != exclude_id)
    return q2.first()


def _dup_error(doc: SpecDocument) -> HTTPException:
    when = doc.created_at.strftime("%Y-%m-%d %H:%M") if doc.created_at else "此前"
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=(
            f"该文件已于 {when} 导入过（《{doc.name}》，{doc.char_count} 字），"
            f"不允许重复导入；如需替换内容请在列表中对该资料执行「重建索引」或直接删除后重新上传"
        ),
    )


@router.post("/documents")
async def upload_document(
    file: UploadFile = File(..., description="资料文件，支持 .txt / .md / .pdf / .docx / .doc"),
    chunk_size: int = Query(default=DEFAULT_CHUNK_SIZE, ge=MIN_CHUNK_SIZE, le=MAX_CHUNK_SIZE),
    overlap: int = Query(default=DEFAULT_OVERLAP, ge=0, le=200),
    db: Session = Depends(get_db),
    user=Depends(require_roles("admin")),
):
    """导入资料：校验格式 → 提取文本 → 查重 → 分块 → 生成向量并入库"""
    started = time.perf_counter()
    try:
        validate_params(chunk_size, overlap)
    except ValueError as e:
        raise _bad(str(e))

    text, fmt, digest = await _read_upload(file)
    name = file.filename or "未命名资料"
    dup = _find_duplicate(db, digest, name, len(text))
    if dup:
        raise _dup_error(dup)

    doc = _write_document(
        db, name, fmt, text, chunk_size, overlap, user.id, content_hash=digest
    )
    return ok({
        "doc": _doc_brief(doc),
        "elapsed_ms": int((time.perf_counter() - started) * 1000),
        "message": f"已导入《{doc.name}》，切分为 {doc.chunk_count} 个片段并建立向量索引",
    })


@router.get("/documents")
def list_documents(
    db: Session = Depends(get_db),
    _=Depends(get_current_user),
):
    """已导入资料列表（按添加时间倒序，最新导入的排在最前面）"""
    # created_at 精度到秒，同一秒内连续导入时用自增 ID 倒序兜底，保证顺序稳定
    docs = (
        db.query(SpecDocument)
        .order_by(desc(SpecDocument.created_at), desc(SpecDocument.id))
        .all()
    )
    return ok({"total": len(docs), "list": [_doc_brief(d) for d in docs]})


@router.get("/documents/{doc_id}/chunks")
def list_chunks(
    doc_id: int,
    db: Session = Depends(get_db),
    _=Depends(get_current_user),
):
    """查看某份资料的分块内容（R-02：能查看或输出分块内容）"""
    doc = db.query(SpecDocument).filter(SpecDocument.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="资料不存在")
    chunks = (
        db.query(SpecChunk)
        .filter(SpecChunk.doc_id == doc_id)
        .order_by(SpecChunk.chunk_index)
        .all()
    )
    return ok({
        "doc": _doc_brief(doc),
        "total": len(chunks),
        "list": [
            {
                "id": c.id,
                "chunk_index": c.chunk_index,
                "char_len": c.char_len,
                "content": c.content,
            }
            for c in chunks
        ],
    })


@router.put("/documents/{doc_id}")
async def update_document(
    doc_id: int,
    file: UploadFile = File(..., description="替换资料内容的新文件"),
    chunk_size: int = Query(default=DEFAULT_CHUNK_SIZE, ge=MIN_CHUNK_SIZE, le=MAX_CHUNK_SIZE),
    overlap: int = Query(default=DEFAULT_OVERLAP, ge=0, le=200),
    db: Session = Depends(get_db),
    user=Depends(require_roles("admin")),
):
    """更新资料：重新分块并同步向量，旧片段不会继续被检索到（R-08）"""
    started = time.perf_counter()
    doc = db.query(SpecDocument).filter(SpecDocument.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="资料不存在")
    try:
        validate_params(chunk_size, overlap)
    except ValueError as e:
        raise _bad(str(e))

    text, fmt, digest = await _read_upload(file)
    dup = _find_duplicate(db, digest, file.filename or doc.name, len(text), exclude_id=doc.id)
    if dup:
        raise _dup_error(dup)

    doc = _write_document(
        db, file.filename or doc.name, fmt, text, chunk_size, overlap, user.id,
        doc=doc, content_hash=digest,
    )
    return ok({
        "doc": _doc_brief(doc),
        "elapsed_ms": int((time.perf_counter() - started) * 1000),
        "message": f"《{doc.name}》已更新，重新切分为 {doc.chunk_count} 个片段并重建索引",
    })


@router.delete("/documents/{doc_id}")
def delete_document(
    doc_id: int,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    """删除资料：连同分块与向量一起删除，失效内容不再进入检索（R-08）"""
    doc = db.query(SpecDocument).filter(SpecDocument.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="资料不存在")
    name = doc.name
    try:
        # 向量 / 分块 / 资料三步在同一事务内完成：
        # 任一步失败整体回滚，不会出现「资料还在列表、向量已删、检索查不到」的中间态
        removed_vecs = delete_doc_vecs(db, doc_id, commit=False)
        db.query(SpecChunk).filter(SpecChunk.doc_id == doc_id).delete(synchronize_session=False)
        db.delete(doc)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return ok({"message": f"已删除《{name}》及其 {removed_vecs} 条片段向量"})


@router.post("/documents/{doc_id}/reindex")
def reindex_document(
    doc_id: int,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    """手动重建某份资料的向量索引（索引异常时的恢复手段）"""
    doc = db.query(SpecDocument).filter(SpecDocument.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="资料不存在")
    chunks = db.query(SpecChunk).filter(SpecChunk.doc_id == doc_id).order_by(SpecChunk.chunk_index).all()
    if not chunks:
        raise _bad("该资料没有分块，无法建立索引")
    indexed = index_chunks(db, chunks)
    doc.indexed = indexed
    db.commit()
    return ok({"doc_id": doc_id, "indexed": indexed, "message": f"已重建 {indexed} 条片段向量"})


@router.post("/documents/reindex-all")
def reindex_all_documents(
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    """重建全部上传资料的向量索引"""
    return ok(reindex_chunks(db))


# ============ 独立检索（R-04） ============


class AgentSearchRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500, description="检索问题")
    top_k: int = Field(default=5, ge=1, le=20, description="返回候选数 K")
    mode: str = Field(default="hybrid", description="检索模式：vector 纯语义 / keyword 纯关键词 / hybrid 融合")
    source: str = Field(default="all", description="检索范围：all 全部 / article 仅条文 / doc 仅上传资料")
    w_vec: float = Field(default=0.55, ge=0.0, le=1.0, description="融合时语义权重")
    w_kw: float = Field(default=0.45, ge=0.0, le=1.0, description="融合时关键词权重")
    vec_floor: float = Field(default=0.30, ge=0.0, le=1.0, description="语义相似度阈值，低于该值视为不可靠")


# 关键词打分的占位入参：片段没有标题与人工关键词，预先备好空值避免每次新建
_EMPTY_KWS: list[str] = []
_EMPTY_TOKENS: set[str] = set()


def _vec_hits(matrix, ids: list[int], question: str, limit: int, floor: float) -> dict[int, float]:
    """从快照向量矩阵取语义分前 limit 个（且 >= floor）的 id → 相似度

    向量不可用（模型缺失 / 索引为空 / 维度不匹配）时返回空字典，
    由调用方降级为纯关键词检索——检索接口不应因为语义侧异常而整体失败。
    """
    if matrix.size == 0:
        return {}
    try:
        sims = cosine_matrix(embed_query(question), matrix)
    except Exception:  # noqa: BLE001
        return {}
    order = np.argsort(-sims)[: min(limit, len(ids))]
    return {ids[i]: float(sims[i]) for i in order if sims[i] >= floor}


def _collect(
    corpus,
    question: str,
    top_k: int,
    source: str,
    vec_floor: float,
    need_vec: bool = True,
    need_kw: bool = True,
) -> list[dict[str, Any]]:
    """一次算好候选池：语义分与关键词分同时就位，供三种检索模式复用

    语料快照已预分词，这里只剩集合求交与矩阵乘，近千块也只要 1~2ms；
    同一个问题评估时要在 vector / keyword / hybrid 下各判一次，共用这一份候选池即可。
    need_vec / need_kw 与历史实现保持一致：纯关键词模式不触发向量化（避免白等模型加载），
    纯语义模式不算关键词分（省掉近千次集合求交）。
    """
    q_lower = question.lower()
    q_tokens = tokens(question)
    limit = max(top_k * 4, 20)
    cands: list[dict[str, Any]] = []

    # ---- 条文 ----
    if source in ("all", "article"):
        vec_map = (
            _vec_hits(corpus.article_matrix, corpus.article_vec_ids, question, limit, vec_floor)
            if need_vec else {}
        )
        for a in corpus.articles:
            kw, _cov, hits = (
                score_tokens(q_lower, q_tokens, a.kws, a.title_tokens, a.tokens)
                if need_kw else (0.0, 0.0, [])
            )
            cands.append({
                "kind": "article", "vec": vec_map.get(a.id, 0.0), "kw": kw,
                "hits": hits, "ref": a, "doc": None, "ord": len(cands),
            })

    # ---- 上传资料片段 ----
    if source in ("all", "doc"):
        chunk_vec = (
            _vec_hits(corpus.chunk_matrix, corpus.chunk_vec_ids, question, limit, vec_floor)
            if need_vec else {}
        )
        docs_map = corpus.docs
        for c in corpus.chunks:
            kw, _cov, _hits = (
                score_tokens(q_lower, q_tokens, _EMPTY_KWS, _EMPTY_TOKENS, c.tokens)
                if need_kw else (0.0, 0.0, [])
            )
            cands.append({
                "kind": "chunk", "vec": chunk_vec.get(c.id, 0.0), "kw": kw,
                "hits": [], "ref": c, "doc": docs_map.get(c.doc_id), "ord": len(cands),
            })
    return cands


def _rank(
    cands: list[dict[str, Any]],
    mode: str,
    top_k: int,
    w_vec: float,
    w_kw: float,
) -> tuple[list[dict[str, Any]], float, float]:
    """按指定模式对候选池加权排序，返回 (前 top_k 候选, 实际语义权重, 实际关键词权重)

    排序键取 (-融合分, 候选原始序)，与历史版本「先构造同序候选再做稳定排序」等价，
    保证同一份语料下结果顺序完全不变（评估基线不受影响）。
    """
    if mode == "vector":
        w_vec, w_kw = 1.0, 0.0
    elif mode == "keyword":
        w_vec, w_kw = 0.0, 1.0

    kw_max = max((c["kw"] for c in cands), default=0.0)
    picked: list[dict[str, Any]] = []
    for c in cands:
        kw_norm = (c["kw"] / kw_max) if kw_max else 0.0
        c["final"] = w_vec * c["vec"] + w_kw * kw_norm
        if c["final"] > 0:
            picked.append(c)
    picked.sort(key=lambda c: (-c["final"], c["ord"]))
    return picked[:top_k], w_vec, w_kw


def _payload(
    question: str,
    picked: list[dict[str, Any]],
    *,
    mode: str,
    source: str,
    top_k: int,
    w_vec: float,
    w_kw: float,
    vec_floor: float,
    ready: bool,
    started: float,
) -> dict:
    results = []
    for c in picked:
        item: dict[str, Any] = {"kind": c["kind"], "score": c["final"]}
        if c["kind"] == "article":
            item["article"] = c["ref"]
        else:
            item["chunk"] = c["ref"]
            item["doc"] = c["doc"]
        cit = to_citation(item)
        cit["vector_score"] = round(c["vec"], 3)
        cit["keyword_score"] = round(c["kw"], 1)
        cit["matched_keywords"] = c["hits"]
        results.append(cit)

    return {
        "question": question,
        "params": {
            "top_k": top_k, "mode": mode, "source": source,
            "w_vec": w_vec, "w_kw": w_kw, "vec_floor": vec_floor,
            "vector_ready": ready,
        },
        "total": len(results),
        "candidates": results,
        "elapsed_ms": int((time.perf_counter() - started) * 1000),
    }


def run_search(
    db: Session,
    question: str,
    top_k: int = 5,
    mode: str = "hybrid",
    source: str = "all",
    w_vec: float = 0.55,
    w_kw: float = 0.45,
    vec_floor: float = 0.30,
    corpus=None,
) -> dict:
    """独立检索核心实现

    抽成函数供 HTTP 接口与评估接口（/agent/eval/run）共用，
    避免评估时再对自己发一轮 HTTP 请求。
    """
    started = time.perf_counter()
    question = (question or "").strip()
    corpus = corpus or search_cache.get(db)
    cands = _collect(
        corpus, question, top_k, source, vec_floor,
        need_vec=mode in ("vector", "hybrid"),
        need_kw=mode in ("keyword", "hybrid"),
    )
    picked, w_vec, w_kw = _rank(cands, mode, top_k, w_vec, w_kw)
    return _payload(
        question, picked,
        mode=mode, source=source, top_k=top_k, w_vec=w_vec, w_kw=w_kw,
        vec_floor=vec_floor, ready=corpus.ready, started=started,
    )


def run_search_multi(
    db: Session,
    question: str,
    top_k: int = 5,
    modes: tuple[str, ...] = ("vector", "keyword", "hybrid"),
    source: str = "all",
    vec_floor: float = 0.30,
    w_vec: float = 0.55,
    w_kw: float = 0.45,
    corpus=None,
) -> dict[str, dict]:
    """同一问题一次检索、多种模式分别排序（评估对比用）

    候选池只构建一次，各模式仅重算加权与排序，结果与逐个 run_search 完全一致，
    但把「读语料 + 打分」从 3 遍压到 1 遍。

    注意：各模式共用同一份打分明细，因此 keyword 结果里也会带出 vector_score、
    vector 结果里也会带出 keyword_score（仅作展示参考，不参与该模式的融合计算）；
    逐模式的对外接口 run_search 仍按旧口径只计算本模式需要的分量。
    """
    started = time.perf_counter()
    question = (question or "").strip()
    corpus = corpus or search_cache.get(db)
    cands = _collect(corpus, question, top_k, source, vec_floor)
    out: dict[str, dict] = {}
    for m in modes:
        picked, m_w_vec, m_w_kw = _rank(cands, m, top_k, w_vec, w_kw)
        out[m] = _payload(
            question, picked,
            mode=m, source=source, top_k=top_k, w_vec=m_w_vec, w_kw=m_w_kw,
            vec_floor=vec_floor, ready=corpus.ready, started=started,
        )
    return out


@router.post("/search")
def agent_search(
    body: AgentSearchRequest,
    db: Session = Depends(get_db),
    _=Depends(get_current_user),
):
    """独立检索接口：返回前 K 个候选片段、来源与分数，参数可调便于对比（不调用生成模型）"""
    if body.mode not in ("vector", "keyword", "hybrid"):
        raise _bad("mode 只能是 vector / keyword / hybrid")
    if body.source not in ("all", "article", "doc"):
        raise _bad("source 只能是 all / article / doc")
    return ok(run_search(
        db,
        question=body.question,
        top_k=body.top_k,
        mode=body.mode,
        source=body.source,
        w_vec=body.w_vec,
        w_kw=body.w_kw,
        vec_floor=body.vec_floor,
    ))


# ============ 条文增删改（R-08：已有知识变更时同步索引） ============


@router.get("/articles")
def list_articles(
    keyword: str | None = Query(default=None, description="按条文号 / 标题 / 正文模糊匹配"),
    category: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
    _=Depends(get_current_user),
):
    """内置规范条文列表（只读）

    系统初始化时写入的基线知识库（t_spec_article），与「上传资料」相互独立：
    问答与检索会自动使用它们，但不出现在 /documents 的上传资料列表里，
    也没有上传/删除入口。前端「文档列表」页会调用本接口按规程名分组，
    把内置规程作为只读条目一并展示（可查看条文，不可删除/重建索引）。
    这里额外返回 indexed 标记，便于确认每条是否已建立向量。
    """
    q = db.query(SpecArticle)
    if keyword and keyword.strip():
        like = f"%{keyword.strip()}%"
        q = q.filter(or_(
            SpecArticle.article_no.like(like),
            SpecArticle.title.like(like),
            SpecArticle.content.like(like),
        ))
    if category:
        q = q.filter(SpecArticle.category == category)
    total = q.count()
    rows = q.order_by(SpecArticle.id).offset((page - 1) * page_size).limit(page_size).all()
    indexed_ids = {r[0] for r in db.query(SpecArticleVec.article_id).all()}
    categories = [r[0] for r in db.query(SpecArticle.category).distinct().all() if r[0]]
    return ok({
        "total": total,
        "page": page,
        "page_size": page_size,
        "indexed_total": len(indexed_ids),
        "categories": categories,
        "list": [
            {
                "id": a.id,
                "spec_name": a.spec_name,
                "article_no": a.article_no,
                "title": a.title,
                "category": a.category,
                "keywords": a.keywords,
                "content": a.content,
                "indexed": a.id in indexed_ids,
            }
            for a in rows
        ],
    })


class ArticleCreate(BaseModel):
    spec_name: str = Field(..., min_length=1, max_length=100)
    article_no: str = Field(..., min_length=1, max_length=50)
    title: str = Field(..., min_length=1, max_length=200)
    category: str | None = Field(default=None, max_length=50)
    content: str = Field(..., min_length=1)
    keywords: str | None = Field(default=None, max_length=255)


class ArticleUpdate(BaseModel):
    spec_name: str | None = Field(default=None, max_length=100)
    article_no: str | None = Field(default=None, max_length=50)
    title: str | None = Field(default=None, max_length=200)
    category: str | None = Field(default=None, max_length=50)
    content: str | None = Field(default=None)
    keywords: str | None = Field(default=None, max_length=255)


@router.post("/articles")
def create_article(
    body: ArticleCreate,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    """新增条文并自动建立向量索引，确保语义检索立即可见（R-08：新增即同步索引）"""
    a = SpecArticle(**body.model_dump())
    db.add(a)
    db.commit()
    db.refresh(a)
    # 增量建立该条文的向量（与 reindex 同源）；若嵌入失败不影响条文本身
    indexed = 0
    try:
        vec = embed_texts([build_doc_text(a)])[0]
        db.add(SpecArticleVec(article_id=a.id, model=EMBED_MODEL_NAME, dim=EMBED_DIM, vec=to_blob(vec)))
        db.commit()
        indexed = 1
    except Exception:
        db.rollback()
    return ok({
        "id": a.id,
        "indexed": indexed,
        "message": "条文已新增并已建向量索引" if indexed else "条文已新增，向量建索引失败，请执行 /agent/reindex 重建",
    })


@router.put("/articles/{article_id}")
def update_article(
    article_id: int,
    body: ArticleUpdate,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    """修改条文：同时删除其旧向量，避免使用过期语义参与检索（R-08）"""
    a = db.query(SpecArticle).filter(SpecArticle.id == article_id).first()
    if not a:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="条文不存在")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(a, k, v)
    db.query(SpecArticleVec).filter(SpecArticleVec.article_id == article_id).delete(
        synchronize_session=False
    )
    db.commit()
    db.refresh(a)
    return ok({"id": a.id, "message": "条文已更新，旧向量已失效，请执行 /agent/reindex 重建"})


@router.delete("/articles/{article_id}")
def delete_article(
    article_id: int,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    """删除条文：连同其向量一起删除（R-08）"""
    a = db.query(SpecArticle).filter(SpecArticle.id == article_id).first()
    if not a:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="条文不存在")
    db.query(SpecArticleVec).filter(SpecArticleVec.article_id == article_id).delete(
        synchronize_session=False
    )
    db.delete(a)
    db.commit()
    return ok({"message": f"已删除条文《{a.title}》及其向量"})
