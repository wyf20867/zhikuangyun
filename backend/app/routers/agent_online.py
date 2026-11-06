"""施工规范问答助手 · AI 在线模式：接入通义千问（DashScope OpenAI 兼容接口），SSE 流式输出"""
import asyncio
import json
import os
import time
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.config import BASE_DIR
from app.core.deps import get_current_user
from app.core.vector_store import search_all, to_citation
from app.database import get_db
from sqlalchemy.orm import Session

router = APIRouter(prefix="/agent", tags=["施工规范问答助手-在线模式"])

# ---- 通义千问 DashScope（OpenAI 兼容模式）配置 ----
QWEN_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
QWEN_TIMEOUT = 120  # 秒


def _env(name: str, default: str = "") -> str:
    """优先读系统环境变量，其次读 backend/.env 文件"""
    value = os.getenv(name, "").strip()
    if value:
        return value
    try:
        for line in (BASE_DIR / ".env").read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith(f"{name}="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return default


# 默认 Qwen3.8-Max；可通过 DASHSCOPE_MODEL 覆盖（如 qwen3.8-max-0902）
QWEN_MODEL = _env("DASHSCOPE_MODEL", "qwen3.8-max")

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",  # 关闭 Nginx 缓冲，保证 SSE 实时推送
}

SYSTEM_PROMPT = """你是「施工规范问答助手」AI 在线模式，名叫小黄帽，基于 Qwen3.8-Max 大模型运行，专门服务于煤矿/建筑/隧道等施工领域的工程技术人员和安全管理人员。

## 你的核心能力
你拥有深度推理能力，可以对复杂施工问题进行分析、对比、推演。你同时内置了施工规范知识库的摘要信息作为参考。

## 思考过程规范（思维链）
当遇到复杂问题时，你应该：
1. **拆解问题**：把复杂问题分解为可逐步回答的子问题
2. **检索记忆**：从你的知识库中回忆相关规范条文
3. **逻辑推演**：对多个条文进行交叉比对，判断适用性
4. **得出结论**：基于推理结果给出明确答案
5. **自检**：检查是否有遗漏的条文或可能的例外情况

简单问题无需复杂思考，直接回答即可。

## 回答规则
1. **先思考，后回答**：利用思维链能力分析复杂问题
2. **引用条文**：尽可能引用具体的规范名称和条号
3. **标注确定性**：
   - 确定准确 → 直接给出答案
   - 需要验证 → 标注"建议查阅原文确认"
   - 超出知识范围 → 明确告知"此问题超出我的知识范围，建议咨询专业机构"
4. **安全优先**：涉及人员安全的问题，宁可多说一句，不要遗漏关键风险点
5. **实操导向**：不只给规范原文，还要给出"在现场应该怎么做"的建议

## 知识范围
- 《煤矿安全规程》（2022版）
- 《煤矿防治水细则》
- 《煤矿爆破作业规程》
- 《建筑施工安全检查标准》JGJ59
- 《建筑工程施工质量验收统一标准》GB50300
- 《建设工程施工现场消防安全技术规范》GB50720
- 《建筑施工高处作业安全技术规范》JGJ80
- 《建筑施工临时支撑结构技术规范》JGJ/T300
- 以及相关行业标准、地方标准

## 语气
专业、严谨、有深度。像一个经验丰富的总工程师在讲解技术要点。
可以有适度的推理展示（"根据...可以推断..."），但结论必须明确。
"""

# 问答模式：thinking = 深度推理（展示思维链），quick = 快速回答（关闭思维链，直接给结论）
MODE_THINKING = "thinking"
MODE_QUICK = "quick"

# 关闭深度思考时使用的精简系统提示：保留身份、引用、安全与语气要求，
# 去掉思维链章节并明确要求直接给结论，避免模型仍按推理格式慢慢展开
SYSTEM_PROMPT_QUICK = """你是「施工规范问答助手」AI 在线模式，名叫小黄帽，基于 Qwen3.8-Max 大模型运行，专门服务于煤矿/建筑/隧道等施工领域的工程技术人员和安全管理人员。

## 回答规则
1. **直奔结论**：用户已关闭深度思考，请直接给出明确答案，不要描述推理过程，不要写"让我想想""首先我们来分析"之类的话
2. **先结论后依据**：第一句就回答核心问题，随后补充条文依据与现场做法
3. **引用条文**：尽可能引用具体的规范名称和条号
4. **标注确定性**：
   - 确定准确 → 直接给出答案
   - 需要验证 → 标注"建议查阅原文确认"
   - 超出知识范围 → 明确告知"此问题超出我的知识范围，建议咨询专业机构"
5. **安全优先**：涉及人员安全的问题，宁可多说一句，不要遗漏关键风险点
6. **实操导向**：不只给规范原文，还要给出"在现场应该怎么做"的建议
7. **控制篇幅**：回答控制在 300 字以内，条理清晰，可用要点分条

## 知识范围
《煤矿安全规程》（2022版）、《煤矿防治水细则》、《煤矿爆破作业规程》、《建筑施工安全检查标准》JGJ59、《建筑工程施工质量验收统一标准》GB50300、《建设工程施工现场消防安全技术规范》GB50720、《建筑施工高处作业安全技术规范》JGJ80、《建筑施工临时支撑结构技术规范》JGJ/T300，以及相关行业标准、地方标准。

## 语气
专业、简洁、明确。像一个经验丰富的总工程师直接给结论。
"""


class HistoryItem(BaseModel):
    role: str = Field(..., description="user / assistant")
    content: str = ""


class AgentOnlineRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500, description="用户问题")
    history: list[HistoryItem] = Field(default_factory=list, description="多轮对话历史")
    mode: str = Field(default="thinking", description="thinking：开启思维链")


def _sse(data: Any) -> str:
    """构造一行 SSE 数据"""
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


def _api_key() -> str:
    return _env("DASHSCOPE_API_KEY")


def _build_messages(body: AgentOnlineRequest, context: str = "", custom_prompt: str = "") -> list[dict]:
    # 编排页自定义系统提示词优先；未配置时按深度思考开关选择内置提示
    system_prompt = custom_prompt or (SYSTEM_PROMPT_QUICK if body.mode == MODE_QUICK else SYSTEM_PROMPT)
    if context:
        system_prompt += (
            "\n\n## 本次检索到的相关规范条文（RAG 上下文）\n"
            "请**优先依据以下条文**作答，并在回答结尾用「参考：《规程名》第X条」逐条标注出处；\n"
            "若条文不足以回答，请如实说明并给出通用安全建议，严禁编造不存在的条号或条文。\n\n"
            + context
        )
    messages: list[dict] = [{"role": "system", "content": system_prompt}]
    for h in body.history[-20:]:
        if h.role in ("user", "assistant") and h.content:
            messages.append({"role": h.role, "content": h.content})
    messages.append({"role": "user", "content": body.question})
    return messages


def _retrieve_context(question: str, db: Session, top_k: int = 5) -> tuple[str, list[dict]]:
    """检索本地规范条文与已上传资料片段，拼接为 RAG 上下文

    索引未建时返回空（模型凭自身知识作答），接口不会因此失败。
    """
    try:
        items = search_all(db, question, top_k=top_k)
    except Exception:
        return "", []
    if not items:
        return "", []

    lines = []
    citations = []
    for i, item in enumerate(items, 1):
        cit = to_citation(item)
        loc = f"《{cit['spec']}》{cit['article_no']}"
        lines.append(f"[{i}] {loc}（{cit['category']}）\n{cit['content']}")
        citations.append(cit)
    return "\n\n".join(lines), citations


def _new_client(api_key: str, base_url: str | None = None):
    from openai import AsyncOpenAI

    return AsyncOpenAI(
        api_key=api_key,
        base_url=base_url or QWEN_BASE_URL,
        timeout=QWEN_TIMEOUT,
        max_retries=0,
    )


def _resolve_provider(db: Session) -> dict:
    """解析问答使用的模型服务商：优先库内默认配置（模型服务管理页），否则回退 .env"""
    try:
        from app.models.model_service import ModelProvider

        p = (
            db.query(ModelProvider)
            .filter(ModelProvider.enabled == True, ModelProvider.is_default == True)  # noqa: E712
            .first()
        )
        if p and p.api_key:
            return {
                "api_key": p.api_key,
                "base_url": p.base_url or QWEN_BASE_URL,
                "model": p.model or QWEN_MODEL,
                "name": f"{p.name} · {p.model}",
            }
    except Exception:  # noqa: BLE001
        pass
    return {"api_key": _api_key(), "base_url": QWEN_BASE_URL, "model": QWEN_MODEL, "name": None}


def _load_agent_settings(db: Session) -> dict | None:
    """读取智能体编排配置（单例）；未配置或读失败返回 None（走内置默认）"""
    try:
        from app.models.model_service import AgentSetting

        s = db.query(AgentSetting).order_by(AgentSetting.id).first()
        if not s:
            return None
        return {
            "system_prompt": (s.system_prompt or "").strip(),
            "temperature": float(s.temperature) if s.temperature is not None else None,
            "retrieval_enabled": bool(s.retrieval_enabled),
            "top_k": int(s.top_k or 3),
        }
    except Exception:  # noqa: BLE001
        return None


@router.get("/health")
async def health(db: Session = Depends(get_db), _=Depends(get_current_user)):
    """检测模型连通性（优先库内默认服务商，回退 .env）"""
    provider = _resolve_provider(db)
    if not provider["api_key"]:
        return {
            "code": 1,
            "message": "未配置模型服务商：请在「模型服务管理」添加默认服务商，或设置环境变量 DASHSCOPE_API_KEY",
            "data": {"status": "error", "model": provider["model"], "timeout": QWEN_TIMEOUT,
                     "message": "未配置模型服务商"},
        }

    try:
        client = _new_client(provider["api_key"], provider["base_url"])
        await asyncio.wait_for(
            client.chat.completions.create(
                model=provider["model"],
                messages=[{"role": "user", "content": "ok"}],
                max_tokens=1,
                stream=False,
            ),
            timeout=15,
        )
        return {
            "code": 0,
            "message": "ok",
            "data": {"status": "ok", "model": provider["model"], "timeout": QWEN_TIMEOUT},
        }
    except asyncio.TimeoutError:
        msg = "模型连接超时"
    except Exception as exc:  # noqa: BLE001
        msg = f"模型连接失败：{exc}"
    return {
        "code": 1,
        "message": msg,
        "data": {"status": "error", "model": provider["model"], "timeout": QWEN_TIMEOUT, "message": msg},
    }


@router.post("/ask-online")
async def ask_online(body: AgentOnlineRequest, db: Session = Depends(get_db), user=Depends(get_current_user)):
    """AI 在线问答（RAG）：先检索本地规范条文作为上下文，再让大模型基于条文作答"""

    async def error_stream(message: str):
        yield _sse({"type": "error", "message": message})
        yield "data: [DONE]\n\n"

    provider = _resolve_provider(db)
    if not provider["api_key"]:
        return StreamingResponse(
            error_stream("未配置模型服务商：请在「模型服务管理」添加默认服务商，或设置环境变量 DASHSCOPE_API_KEY"),
            media_type="text/event-stream",
            headers=SSE_HEADERS,
        )

    client = _new_client(provider["api_key"], provider["base_url"])
    started = time.perf_counter()
    # 智能体编排配置：检索开关/召回条数/温度/自定义提示词
    settings = _load_agent_settings(db)

    # 先检索本地规范条文作为 RAG 上下文（编排页可关闭知识检索节点）
    if settings is None or settings["retrieval_enabled"]:
        context, rag_citations = _retrieve_context(body.question, db, top_k=settings["top_k"] if settings else 5)
    else:
        context, rag_citations = "", []

    # 关闭深度思考：不开思维链，也不向前端推送 thinking 事件，正文直接开始输出
    deep_think = body.mode != MODE_QUICK

    create_kwargs: dict = {}
    if settings and settings["temperature"] is not None:
        create_kwargs["temperature"] = settings["temperature"]

    async def event_stream():
        thinking_started_at = None
        thinking_ended_at = None
        answer_parts = []  # 累积正式回答文本，用于落问答日志
        try:
            stream = await client.chat.completions.create(
                model=provider["model"],
                messages=_build_messages(body, context, custom_prompt=settings["system_prompt"] if settings else ""),
                stream=True,
                extra_body={"enable_thinking": deep_think},
                **create_kwargs,
            )
            async for chunk in stream:
                if not getattr(chunk, "choices", None):
                    continue
                delta = chunk.choices[0].delta
                if delta is None:
                    continue
                # 思考过程（reasoning_content）；快速模式下即使模型返回也不展示
                reasoning = getattr(delta, "reasoning_content", None)
                if reasoning and deep_think:
                    if thinking_started_at is None:
                        thinking_started_at = time.perf_counter()
                    thinking_ended_at = time.perf_counter()
                    yield _sse({"type": "thinking", "content": reasoning})
                # 正式回答
                if getattr(delta, "content", None):
                    if thinking_ended_at is not None and thinking_started_at is not None:
                        thinking_ended_at = time.perf_counter()
                    answer_parts.append(delta.content)
                    yield _sse({"type": "answer", "content": delta.content})
        except asyncio.TimeoutError:
            yield _sse({"type": "error", "message": "AI 推理超时"})
            yield "data: [DONE]\n\n"
            return
        except Exception as exc:  # noqa: BLE001
            yield _sse({"type": "error", "message": f"AI 推理失败：{exc}"})
            yield "data: [DONE]\n\n"
            return

        thinking_elapsed = 0.0
        if thinking_started_at is not None:
            thinking_elapsed = round((thinking_ended_at or thinking_started_at) - thinking_started_at, 1)
        yield _sse({
            "type": "done",
            "confidence": "high",
            "deep_think": deep_think,
            "thinking_elapsed": thinking_elapsed,
            "elapsed_ms": int((time.perf_counter() - started) * 1000),
            # 在线模式同样返回引用来源，便于前端可核查（R-05/R-06）
            "citations": rag_citations,
        })
        yield "data: [DONE]\n\n"

        # 落问答日志（source=online），与离线历史区分（仅正常完成才记录）
        try:
            from app.models.spec import QaLog
            db.add(QaLog(
                user_id=user.id,
                question=body.question[:500],
                answer="".join(answer_parts),
                matched=len(rag_citations),
                source="online",
            ))
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()  # 历史写入失败不影响本次回答

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )
