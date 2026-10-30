"""命令行重建语义向量索引：python build_vector_index.py

首次运行会下载 bge-small-zh-v1.5（约 90 MB）到 ~/.cache/fastembed。
"""
import sys
import time

from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.vector_store import reindex, status
from app.database import Base, SessionLocal, engine

Base.metadata.create_all(bind=engine)


def main():
    db = SessionLocal()
    try:
        print("当前索引状态：", status(db))
        started = time.perf_counter()
        result = reindex(db)
        print("重建完成：", result, f"耗时 {time.perf_counter() - started:.1f}s")
        print("最新索引状态：", status(db))
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
