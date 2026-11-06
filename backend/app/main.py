"""智矿云后端入口（Agent 工具层 v2：personnel 按矿山隔离）"""
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import Base, engine
from app.routers import auth, safety, personnel, operations, production, devices, dashboard, system, agent
from app.routers import agent_online, agent_vector, agent_doc, agent_eval, agent_agent, model_service


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动时自动建表（开发环境）
    Base.metadata.create_all(bind=engine)
    # 评估用例首次播种：把 JSON 固定问题集写入数据库（仅表为空时，之后以数据库为准）
    try:
        from app.database import SessionLocal
        from app.routers.agent_eval import _ensure_seeded

        _db = SessionLocal()
        try:
            _ensure_seeded(_db)
        finally:
            _db.close()
    except Exception:  # noqa: BLE001
        pass

    # 兼容旧库：t_qa_log 可能缺少 source 列（用于区分在线/离线问答历史）
    try:
        from sqlalchemy import inspect, text

        inspector = inspect(engine)
        cols = [c["name"] for c in inspector.get_columns("t_qa_log")]
        if "source" not in cols:
            with engine.begin() as conn:
                conn.execute(
                    text('ALTER TABLE t_qa_log ADD COLUMN source VARCHAR(20) NOT NULL DEFAULT "offline"')
                )
    except Exception:  # noqa: BLE001
        pass
    yield


app = FastAPI(
    title="智矿云 · 智慧矿山安全生产与无人化运营平台",
    description="后端 API 服务：FastAPI + SQLAlchemy + MySQL",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 路由注册（统一前缀 /api/v1）
API_PREFIX = "/api/v1"
app.include_router(auth.router, prefix=API_PREFIX)
app.include_router(safety.router, prefix=API_PREFIX)
app.include_router(personnel.router, prefix=API_PREFIX)
app.include_router(operations.router, prefix=API_PREFIX)
app.include_router(production.router, prefix=API_PREFIX)
app.include_router(devices.router, prefix=API_PREFIX)
app.include_router(dashboard.router, prefix=API_PREFIX)
app.include_router(system.router, prefix=API_PREFIX)
app.include_router(agent.router, prefix=API_PREFIX)
app.include_router(agent_online.router, prefix=API_PREFIX)
app.include_router(agent_vector.router, prefix=API_PREFIX)
app.include_router(agent_doc.router, prefix=API_PREFIX)
app.include_router(agent_eval.router, prefix=API_PREFIX)
app.include_router(agent_agent.router, prefix=API_PREFIX)
app.include_router(model_service.router, prefix=API_PREFIX)


@app.get("/", tags=["默认"])
def root():
    return {"code": 0, "message": "ok", "data": {"name": "智矿云 API", "docs": "/docs"}}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host=settings.APP_HOST, port=settings.APP_PORT, reload=True)
