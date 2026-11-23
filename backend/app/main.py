"""智矿云后端入口（Agent 工具层 v2：personnel 按矿山隔离）"""
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import Base, engine
import app.models  # noqa: F401 —— 确保所有 ORM 表（含刷新日志表）在 create_all 前注册
from app.routers import auth, safety, personnel, operations, production, devices, dashboard, system, agent
from app.routers import agent_online, agent_vector, agent_doc, agent_eval, agent_agent, model_service, logs
from app.routers import agent_multi, agent_session, agent_flow
from app.routers import mcp
from app.core.audit import AuditLogMiddleware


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

    # 兼容旧库：t_spec_document 可能缺少 content_hash 列（用于导入查重）
    try:
        from sqlalchemy import inspect, text

        inspector = inspect(engine)
        cols = [c["name"] for c in inspector.get_columns("t_spec_document")]
        if "content_hash" not in cols:
            with engine.begin() as conn:
                conn.execute(
                    text("ALTER TABLE t_spec_document ADD COLUMN content_hash VARCHAR(64)")
                )
    except Exception:  # noqa: BLE001
        pass

    # 兼容旧库：t_agent_flow 原为单例，新增 is_active 列以支持多方案切换
    try:
        from sqlalchemy import inspect, text

        inspector = inspect(engine)
        cols = [c["name"] for c in inspector.get_columns("t_agent_flow")]
        if "is_active" not in cols:
            with engine.begin() as conn:
                conn.execute(
                    text("ALTER TABLE t_agent_flow ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT 0")
                )
                conn.execute(
                    text("UPDATE t_agent_flow SET is_active=1 WHERE id=(SELECT MIN(id) FROM t_agent_flow)")
                )
    except Exception:  # noqa: BLE001
        pass

    # 兼容旧库：t_agent_run 补齐执行状态与终止原因（A-07 / C-05）
    try:
        from sqlalchemy import inspect, text

        cols = {c["name"] for c in inspect(engine).get_columns("t_agent_run")}
        patches = {
            "status": "ALTER TABLE t_agent_run ADD COLUMN status VARCHAR(16) NOT NULL DEFAULT 'success'",
            "termination_reason": "ALTER TABLE t_agent_run ADD COLUMN termination_reason VARCHAR(32)",
            "tool_calls": "ALTER TABLE t_agent_run ADD COLUMN tool_calls INTEGER NOT NULL DEFAULT 0",
            "error_message": "ALTER TABLE t_agent_run ADD COLUMN error_message TEXT",
        }
        with engine.begin() as conn:
            for col, sql in patches.items():
                if col not in cols:
                    conn.execute(text(sql))
    except Exception:  # noqa: BLE001
        pass

    # 兼容旧库：t_safety_metric 可能缺少 source 列（区分人工录入 / 每日自动刷新）
    try:
        from sqlalchemy import inspect, text

        cols = {c["name"] for c in inspect(engine).get_columns("t_safety_metric")}
        if "source" not in cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE t_safety_metric ADD COLUMN source VARCHAR(16) "
                    "NOT NULL DEFAULT 'manual'"
                ))
    except Exception:  # noqa: BLE001
        pass

    # 安全监测每日自动刷新：启动先按上限清理一次历史数据，再拉起后台调度线程。
    # 首次启动 / 服务停机跨过刷新点时，按配置补跑当天批次（幂等，不会重复生成）。
    try:
        from app.services import safety_refresh

        safety_refresh.start_scheduler()
    except Exception:  # noqa: BLE001
        pass

    # 预热检索语料快照：把条文/分块的文本、分词与向量矩阵提前装进内存，
    # 避免服务启动后第一次检索要等 100ms 以上的构建；失败不影响启动。
    try:
        from app.core import search_cache
        from app.database import SessionLocal

        _db = SessionLocal()
        try:
            search_cache.get(_db)
        finally:
            _db.close()
    except Exception:  # noqa: BLE001
        pass

    # 后台加载 embedding 模型（首次约 1~3 秒）：不阻塞启动，
    # 但用户第一次提问就不用再等这一下。
    try:
        import threading

        from app.core.embedding import get_model

        threading.Thread(target=get_model, name="embed-warmup", daemon=True).start()
    except Exception:  # noqa: BLE001
        pass
    yield
    # 关闭后台刷新线程（uvicorn 退出 / TestClient 结束时）
    try:
        from app.services import safety_refresh

        safety_refresh.stop_scheduler()
    except Exception:  # noqa: BLE001
        pass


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

# 自动操作日志：统一拦截写操作，记录「谁在什么时候干了什么事」
# 后添加的中间件位于外层，OPTIONS 预检与 GET 由 _should_log 直接放行
app.add_middleware(AuditLogMiddleware)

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
app.include_router(agent_multi.router, prefix=API_PREFIX)
app.include_router(agent_session.router, prefix=API_PREFIX)
app.include_router(agent_flow.router, prefix=API_PREFIX)
app.include_router(model_service.router, prefix=API_PREFIX)
app.include_router(logs.router, prefix=API_PREFIX)
app.include_router(mcp.router, prefix=API_PREFIX)


@app.get("/", tags=["默认"])
def root():
    return {"code": 0, "message": "ok", "data": {"name": "智矿云 API", "docs": "/docs"}}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host=settings.APP_HOST, port=settings.APP_PORT, reload=True)
