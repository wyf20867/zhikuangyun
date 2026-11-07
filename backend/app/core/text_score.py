"""中文词元切分与关键词打分（检索内核的公共纯函数，无 IO、无依赖）

原先这些函数放在 routers/agent.py，语料快照（core/search_cache）需要预分词时
就要 core → routers 反向引用，因此抽到 core 层；routers/agent.py 仍原样导出这些名字，
已有的 `from app.routers.agent import _tokens, _score` 不受影响。
"""
import re
from typing import Protocol

# 通用词不参与打分，避免"必须""应当"等高频词干扰
STOP_TOKENS = {
    "必须", "应当", "严禁", "不得", "可以", "以及", "或者", "进行", "规定",
    "要求", "哪些", "什么", "怎么", "如何", "多少", "是否", "需要", "作业",
}
STOP_CHARS = set("的了在是和与及或等什么怎么哪些是否多少我你他它这那")


class ArticleLike(Protocol):
    """打分只需要这几项属性，条文与片段都能满足"""

    title: str
    content: str
    keywords: str | None


def tokens(text: str) -> set[str]:
    """中文按二字切分 + 英文/数字/百分号整体提取，生成检索词元"""
    text = (text or "").lower()
    result: set[str] = set()
    for w in re.findall(r"[a-z0-9]+%?", text):
        if len(w) >= 2:
            result.add(w)
    cjk = re.findall(r"[\u4e00-\u9fff]", text)
    for i in range(len(cjk) - 1):
        bg = cjk[i] + cjk[i + 1]
        if bg not in STOP_TOKENS:
            result.add(bg)
    return result


def kw_list(keywords: str | None) -> list[str]:
    return [k.strip().lower() for k in (keywords or "").split(",") if k.strip()]


def score_tokens(
    q_lower: str,
    q_tokens: set[str],
    kws: list[str],
    title_tokens: set[str],
    content_tokens: set[str],
) -> tuple[float, float, list[str]]:
    """打分内核：返回 (得分, 覆盖率, 命中关键词)

    入参全部是预先算好的集合，避免逐条重复分词（语料上千块时这是最大开销）。
    评分口径与历史版本逐项一致，不得随意调整，否则会影响评估基线。
    """
    score = 0.0
    hit_keywords: list[str] = []

    # 1) 命中人工关键词：权重最高，关键词越长越具体
    for kw in kws:
        if kw and kw in q_lower:
            score += 6 + len(kw)
            hit_keywords.append(kw)

    # 2) 标题词元重合
    matched_title = q_tokens & title_tokens
    score += len(matched_title) * 4

    # 3) 正文词元重合
    matched_content = q_tokens & content_tokens
    score += len(matched_content) * 1.5

    matched = matched_title | matched_content
    coverage = len(matched) / max(len(q_tokens), 1) if q_tokens else 0.0
    return score, coverage, hit_keywords


def score(question: str, q_tokens: set[str], article: ArticleLike) -> tuple[float, float, list[str]]:
    """兼容入口：现场分词后打分（未走语料快照的调用方使用）"""
    return score_tokens(
        (question or "").lower(),
        q_tokens,
        kw_list(getattr(article, "keywords", "")),
        tokens(getattr(article, "title", "")),
        tokens(article.content),
    )
