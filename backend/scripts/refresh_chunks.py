"""一次性脚本：用当前分块器重新切分所有资料文档并重建向量。

背景：部分早期导入的资料用的是旧分块逻辑，片段边界与现行
`sentence-aware` 分块器不一致（如结尾落在句中）。本脚本：
  1. 从库内已存片段去重叠拼回原文；
  2. 用当前 `chunk_text` 重新切分；
  3. 删旧片段与向量，写入新片段并重建向量（同一事务，保证 R-08 同步）。
仅用于修复历史数据，正常导入流程无需使用。
"""
import sys

sys.path.insert(0, ".")

from app.database import SessionLocal
from app.models.spec_doc import SpecDocument, SpecChunk
from app.core.chunker import chunk_text
from app.core.vector_store import delete_doc_vecs, index_chunks


def reconstruct(chunks: list[str], overlap: int) -> str:
    """把分块结果去重叠拼接回原文（新片段继承上一片段末尾 overlap 字）。"""
    if not chunks:
        return ""
    recon = chunks[0]
    for c in chunks[1:]:
        ov = 0
        for k in range(min(overlap, len(recon), len(c)), 0, -1):
            if c.startswith(recon[-k:]):
                ov = k
                break
        recon += c[ov:]
    return recon


def main():
    db = SessionLocal()
    docs = db.query(SpecDocument).all()
    for doc in docs:
        old = [
            c.content
            for c in db.query(SpecChunk)
            .filter(SpecChunk.doc_id == doc.id)
            .order_by(SpecChunk.chunk_index)
            .all()
        ]
        if not old:
            continue
        overlap = doc.chunk_overlap or 60
        recon = reconstruct(old, overlap)
        new = chunk_text(recon, chunk_size=doc.chunk_size, overlap=doc.chunk_overlap)

        # 同一事务：删旧向量 + 删旧片段 + 写新片段
        delete_doc_vecs(db, doc.id, commit=False)
        db.query(SpecChunk).filter(SpecChunk.doc_id == doc.id).delete(
            synchronize_session=False
        )
        for idx, content in enumerate(new):
            db.add(SpecChunk(doc_id=doc.id, chunk_index=idx, content=content))
        db.commit()

        # 重建向量
        chunks_objs = (
            db.query(SpecChunk)
            .filter(SpecChunk.doc_id == doc.id)
            .order_by(SpecChunk.chunk_index)
            .all()
        )
        n_vec = index_chunks(db, chunks_objs)
        print(
            f"[{doc.name}] 片段 {len(old)} -> {len(new)} | 向量 {n_vec} | "
            f"结尾: {[c[-1] for c in new]}"
        )
    db.close()


if __name__ == "__main__":
    main()
