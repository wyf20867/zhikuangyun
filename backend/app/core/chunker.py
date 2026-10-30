"""文本分块（RAG R-02）：先按句切分，再按长度贪心合并，相邻片段保留重叠

切分策略说明（可在答辩时解释）：
- 先按中文句末标点（。！？；）与换行切成句子，避免把一句话切断；
- 再把句子贪心合并到不超过 chunk_size，保证片段语义完整；
- 每个新片段开头带上一段来自上一片段末尾的 overlap 个字符，
  使跨片段边界的内容（如"浓度达到 1.5% 时必须撤人"被切断）仍能被召回；
- 单句超过 chunk_size 时强制按长度切分，防止超长片段稀释向量语义。
"""
import re

DEFAULT_CHUNK_SIZE = 300
DEFAULT_OVERLAP = 60
MIN_CHUNK_SIZE = 80
MAX_CHUNK_SIZE = 1200
MAX_OVERLAP = 200

# 句末标点与换行作为切分点，保留标点本身
_SENT_SPLIT = re.compile(r"(?<=[。！？；!?;\n])")


def normalize_text(text: str) -> str:
    """统一换行、压缩多余空白"""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def split_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in _SENT_SPLIT.split(text)]
    return [p for p in parts if p]


def validate_params(chunk_size: int, overlap: int) -> None:
    if not MIN_CHUNK_SIZE <= chunk_size <= MAX_CHUNK_SIZE:
        raise ValueError(f"分块长度需在 {MIN_CHUNK_SIZE}~{MAX_CHUNK_SIZE} 之间，当前 {chunk_size}")
    if overlap < 0 or overlap > MAX_OVERLAP:
        raise ValueError(f"重叠长度需在 0~{MAX_OVERLAP} 之间，当前 {overlap}")
    if overlap >= chunk_size:
        raise ValueError(f"重叠长度({overlap})必须小于分块长度({chunk_size})")


def chunk_text(
    text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP,
) -> list[str]:
    """把文本切成片段列表；返回非空片段（已去除纯空白）"""
    validate_params(chunk_size, overlap)
    text = normalize_text(text)
    if not text:
        return []

    sentences = split_sentences(text) or [text]
    chunks: list[str] = []
    cur = ""

    for s in sentences:
        # 单句超长：强制按长度切，避免超限片段
        while len(s) > chunk_size:
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(s[:chunk_size])
            s = s[chunk_size:]
        if not s:
            continue

        if len(cur) + len(s) <= chunk_size:
            cur += s
        else:
            if cur:
                chunks.append(cur)
                # 新片段继承上一片段末尾 overlap 个字符，保持上下文连续
                cur = (cur[-overlap:] if overlap else "") + s
                if len(cur) > chunk_size:
                    cur = cur[-chunk_size:]
            else:
                cur = s

    if cur:
        chunks.append(cur)

    return [c for c in chunks if c.strip()]
