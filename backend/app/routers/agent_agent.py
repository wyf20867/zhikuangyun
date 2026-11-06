"""施工规范问答助手 · AI 智能体模式（项目三：Agent 工具调用）

链路（对标验收项 A-01 ~ A-08）：
- A-01 两个真实工具：knowledge_search（知识库检索）+ business_query（业务数据查询）
- A-02 模型自主选工具与参数：tools schema 传给 Qwen，tool_choice=auto
- A-03 多步依赖调用：工具结果回灌 role=tool 消息，模型可继续调用或作答（最多 5 轮）
- A-04 权限校验：工具执行内走 effective_mine 数据隔离
- A-05 执行限制：MAX_TOOL_ROUNDS=5 防死循环
- A-06 失败处理：工具异常转错误文本回灌，接口不 500
- A-07 运行记录：AgentRun 表落工具调用链；QaLog(source="agent") 入问答历史
- A-08 前序回归：在线/离线问答逻辑未改动，本模块为独立路由
"""
import asyncio
import json
import time
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.core.deps import get_current_user
from app.core.tools import TOOL_SCHEMAS, call_tool
from app.database import get_db
from app.models.agent_run import AgentRun
from app.models.spec import QaLog
from app.routers.agent_online import (
    SSE_HEADERS,
    _load_agent_settings,
    _new_client,
    _resolve_provider,
    _sse,
)
from sqlalchemy.orm import Session

router = APIRouter(prefix="/agent", tags=["施工规范问答助手-智能体模式"])

# A-05 执行限制：工具调用轮数上限（每轮可并行多个工具调用）
MAX_TOOL_ROUNDS = 5

# 思考模式下把工具名翻译成「模型想干什么」，用于前端推理轨迹展示
_TOOL_PURPOSE = {
    "knowledge_search": "查规范条文依据",
    "business_query": "查平台实时业务数据",
    "weather_query": "查城市实时天气",
    "safety_summary": "生成当前安全态势综述",
}

SYSTEM_PROMPT_AGENT = """你是「智矿云」平台的 AI 智能体，名叫小黄帽，服务煤矿/建筑领域的工程技术人员与安全管理人员。

## 你的工具
你可以调用四个工具获取真实信息：
1. **knowledge_search**：检索本地规范知识库（规程条文+上传资料）。凡涉及规范、条号、阈值、处置措施的问题，必须先调用它获取依据，严禁编造条号。
2. **business_query**：查询平台业务数据库（未处理报警/最新监测指标/产量计划/井下人员）。凡涉及"当前、最新、今天"等实时数据，必须调用它，不得凭记忆回答。
3. **weather_query**：查询城市实时天气（Open-Meteo 公共气象服务）。用户问天气、户外作业条件时调用它。
4. **safety_summary**：汇总当前安全态势快照（未处理报警分级统计、距上次严重报警天数、关键监测指标、产量完成率）。用户问"当前安全态势/要不要撤人/能否作业"时先调用它拿到综合结论；具体处置条号仍需配合 knowledge_search。

## 工作方式（重要）
- 先判断问题需要什么信息：需要规范依据就查知识库，需要实时数据就查业务库，需要整体态势就调 safety_summary，三者都要就**依次调用**（可多轮）。
- 拿到工具结果后基于**真实返回内容**作答；工具失败或无数据时如实说明，不要编造。
- 回答末尾用「参考：《规程名》第X条」标注引用出处（仅限工具真实检索到的条文）。

## 语气
专业、严谨、结论明确；涉及人员安全时宁可多提醒一句。
"""

# 编排页自定义系统提示词时，工具使用规则仍强制附加（防止自定义提示词丢失工具契约）
TOOL_RULES_PROMPT = """

## 可用工具与工作方式（必须遵守）
你可以调用四个工具：
1. **knowledge_search**：检索本地规范知识库。凡涉及规范、条号、阈值、处置措施的问题，必须先调用，严禁编造条号。
2. **business_query**：查询平台业务数据库（未处理报警/最新监测指标/产量计划/井下人员）。凡涉及"当前、最新"等实时数据必须调用。
3. **weather_query**：查询城市实时天气。用户问天气时必须调用。
4. **safety_summary**：汇总当前安全态势快照（报警分级、距严重报警天数、关键监测指标、产量完成率）。用户问"整体安全态势/能否作业/是否撤人"时先调用它，再配合 knowledge_search 给处置依据。

先判断问题需要什么信息，需要就依次调用（可多轮）；基于工具**真实返回内容**作答，工具失败或无数据时如实说明；回答末尾用「参考：《规程名》第X条」标注真实检索到的出处。
**严禁标注未经 knowledge_search 实际检索到的条号**——没有检索过知识库就不写「参考：《…》第X条」。
"""


class AgentToolRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500, description="用户问题")
    history: list[dict] = Field(default_factory=list, description="多轮对话历史 [{role, content}]")
    mode: str = Field(default="thinking", description="thinking：展示工具调用与回答")


def _build_agent_messages(body: AgentToolRequest, custom_prompt: str = "") -> list[dict]:
    system_prompt = (custom_prompt + TOOL_RULES_PROMPT) if custom_prompt else SYSTEM_PROMPT_AGENT
    messages: list[dict] = [{"role": "system", "content": system_prompt}]
    for h in (body.history or [])[-20:]:
        if isinstance(h, dict) and h.get("role") in ("user", "assistant") and h.get("content"):
            messages.append({"role": h["role"], "content": str(h["content"])})
    messages.append({"role": "user", "content": body.question})
    return messages


def _assistant_tool_msg(msg) -> dict:
    """把模型带 tool_calls 的回复转成可回灌的 assistant 消息（剔除 SDK 附加字段）"""
    return {
        "role": "assistant",
        "content": msg.content or "",
        "tool_calls": [
            {
                "id": tc.id,
                "type": "function",
                "function": {"name": tc.function.name, "arguments": tc.function.arguments},
            }
            for tc in (msg.tool_calls or [])
        ],
    }


def _chunk_text(text: str, size: int = 48) -> list[str]:
    """把最终回答切成小块按 SSE 顺序推送（前端打字机平滑输出）"""
    if not text:
        return []
    return [text[i:i + size] for i in range(0, len(text), size)]


@router.post("/ask-agent")
async def ask_agent(body: AgentToolRequest, db: Session = Depends(get_db), user=Depends(get_current_user)):
    """AI 智能体问答：模型自主调用工具（知识检索/业务查询），多轮循环后流式作答"""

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

    settings = _load_agent_settings(db)
    create_kwargs: dict = {}
    if settings and settings["temperature"] is not None:
        create_kwargs["temperature"] = settings["temperature"]

    client = _new_client(provider["api_key"], provider["base_url"])
    started = time.perf_counter()
    messages = _build_agent_messages(body, custom_prompt=settings["system_prompt"] if settings else "")
    tool_trace: list[dict] = []
    all_citations: list[dict] = []
    # 思考模式：把「模型决策 → 工具参数 → 工具返回」逐步推给前端展示；
    # quick 模式不输出这些事件，只给最终答案和工具步骤。
    thinking = body.mode != "quick"

    async def event_stream():
        answer_text = ""
        try:
            # ---- A-02/A-03：ReAct 工具循环 ----
            for round_no in range(1, MAX_TOOL_ROUNDS + 1):
                resp = await client.chat.completions.create(
                    model=provider["model"],
                    messages=messages,
                    tools=TOOL_SCHEMAS,
                    tool_choice="auto",
                    **create_kwargs,
                )
                msg = resp.choices[0].message if resp.choices else None
                if msg is None:
                    raise RuntimeError("模型返回为空")

                # 思维链（若模型返回）：推给前端
                reasoning = getattr(msg, "reasoning_content", None)
                if reasoning and thinking:
                    yield _sse({"type": "thinking", "content": reasoning})

                if not msg.tool_calls:
                    if thinking:
                        yield _sse({
                            "type": "think",
                            "content": f"第 {round_no} 轮：模型判断信息已足够，不再调用工具，直接组织回答\n",
                        })
                    answer_text = msg.content or ""
                    break

                # 回灌 assistant 的工具调用消息
                messages.append(_assistant_tool_msg(msg))
                if thinking:
                    yield _sse({
                        "type": "think",
                        "content": f"第 {round_no} 轮：模型决定调用 {len(msg.tool_calls)} 个工具获取事实依据\n",
                    })

                # 逐个执行本轮工具调用（A-04 权限在工具内部校验）
                for tc in msg.tool_calls:
                    name = tc.function.name
                    raw_args = tc.function.arguments or "{}"
                    try:
                        args_summary = json.loads(raw_args) if raw_args.strip() else {}
                    except json.JSONDecodeError:
                        args_summary = {}
                    args_obj = args_summary if isinstance(args_summary, dict) else {}
                    # 通知前端正在调用工具
                    yield _sse({
                        "type": "tool", "round": round_no, "name": name,
                        "args": args_obj,
                    })
                    if thinking:
                        arg_txt = json.dumps(args_obj, ensure_ascii=False)[:100]
                        purpose = _TOOL_PURPOSE.get(name, "获取信息")
                        yield _sse({
                            "type": "think",
                            "content": f"  → 决定「{purpose}」，调用 {name}({arg_txt})\n",
                        })

                    t0 = time.perf_counter()
                    result, cites = call_tool(name, raw_args, user, db)
                    cost_ms = int((time.perf_counter() - t0) * 1000)
                    all_citations.extend(cites)
                    ok = not result.startswith(("工具执行失败", "工具参数", "不存在的工具", "未知的业务对象"))
                    tool_trace.append({
                        "round": round_no, "name": name, "args": args_summary,
                        "ok": ok, "result_len": len(result),
                    })
                    if thinking:
                        brief = " ".join(result.split())[:140]
                        yield _sse({
                            "type": "tool_result", "ok": ok,
                            "content": (
                                f"  {'✓ 成功' if ok else '✗ 失败'}（{cost_ms} ms，共 {len(result)} 字）：{brief}…\n"
                            ),
                        })
                    # A-06：结果（含错误文本）回灌，由模型决定重试或如实作答
                    messages.append({"role": "tool", "tool_call_id": tc.id, "content": result})
            else:
                # A-05：达到轮数上限，强制收口作答
                messages.append({
                    "role": "user",
                    "content": "（系统提示）已达到工具调用轮数上限，请立即基于已获取的信息直接作答，不要再调用工具。",
                })
                resp = await client.chat.completions.create(
                    model=provider["model"], messages=messages, **create_kwargs,
                )
                answer_text = (resp.choices[0].message.content or "") if resp.choices else ""

            if thinking:
                yield _sse({
                    "type": "think",
                    "content": (
                        f"已通过 {len(tool_trace)} 次工具调用拿到 {len(all_citations)} 条依据，"
                        "现在综合这些信息组织最终回答\n"
                    ),
                })

            # ---- 流式输出最终回答 ----
            for piece in _chunk_text(answer_text):
                yield _sse({"type": "answer", "content": piece})

            # 去重引用（同一条文被多轮检索时只留一份）
            uniq: dict[str, dict] = {}
            for c in all_citations:
                key = f"{c.get('spec')}|{c.get('article_no')}|{c.get('chunk_index')}"
                uniq.setdefault(key, c)

            # 智能体返回"工具调用轮次/次数"，不返回 RAG 的匹配度（它不是检索链路）
            yield _sse({
                "type": "done",
                "tool_rounds": len({t["round"] for t in tool_trace}) or 0,
                "tool_calls": len(tool_trace),
                "elapsed_ms": int((time.perf_counter() - started) * 1000),
                "citations": list(uniq.values()),
            })
            yield "data: [DONE]\n\n"
        except asyncio.TimeoutError:
            yield _sse({"type": "error", "message": "AI 智能体推理超时"})
            yield "data: [DONE]\n\n"
            return
        except Exception as exc:  # noqa: BLE001
            yield _sse({"type": "error", "message": f"AI 智能体推理失败：{exc}"})
            yield "data: [DONE]\n\n"
            return

        # ---- A-07：运行记录落库（失败不影响回答）----
        try:
            db.add(AgentRun(
                user_id=user.id,
                question=body.question[:500],
                answer=answer_text,
                tool_trace=json.dumps(tool_trace, ensure_ascii=False),
                tool_rounds=len({t["round"] for t in tool_trace}),
                elapsed_ms=int((time.perf_counter() - started) * 1000),
            ))
            db.add(QaLog(
                user_id=user.id,
                question=body.question[:500],
                answer=answer_text,
                matched=len(all_citations),
                source="agent",
            ))
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@router.get("/agent-runs")
def list_agent_runs(
    limit: int = 20,
    db: Session = Depends(get_db),
    _=Depends(get_current_user),
):
    """最近的智能体运行记录（工具调用链可追溯，A-07）"""
    limit = max(1, min(limit, 100))
    rows = (
        db.query(AgentRun)
        .order_by(AgentRun.id.desc())
        .limit(limit)
        .all()
    )
    items = []
    for r in rows:
        try:
            trace = json.loads(r.tool_trace or "[]")
        except json.JSONDecodeError:
            trace = []
        items.append({
            "id": r.id,
            "question": r.question,
            "answer": r.answer,
            "tool_trace": trace,
            "tool_rounds": r.tool_rounds,
            "elapsed_ms": r.elapsed_ms,
            "created_at": r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else None,
        })
    return {"code": 0, "message": "ok", "data": {"total": len(items), "list": items}}
