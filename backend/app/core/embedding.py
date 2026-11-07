"""本地向量化：bge-small-zh-v1.5（ONNX 推理，无需 PyTorch）

- 模型：BAAI/bge-small-zh-v1.5，512 维，约 90 MB，由 fastembed 从 Qdrant 镜像下载
- 缓存目录：默认 D:\\zhikuangyun\\.model_cache\\fastembed（避免占用系统盘），
  可用环境变量 EMBED_CACHE_DIR 覆盖；D 盘不存在时回落到 ~/.cache/fastembed
- 完全离线推理，不调用任何外部接口
"""
import os
import threading
from functools import lru_cache
from pathlib import Path

import numpy as np

EMBED_MODEL_NAME = "BAAI/bge-small-zh-v1.5"
EMBED_DIM = 512

# 默认放 D 盘项目同级缓存目录，不占用 C 盘
D_DRIVE_CACHE = Path("D:/zhikuangyun/.model_cache/fastembed")
FALLBACK_CACHE = Path.home() / ".cache" / "fastembed"


def _default_cache_dir() -> str:
    drive = D_DRIVE_CACHE.drive + os.sep  # 形如 "D:\\"
    return str(D_DRIVE_CACHE) if os.path.exists(drive) else str(FALLBACK_CACHE)


DEFAULT_CACHE_DIR = _default_cache_dir()

_lock = threading.Lock()
_model = None


def cache_dir() -> str:
    return os.getenv("EMBED_CACHE_DIR", "").strip() or DEFAULT_CACHE_DIR


def get_model():
    """懒加载并复用单例模型（首次加载约 1~3 秒）"""
    global _model
    if _model is None:
        with _lock:
            if _model is None:
                from fastembed import TextEmbedding

                _model = TextEmbedding(model_name=EMBED_MODEL_NAME, cache_dir=cache_dir())
    return _model


def embed_texts(texts: list[str]) -> np.ndarray:
    """把文本列表转为 L2 归一化后的向量矩阵 (n, 512)"""
    if not texts:
        return np.zeros((0, EMBED_DIM), dtype=np.float32)
    vecs = np.array(list(get_model().embed(list(texts))), dtype=np.float32)
    # bge 系列检索需用余弦相似度，这里直接归一化，后续点积即余弦
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return vecs / norms


def embed_one(text: str) -> np.ndarray:
    return embed_texts([text])[0]


# bge 系列检索：查询需加指令前缀，与 fastembed 的 search_query 行为一致，否则与无前缀的
# 文档向量不在同一分布，语义召回率会明显下降。文档侧（建索引）不加此前缀。
_BGE_QUERY_PREFIX = "为这个句子生成表示以用于检索相关段落："


def embed_query(text: str) -> np.ndarray:
    """查询向量：bge 检索加查询前缀，避免与文档向量错位导致召回下降

    同一句话在一次评估里会连问 4 遍（三种模式 + 混合问答），这里做进程内缓存，
    重复问题直接复用向量；返回的数组设为只读，防止调用方意外改动缓存内容。
    """
    return _embed_query_cached(text or "")


@lru_cache(maxsize=512)
def _embed_query_cached(text: str) -> np.ndarray:
    vec = embed_texts([_BGE_QUERY_PREFIX + text])[0]
    vec.flags.writeable = False
    return vec


def cosine_matrix(query_vec: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    """查询向量与向量矩阵逐行求余弦（两者均已归一化，点积即余弦）"""
    if matrix.size == 0:
        return np.zeros((0,), dtype=np.float32)
    return matrix @ query_vec
