"""施工规范问答助手：本地规范知识库检索（离线可用，不调用外部大模型）"""
import re
import time

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc, func

from app.database import get_db
from app.core.deps import get_current_user
from app.models.spec import SpecArticle, QaLog
from app.schemas.agent import AgentAskRequest
from app.schemas.common import ok, fail

router = APIRouter(prefix="/agent", tags=["施工规范问答助手"])

# 通用词不参与打分，避免"必须""应当"等高频词干扰
STOP_TOKENS = {
    "必须", "应当", "严禁", "不得", "可以", "以及", "或者", "进行", "规定",
    "要求", "哪些", "什么", "怎么", "如何", "多少", "是否", "需要", "作业",
}
STOP_CHARS = set("的了在是和与及或等什么怎么哪些是否多少我你他它这那")


def _tokens(text: str) -> set[str]:
    """中文按二字切分 + 英文/数字/百分号整体提取，生成检索词元"""
    text = (text or "").lower()
    tokens: set[str] = set()
    for w in re.findall(r"[a-z0-9]+%?", text):
        if len(w) >= 2:
            tokens.add(w)
    cjk = re.findall(r"[\u4e00-\u9fff]", text)
    for i in range(len(cjk) - 1):
        bg = cjk[i] + cjk[i + 1]
        if bg not in STOP_TOKENS:
            tokens.add(bg)
    return tokens


def _kw_list(keywords: str | None) -> list[str]:
    return [k.strip().lower() for k in (keywords or "").split(",") if k.strip()]


def _score(question: str, q_tokens: set[str], article: SpecArticle) -> tuple[float, float, list[str]]:
    """返回 (得分, 覆盖率, 命中关键词)"""
    q_lower = question.lower()
    score = 0.0
    hit_keywords: list[str] = []

    # 1) 命中人工关键词：权重最高，关键词越长越具体
    for kw in _kw_list(article.keywords):
        if kw and kw in q_lower:
            score += 6 + len(kw)
            hit_keywords.append(kw)

    # 2) 标题词元重合
    title_tokens = _tokens(article.title)
    matched_title = q_tokens & title_tokens
    score += len(matched_title) * 4

    # 3) 正文词元重合
    content_tokens = _tokens(article.content)
    matched_content = q_tokens & content_tokens
    score += len(matched_content) * 1.5

    matched = matched_title | matched_content
    coverage = len(matched) / max(len(q_tokens), 1) if q_tokens else 0.0
    return score, coverage, hit_keywords


def _build_answer(scored: list) -> tuple[str, str]:
    """根据命中结果组织回答文本与置信度"""
    if not scored:
        return (
            "抱歉，规范知识库中未检索到与您问题相关的条文。\n"
            "建议换一种说法（例如直接说“瓦斯超限”“爆破警戒距离”），或点击右侧常用问题试试。",
            "low",
        )
    top = scored[0]
    article: SpecArticle = top[2]
    score, coverage = top[0], top[1]

    answer = f"根据{article.spec_name}{article.article_no}《{article.title}》：\n{article.content}"

    if len(scored) > 1:
        others = "、".join(
            f"{s[2].spec_name}{s[2].article_no}《{s[2].title}》" for s in scored[1:3]
        )
        answer += f"\n\n另可参考：{others}。"

    if score >= 10 or coverage >= 0.5:
        confidence = "high"
    elif score >= 5:
        confidence = "medium"
    else:
        # 语义向量命中但关键词分低（如纯同义改写题）：仍给出真实依据，置信度给 medium；
        # 真正的「资料不足」只在 scored 为空时由上方分支说明（R-07），避免把有效语义命中误判为无依据
        confidence = "medium"
    return answer, confidence


@router.post("/ask")
def ask(
    body: AgentAskRequest,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    """规范条文问答：本地检索知识库（混合检索：语义+关键词，覆盖上传资料），返回答案与引用来源

    检索内核与「检索测试」「RAG 评估」完全共用 run_search，保证三种入口的召回一致（R-04/R-07）。
    """
    started = time.perf_counter()
    question = body.question.strip()

    # 延迟导入，避免与 agent_doc 形成循环引用；run_search 在向量索引不可用时自动回落关键词
    from app.routers.agent_doc import run_search
    try:
        ret = run_search(
            db, question,
            top_k=body.top_k,
            mode="hybrid",
            source="all",
            w_vec=0.55, w_kw=0.45, vec_floor=0.30,
        )
        cands = ret.get("candidates") or []
    except Exception:
        cands = []

    if not cands:
        answer = (
            "抱歉，规范知识库中未检索到与您问题相关的条文或资料。\n"
            "建议换一种说法（例如直接说“瓦斯超限”“爆破警戒距离”），或点击右侧常用问题试试。"
        )
        confidence = "low"
        citations = []
    else:
        parts = []
        for c in cands[:3]:
            loc = f"《{c['spec']}》{c['article_no']}"
            parts.append(f"{loc}：\n{c['content']}")
        answer = "根据检索到的规范条文与资料：\n\n" + "\n\n".join(parts)
        if len(cands) > 3:
            answer += "\n\n另可参考其余召回条目。"
        top_score = cands[0].get("score") or 0.0
        confidence = "high" if top_score >= 0.3 else "medium"
        # 直接复用检索候选作为引用（含条号、原文、分数、来源类型），与「检索测试」同源
        citations = cands

    log = QaLog(user_id=user.id, question=question[:500], answer=answer, matched=len(cands), source="offline")
    db.add(log)
    db.commit()

    return ok({
        "question": question,
        "answer": answer,
        "confidence": confidence,
        "citations": citations,
        "elapsed_ms": int((time.perf_counter() - started) * 1000),
    })


@router.get("/hot-questions")
def hot_questions(_=Depends(get_current_user)):
    """常用问题快捷标签"""
    from app.data.spec_seed import HOT_QUESTIONS
    return ok({"list": HOT_QUESTIONS})


@router.get("/categories")
def categories(
    db: Session = Depends(get_db),
    _=Depends(get_current_user),
):
    """知识库分类统计"""
    rows = (
        db.query(SpecArticle.category, func.count(SpecArticle.id))
        .group_by(SpecArticle.category)
        .all()
    )
    total = db.query(SpecArticle).count()
    return ok({
        "total": total,
        "list": [{"category": c or "其他", "count": n} for c, n in rows],
    })


@router.get("/history")
def history(
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    """当前用户最近问答记录"""
    rows = (
        db.query(QaLog)
        .filter(QaLog.user_id == user.id)
        .order_by(desc(QaLog.created_at))
        .limit(limit)
        .all()
    )
    items = [
        {
            "id": r.id,
            "question": r.question,
            "answer": r.answer,
            "matched": r.matched,
            "source": r.source or "offline",
            "created_at": r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else None,
        }
        for r in rows
    ]
    return ok({"list": items})


@router.delete("/history/{log_id}")
def delete_history(log_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    """删除当前用户的一条问答记录（只能删自己的）"""
    row = db.query(QaLog).filter(QaLog.id == log_id, QaLog.user_id == user.id).first()
    if not row:
        return fail("记录不存在", 404)
    db.delete(row)
    db.commit()
    return ok({"id": log_id})
