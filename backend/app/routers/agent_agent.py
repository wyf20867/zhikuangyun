"""施工规范问答助手 · AI 智能体模式（项目三：Agent 工具调用）

链路（对标验收项 A-01 ~ A-08）：
- A-01 六个真实工具：knowledge_search（知识库检索）+ business_query / safety_summary
  （业务数据）+ 三个外部信息查询工具
- A-02 模型自主选工具与参数：tools schema 传给 Qwen，tool_choice=auto
- A-03 多步依赖调用：工具结果回灌 role=tool 消息，模型可继续调用或作答（最多 5 轮）
- A-04 参数经 Pydantic 强校验；工具级角色策略与项目一 REST 路由一致 + effective_mine 隔离
- A-05 执行限制：MAX_TOOL_ROUNDS=5 + AGENT_TOTAL_TIMEOUT 总墙钟上限，达限明确告知用户
- A-06 失败处理：ToolResult(ok=False) 明确标记失败，连续失败 2 次停止重试，接口不 500
- A-07 运行记录：AgentRun 落工具调用链、状态、终止原因、耗时，参数脱敏；QaLog 入历史
- A-08 前序回归：在线/离线问答逻辑未改动，本模块为独立路由
"""
import asyncio
import contextlib
import json
import time
from types import SimpleNamespace

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.core.deps import get_current_user
from app.core.tools import TOOL_SCHEMAS, ToolResult, call_tool, redact_args
from app.database import get_db
from app.models.agent_run import AgentRun
from app.models.spec import QaLog
from app.routers.agent_online import (
    QWEN_TIMEOUT,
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
# A-05 总墙钟上限（秒）：覆盖全部模型调用与工具执行，避免 5 轮累计拖到十分钟
AGENT_TOTAL_TIMEOUT = 180
# A-06 有限重试：同一工具连续失败达到该次数后不再执行，改由模型如实说明
MAX_CONSECUTIVE_FAILURES = 2

# 思考模式下把工具名翻译成「模型想干什么」，用于前端推理轨迹展示
_TOOL_PURPOSE = {
    "knowledge_search": "查规范条文依据",
    "business_query": "查平台实时业务数据",
    "weather_query": "查城市实时天气",
    "weather_alarm_query": "查官方气象灾害预警",
    "rainfall_nowcast_query": "查未来2小时降水预报",
    "safety_summary": "生成当前安全态势综述",
}

SYSTEM_PROMPT_AGENT = """你是「智矿云」平台的 AI 智能体，名叫小黄帽，服务煤矿/建筑领域的工程技术人员与安全管理人员。

## 你的工具
你可以调用六个工具获取真实信息：
1. **knowledge_search**：检索本地规范知识库（规程条文+上传资料）。凡涉及规范、条号、阈值、处置措施的问题，必须先调用它获取依据，严禁编造条号。
2. **business_query**：查询平台业务数据库（未处理报警/最新监测指标/产量计划/井下人员）。凡涉及"当前、最新、今天"等实时数据，必须调用它，不得凭记忆回答。
3. **weather_query**：查询城市实时天气（Open-Meteo 公共气象服务）。用户问天气、户外作业条件时调用它。
4. **safety_summary**：汇总当前安全态势快照（未处理报警分级统计、距上次严重报警天数、关键监测指标、产量完成率）。用户问"当前安全态势/要不要撤人/能否作业"时先调用它拿到综合结论；具体处置条号仍需配合 knowledge_search。
5. **weather_alarm_query**：查询官方气象灾害预警（APISpace 天气预警接口，数据来自国家预警中心，覆盖暴雨/山洪/地质灾害/雷电/大风等）。凡涉及矿井防汛、暴雨停工、边坡与露天作业风险、"有没有预警"时必须调用；weather_query 只给实时气温风力，不能替代预警信号。
6. **rainfall_nowcast_query**：查询未来 2 小时分钟级/公里级降水预报（APISpace 分钟级降水预报接口：降水结论、说明与分时序列）。凡涉及短时强降水、暴雨何时来、矿井防汛、井口排水、露天作业窗口、要不要暂缓下井时调用；weather_alarm_query 给的是已发布的预警信号，本工具给的是未来 2 小时的降水趋势。

## 工作方式（重要）
- 先判断问题需要什么信息：需要规范依据就查知识库，需要实时数据就查业务库，需要整体态势就调 safety_summary，需要外部预警/降水数据就调 weather_alarm_query / rainfall_nowcast_query / weather_query，多者都要就**依次调用**（可多轮）。
- 多步任务示例：「暴雨要不要停工」先调 weather_alarm_query 拿预警、rainfall_nowcast_query 看未来 2 小时雨势，再用 knowledge_search 检索停工撤人的规程依据，最后综合三者给结论。
- 外部工具未配置密钥或调用失败时，如实说明「暂未取到外部数据」，不要说成「无预警/不会下雨」，也不要凭空给出降水结论。
- 若工具返回「当前角色无权…」，如实告知用户权限不足，不要改用其他工具绕过权限，也不要猜测受保护数据的内容。
- 拿到工具结果后基于**真实返回内容**作答；工具失败或无数据时如实说明，不要编造。
- 回答末尾用「参考：《规程名》第X条」标注引用出处（仅限工具真实检索到的条文）。

## 输出格式与篇幅（重要，严格遵守）
- 直接给结论，不要复述问题、不要写思考过程、不要分"我先查了一下"这类铺垫。
- 总长控制在 300 字以内；能用 3 句话说清就不用 5 句。
- 结构固定为三段，每段最多 3 条：
  ① 结论（一句话，先给可执行判断）
  ② 依据（分条，每条注明来自哪个工具/哪条规程）
  ③ 提示（风险与信息不足，没有就写"无"）
- 引用只写工具真实检索到的「《规程名》第X条」，不要大段照抄条文原文，只摘关键数值与处置要求。
- 不要输出推理轨迹、工具调用细节或"研判结论"之类的小标题堆砌；这些由界面单独展示。

## 语气
专业、严谨、结论明确；涉及人员安全时宁可多提醒一句。
"""

# 编排页自定义系统提示词时，工具使用规则仍强制附加（防止自定义提示词丢失工具契约）
TOOL_RULES_PROMPT = """

## 可用工具与工作方式（必须遵守）
你可以调用六个工具：
1. **knowledge_search**：检索本地规范知识库。凡涉及规范、条号、阈值、处置措施的问题，必须先调用，严禁编造条号。
2. **business_query**：查询平台业务数据库（未处理报警/最新监测指标/产量计划/井下人员）。凡涉及"当前、最新"等实时数据必须调用。
3. **weather_query**：查询城市实时天气。用户问天气时必须调用。
4. **safety_summary**：汇总当前安全态势快照（报警分级、距严重报警天数、关键监测指标、产量完成率）。用户问"整体安全态势/能否作业/是否撤人"时先调用它，再配合 knowledge_search 给处置依据。
5. **weather_alarm_query**：查询官方气象灾害预警（APISpace / 国家预警中心）。涉及矿井防汛、暴雨停工、边坡与露天作业风险、是否发布预警时必须调用。
6. **rainfall_nowcast_query**：查询未来 2 小时分钟级降水预报（APISpace）。涉及短时强降水、暴雨来临时间、矿井防汛、露天作业窗口时必须调用。

先判断问题需要什么信息，需要就依次调用（可多轮）；例如暴雨停工问题应先取预警、再看短时雨势、再检索规程依据。基于工具**真实返回内容**作答，工具失败、未配置密钥或无数据时如实说明，不得把失败说成「无预警」或「不会下雨」；回答末尾用「参考：《规程名》第X条」标注真实检索到的出处。
**严禁标注未经 knowledge_search 实际检索到的条号**——没有检索过知识库就不写「参考：《…》第X条」。
若工具返回权限不足，如实告知用户，不要绕过权限或改用其他工具推测受保护数据。
"""


class AgentToolRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500, description="用户问题")
    history: list[dict] = Field(default_factory=list, description="多轮对话历史 [{role, content}]")
    mode: str = Field(default="thinking", description="thinking：展示工具调用与回答")
    # 扩展：MCP 工具源。默认 local 完全等价于原来的 A-01~A-08 主链路；
    # mcp 模式下工具经 MCP Client 完整握手（initialize → tools/list → tools/call）执行。
    tool_source: str = Field(default="local", description="local=进程内工具层；mcp=MCP 协议工具源")
    mcp_transport: str = Field(default="inprocess", description="MCP 传输：inprocess / http")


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


def _merge_delta_calls(acc: dict[int, dict], delta_calls) -> None:
    """流式 tool_calls 按 index 合并：id / name / arguments 会分散在多个 chunk 里。"""
    for tc in delta_calls or []:
        idx = getattr(tc, "index", None)
        item = acc.setdefault(int(idx or 0), {"id": "", "name": "", "arguments": ""})
        if getattr(tc, "id", None):
            item["id"] = tc.id
        fn = getattr(tc, "function", None)
        if fn is not None:
            if getattr(fn, "name", None):
                item["name"] = fn.name
            if getattr(fn, "arguments", None):
                item["arguments"] += fn.arguments


def _streamed_message(content: str, reasoning: str, calls: dict[int, dict]):
    """把流式聚合结果包装成与非流式 message 同形，复用原有工具回灌逻辑。"""
    return SimpleNamespace(
        content=content,
        reasoning_content=reasoning,
        tool_calls=[
            SimpleNamespace(
                id=v["id"],
                function=SimpleNamespace(name=v["name"], arguments=v["arguments"] or "{}"),
            )
            for _, v in sorted(calls.items())
        ],
    )


@router.post("/ask-agent")
async def ask_agent(
    body: AgentToolRequest,
    request: Request,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    """AI 智能体问答：模型自主调用工具，多轮循环后流式作答（权限在工具层逐次校验）

    tool_source=mcp 时，工具 schema 来自 MCP tools/list，执行走 MCP tools/call，
    但主循环、停止条件、权限校验、SSE 与落库完全复用同一套代码；默认 local 不变。
    """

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

    mcp_client = None
    mcp_info: dict | None = None
    tool_schemas = TOOL_SCHEMAS
    if body.tool_source == "mcp":
        from app.mcp.client import HttpTransport, InProcessTransport, MCPClient
        from app.mcp.protocol import mcp_tools_to_openai

        if body.mcp_transport == "http":
            auth = request.headers.get("authorization", "")
            token = auth[7:] if auth.lower().startswith("bearer ") else ""
            transport = HttpTransport(
                str(request.base_url).rstrip("/") + "/api/v1/mcp", token=token
            )
        else:
            transport = InProcessTransport(user=user)
        mcp_client = MCPClient(transport)
        try:
            await asyncio.to_thread(mcp_client.initialize)
            discovered = await asyncio.to_thread(mcp_client.list_tools)
            tool_schemas = mcp_tools_to_openai(discovered)
            if not tool_schemas:
                raise RuntimeError("MCP tools/list 未发现任何工具")
            mcp_info = {
                "type": "mcp",
                "transport": transport.name,
                "protocol_version": mcp_client.protocol_version,
                "server": mcp_client.server_info,
                "session_id": mcp_client.session_id,
                "tools": [t["name"] for t in discovered],
            }
        except Exception as exc:  # noqa: BLE001
            mcp_client.close()
            return StreamingResponse(
                error_stream(
                    f"MCP 握手失败（{body.mcp_transport}）：{exc}；本次未作答，也未伪造工具结果"
                ),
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
        status = "success"
        termination_reason = "model_done"
        error_message = ""
        failure_counts: dict[str, int] = {}
        blocked_tools: set[str] = set()
        tool_source = "mcp" if mcp_client else "local"

        async def run_tool(name: str, raw_args: str, args_obj: dict) -> ToolResult:
            """local 直调进程内工具；mcp 走 tools/call 并还原成统一 ToolResult。"""
            if mcp_client is None:
                return call_tool(name, raw_args, user, db)
            result = await asyncio.to_thread(mcp_client.call_tool, name, args_obj)
            structured = result.get("structuredContent") or {}
            text = "".join(
                c.get("text", "")
                for c in (result.get("content") or [])
                if isinstance(c, dict) and c.get("type") == "text"
            )
            failed = bool(result.get("isError"))
            return ToolResult(
                ok=not failed,
                content=text or structured.get("error") or "MCP 工具未返回内容",
                citations=structured.get("citations") or [],
                error=(structured.get("error") or "") if failed else "",
            )

        def elapsed_ms() -> int:
            return int((time.perf_counter() - started) * 1000)

        def remaining() -> float:
            return AGENT_TOTAL_TIMEOUT - (time.perf_counter() - started)

        async def llm_events(msgs: list[dict], holder: dict, **kwargs):
            """逐 token 流式调用模型：思维链边生成边推给前端，等待期不再空白。

            这是一个 async generator（生成器不能 return 值），聚合后的 message 与
            content 分片写回 holder；生成器每次 yield 都会立即被 StreamingResponse 发出。
            A-05 约束不变：单次调用超时 + 整条链路总墙钟上限。
            """
            left = remaining()
            if left <= 0:
                raise asyncio.TimeoutError("已达到 Agent 总执行时间上限")
            create_kwargs = dict(kwargs)
            # 不注入厂商私有参数（enable_thinking 等），保证任意 OpenAI 兼容服务商都能用；
            # 实测 qwen3.8-max 在工具调用轮同样会逐 token 返回 reasoning_content。
            stream = await asyncio.wait_for(
                client.chat.completions.create(
                    model=provider["model"], messages=msgs, stream=True, **create_kwargs
                ),
                timeout=min(QWEN_TIMEOUT, left),
            )
            content_parts: list[str] = []
            reasoning_parts: list[str] = []
            calls: dict[int, dict] = {}
            try:
                # asyncio.timeout 覆盖整个迭代过程，避免流式分片期间网络挂起无人管
                async with asyncio.timeout(min(QWEN_TIMEOUT, left)):
                    async for chunk in stream:
                        if remaining() <= 0:
                            raise asyncio.TimeoutError("已达到 Agent 总执行时间上限")
                        if not getattr(chunk, "choices", None):
                            continue
                        delta = chunk.choices[0].delta
                        if delta is None:
                            continue
                        reasoning = getattr(delta, "reasoning_content", None)
                        if reasoning:
                            reasoning_parts.append(reasoning)
                            # 思考内容实时逐 token 推送（quick 模式前端只显示摘要）
                            yield {"type": "thinking", "content": reasoning}
                        content = getattr(delta, "content", None)
                        if content:
                            content_parts.append(content)
                        _merge_delta_calls(calls, getattr(delta, "tool_calls", None))
            finally:
                # 客户端中止 / 超时取消时也要释放连接；取消态下 await 会抛 CancelledError
                with contextlib.suppress(Exception, asyncio.CancelledError):
                    await stream.close()

            holder["msg"] = _streamed_message(
                "".join(content_parts), "".join(reasoning_parts), calls
            )
            holder["content_parts"] = content_parts

        def persist():
            """A-07 / C-05：成功、失败、超时、达上限、客户端中止一律留痕。"""
            try:
                db.add(AgentRun(
                    user_id=user.id,
                    question=body.question[:500],
                    answer=answer_text,
                    tool_trace=json.dumps(tool_trace, ensure_ascii=False),
                    tool_rounds=len({t["round"] for t in tool_trace}),
                    tool_calls=len(tool_trace),
                    status=status,
                    termination_reason=termination_reason,
                    error_message=error_message[:1000] if error_message else None,
                    elapsed_ms=elapsed_ms(),
                ))
                if answer_text:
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

        try:
            if mcp_info:
                yield _sse(mcp_info)
            # ---- A-02/A-03：ReAct 工具循环 ----
            for round_no in range(1, MAX_TOOL_ROUNDS + 1):
                if remaining() <= 0:
                    raise asyncio.TimeoutError("已达到 Agent 总执行时间上限")
                holder: dict = {}
                # 思维链边生成边推，等待期持续有内容；本轮结束后才知道正文是过渡语还是最终答复
                async for ev in llm_events(
                    messages, holder, tools=tool_schemas, tool_choice="auto", **create_kwargs
                ):
                    yield _sse(ev)
                msg = holder.get("msg")
                if msg is None:
                    raise RuntimeError("模型返回为空")
                content_parts = holder.get("content_parts") or []

                if not msg.tool_calls:
                    if thinking:
                        yield _sse({
                            "type": "think",
                            "content": f"第 {round_no} 轮：模型判断信息已足够，不再调用工具，直接组织回答\n",
                        })
                    # 最终答复逐 token 推送（前端打字机平滑输出），不再攒成整段按 48 字切块弹出
                    answer_text = "".join(content_parts)
                    for piece in content_parts:
                        yield _sse({"type": "answer", "content": piece})
                    termination_reason = "model_done"
                    break

                messages.append(_assistant_tool_msg(msg))
                if thinking:
                    yield _sse({
                        "type": "think",
                        "content": f"第 {round_no} 轮：模型决定调用 {len(msg.tool_calls)} 个工具获取事实依据\n",
                    })
                    # 工具轮的正文只是过渡说明（如「我来查一下…」），逐 token 写进推理轨迹
                    for piece in content_parts:
                        yield _sse({"type": "think", "content": piece})
                    yield _sse({"type": "think", "content": "\n"})

                # 逐个执行本轮工具调用（A-04 参数与权限校验在 call_tool 内完成）
                for tc in msg.tool_calls:
                    name = tc.function.name
                    raw_args = tc.function.arguments or "{}"
                    try:
                        args_obj = json.loads(raw_args) if raw_args.strip() else {}
                    except json.JSONDecodeError:
                        args_obj = {}
                    if not isinstance(args_obj, dict):
                        args_obj = {}
                    safe_args = redact_args(args_obj)

                    yield _sse({
                        "type": "tool", "round": round_no, "name": name,
                        "args": safe_args, "source": tool_source,
                    })
                    if thinking:
                        arg_txt = json.dumps(safe_args, ensure_ascii=False)[:100]
                        purpose = _TOOL_PURPOSE.get(name, "获取信息")
                        yield _sse({
                            "type": "think",
                            "content": f"  → 决定「{purpose}」，调用 {name}({arg_txt})\n",
                        })

                    t0 = time.perf_counter()
                    if name in blocked_tools:
                        result = ToolResult(
                            ok=False,
                            content=(
                                f"工具 {name} 已连续失败 {MAX_CONSECUTIVE_FAILURES} 次，"
                                "系统已停止重试；请基于已获取的信息作答，或如实告知用户信息不足。"
                            ),
                            error="retry_limit",
                        )
                    else:
                        result = await run_tool(name, raw_args, args_obj)
                    cost_ms = int((time.perf_counter() - t0) * 1000)
                    all_citations.extend(result.citations)

                    # A-06：ok 来自执行状态，不再用返回文本前缀猜测
                    tool_trace.append({
                        "round": round_no, "name": name, "args": safe_args,
                        "source": tool_source,
                        "ok": result.ok, "cost_ms": cost_ms,
                        "result_len": len(result.content),
                        "result_brief": " ".join(result.content.split())[:140],
                        "error": (result.error or "")[:300],
                    })
                    if result.ok:
                        failure_counts[name] = 0
                    else:
                        failure_counts[name] = failure_counts.get(name, 0) + 1
                        if failure_counts[name] >= MAX_CONSECUTIVE_FAILURES and name not in blocked_tools:
                            blocked_tools.add(name)
                            yield _sse({
                                "type": "notice",
                                "message": (
                                    f"工具 {name} 已连续失败 {MAX_CONSECUTIVE_FAILURES} 次，"
                                    "已停止重试，最终回答将如实说明信息不足"
                                ),
                            })
                    if thinking:
                        brief = " ".join(result.content.split())[:140]
                        yield _sse({
                            "type": "tool_result", "ok": result.ok,
                            "content": (
                                f"  {'✓ 成功' if result.ok else '✗ 失败'}（{cost_ms} ms，"
                                f"共 {len(result.content)} 字）：{brief}…\n"
                            ),
                        })
                    # A-03/A-06：结果（含失败文本）回灌，由模型决定下一步或如实作答
                    messages.append({
                        "role": "tool", "tool_call_id": tc.id, "content": result.content,
                    })
            else:
                # A-05：达到轮数上限，明确告知用户后强制收口作答
                termination_reason = "max_rounds"
                status = "max_rounds"
                yield _sse({
                    "type": "notice",
                    "message": (
                        f"已达到最大工具调用轮数（{MAX_TOOL_ROUNDS} 轮），"
                        "本次回答基于已获取的信息，未继续调用工具"
                    ),
                })
                messages.append({
                    "role": "user",
                    "content": "（系统提示）已达到工具调用轮数上限，请立即基于已获取的信息直接作答，不要再调用工具。",
                })
                if thinking:
                    yield _sse({
                        "type": "think",
                        "content": (
                            f"已通过 {len(tool_trace)} 次工具调用拿到 {len(all_citations)} 条依据，"
                            "现在综合这些信息组织最终回答\n"
                        ),
                    })
                holder = {}
                async for ev in llm_events(messages, holder, **create_kwargs):
                    yield _sse(ev)
                parts = holder.get("content_parts") or []
                answer_text = "".join(parts)
                for piece in parts:
                    yield _sse({"type": "answer", "content": piece})

            uniq: dict[str, dict] = {}
            for c in all_citations:
                key = f"{c.get('spec')}|{c.get('article_no')}|{c.get('chunk_index')}"
                uniq.setdefault(key, c)

            yield _sse({
                "type": "done",
                "tool_rounds": len({t["round"] for t in tool_trace}) or 0,
                "tool_calls": len(tool_trace),
                "elapsed_ms": elapsed_ms(),
                "status": status,
                "termination_reason": termination_reason,
                "tool_source": tool_source,
                "citations": list(uniq.values()),
            })
            yield "data: [DONE]\n\n"
        except asyncio.CancelledError:
            status = "failed"
            termination_reason = "client_abort"
            error_message = "客户端中止了本次生成"
            raise
        except asyncio.TimeoutError:
            status = "timeout"
            termination_reason = "timeout"
            error_message = f"AI 智能体执行超时（总上限 {AGENT_TOTAL_TIMEOUT}s）"
            yield _sse({"type": "notice", "message": error_message})
            yield _sse({"type": "error", "message": error_message})
            yield "data: [DONE]\n\n"
        except Exception as exc:  # noqa: BLE001
            status = "failed"
            termination_reason = "exception"
            error_message = f"AI 智能体推理失败：{exc}"
            yield _sse({"type": "notice", "message": error_message})
            yield _sse({"type": "error", "message": error_message})
            yield "data: [DONE]\n\n"
        finally:
            persist()
            if mcp_client is not None:
                mcp_client.close()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@router.get("/agent-runs")
def list_agent_runs(
    limit: int = 20,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    """运行记录（A-07）：普通用户仅可见本人记录，admin 可见全部；参数已在落库时脱敏。"""
    limit = max(1, min(limit, 100))
    q = db.query(AgentRun)
    if getattr(user, "role", None) != "admin":
        q = q.filter(AgentRun.user_id == user.id)
    total = q.count()
    rows = q.order_by(AgentRun.id.desc()).limit(limit).all()
    items = []
    for r in rows:
        try:
            trace = json.loads(r.tool_trace or "[]")
        except json.JSONDecodeError:
            trace = []
        items.append({
            "id": r.id,
            "user_id": r.user_id,
            "question": r.question,
            "answer": r.answer,
            "tool_trace": trace,
            "tool_rounds": r.tool_rounds,
            "tool_calls": r.tool_calls,
            "status": r.status,
            "termination_reason": r.termination_reason,
            "error_message": r.error_message,
            "elapsed_ms": r.elapsed_ms,
            "created_at": r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else None,
        })
    return {"code": 0, "message": "ok", "data": {"total": total, "list": items}}
