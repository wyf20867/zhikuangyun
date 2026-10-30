"""数据库连接与会话管理"""
from sqlalchemy import create_engine, BigInteger, Integer
from sqlalchemy.orm import sessionmaker, declarative_base

from app.config import settings

# SQLite 需要额外的连接参数以支持外键
connect_args = {"check_same_thread": False} if settings.DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    connect_args=connect_args,
    echo=False,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# SQLite 不支持 BigInteger 自增，使用 with_variant 兼容 MySQL/SQLite
BigIntPK = BigInteger().with_variant(Integer, "sqlite")


def get_db():
    """FastAPI 依赖：获取数据库会话"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
