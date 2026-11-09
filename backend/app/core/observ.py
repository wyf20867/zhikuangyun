"""LangSmith 运行可观察性（项目三验收项 A-07：运行可观察性 / LangSmith 10 分）

设计原则：
- 只在环境变量配置了 LANGSMITH_API_KEY（或 LANGCHAIN_API_KEY）时才真正上报；
- 未配置或 langsmith 不可用时，`observe` 退化为空装饰器，业务零侵入、不报错、不影响离线运行；
- 工具的入参脱敏以 `AgentRun.tool_trace` 的 redact_args 为准（落库与 SSE 都生效）；
  LangSmith 为可选旁路追踪，未配置密钥时不影响任何业务。

用法：在工具函数上
    @observe(name="knowledge_search", run_type="retriever", args_to_ignore=["db"])
    def _knowledge_search(db, question, top_k=3): ...
在 LangSmith 平台（LANGSMITH_PROJECT，默认「智矿云-Agent」）即可看到每次工具调用的
名称、入参、返回内容、耗时与成功/失败，满足「工具与参数记录」「结果、状态和结束原因」。
"""
import logging
import os

logger = logging.getLogger("zk.observ")

def _resolve() -> tuple[str, str]:
    """解析 LangSmith 配置：优先系统环境变量，其次 .env（经 pydantic Settings）。"""
    key = os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY") or ""
    proj = os.getenv("LANGSMITH_PROJECT") or os.getenv("LANGCHAIN_PROJECT") or ""
    if not (key and proj):
        try:
            from app.config import settings

            key = key or getattr(settings, "LANGSMITH_API_KEY", "") or ""
            proj = proj or getattr(settings, "LANGSMITH_PROJECT", "") or ""
        except Exception:  # noqa: BLE001
            pass
    return key, (proj or "智矿云-Agent")


LANGSMITH_API_KEY, LANGSMITH_PROJECT = _resolve()

# 有 Key 即启用（也兼容显式 LANGCHAIN_TRACING_V2=true/false）
_tracing = bool(LANGSMITH_API_KEY)
_real_traceable = None


def _load() -> None:
    global _real_traceable
    if not _tracing:
        logger.info("LangSmith 可观察性未启用（未设置 LANGSMITH_API_KEY）")
        return
    try:
        from langsmith import traceable as _t

        _real_traceable = _t
        # 让 langsmith SDK 读取我们约定的项目名与开关
        os.environ.setdefault("LANGCHAIN_TRACING_V2", "true")
        os.environ["LANGSMITH_PROJECT"] = LANGSMITH_PROJECT
        if LANGSMITH_API_KEY:
            os.environ["LANGSMITH_API_KEY"] = LANGSMITH_API_KEY
        logger.info("LangSmith 可观察性已启用：project=%s", LANGSMITH_PROJECT)
    except Exception as exc:  # noqa: BLE001
        _real_traceable = None
        logger.warning("LangSmith 加载失败，降级为不追踪：%s", exc)


_load()


def observe(name: str | None = None, run_type: str = "tool", **trace_kwargs):
    """装饰器工厂：启用时包裹为 LangSmith run，禁用时原样返回函数。

    工具函数上约定用 args_to_ignore 标注不可序列化的 ORM 参数，但新版
    langsmith.traceable 不识别该参数（会发出 DeprecationWarning 并忽略）。
    这里先剔除它，避免噪音；真正的入参脱敏由 AgentRun.tool_trace 的
    redact_args 在落库与 SSE 两侧统一保证。
    """
    trace_kwargs.pop("args_to_ignore", None)

    def deco(func):
        if _real_traceable is not None:
            try:
                return _real_traceable(
                    name=name or func.__name__,
                    run_type=run_type,
                    **trace_kwargs,
                )(func)
            except Exception:  # noqa: BLE001
                return func
        return func

    return deco
