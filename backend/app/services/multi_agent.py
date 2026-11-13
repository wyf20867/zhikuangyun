"""多智能体协同研判编排（扩展能力，独立于项目三的单 Agent 链路）

真实的多 Agent 要素，逐条可查：
1. 多个角色各自独立的 system prompt 与 messages 链（不是同一条链换工具）
2. 协调 Agent 由模型产出派发计划，决定启用哪些角色、各自任务、依赖关系
3. 专业子 Agent 并行执行，每个只能用自己域内的工具；工具仍走 call_tool，
   因此 A-04 的角色/矿山权限校验完全复用，不绕过
4. 共享事实板 blackboard：后一批 Agent 读前一批 Agent 的真实产出作为输入，
   「规程检索员」的检索依据来自「数据员」查到的真实报警
5. 审核 Agent 汇总并裁决：检查失败项、冲突与引用，生成最终答复
6. 父子运行记录：协调步骤为父，各子 Agent / 审核步骤挂到父步骤下

不引入 LangGraph/AutoGen 等框架，也不伪造任何工具结果：模型不可用即如实报错，
计划解析失败会明确标注 plan_source=rule，绝不把规则结果说成模型决策。
"""
import asyncio
import contextlib
import json
import re
import time
from types import SimpleNamespace

from app.core.tools import TOOL_SCHEMAS, call_tool, redact_args
from app.database import SessionLocal
from app.routers.agent_agent import _merge_delta_calls, _streamed_message
from app.routers.agent_online import QWEN_TIMEOUT

# 整条协同链路的总墙钟上限（秒），覆盖协调 + 两批子 Agent + 审核。
# 实测耗时：协调约 12s + 第一批并行约 34s + 第二批规程员最慢 89s + 审核 25~40s。
# 原 180s 在知识检索偏慢时会把最后一步（审核汇总）直接砍掉，留足余量到 240s。
MULTI_AGENT_TIMEOUT = 240
# 每个子 Agent 最多调用几次工具，避免单个角色拖垮整条链路
MAX_TOOLS_PER_AGENT = 2
# 事实板里每个角色的结论长度（写进库与推给前端的摘要）
MAX_SUMMARY_CHARS = 600

COORDINATOR_PROMPT = """你是「智矿云」多智能体协同研判的协调员。把用户的问题拆成子任务，派给下面的专业智能体。

可用角色（role 必须原样使用）：
- data_agent 安全生产数据员：查平台实时报警、监测指标、人员定位、产量计划、安全态势
- policy_agent 规程检索员：检索本地规范知识库里的处置条款、阈值与停工撤人依据
- weather_agent 外部气象员：查实时天气、官方气象灾害预警、未来 2 小时降水预报

规则：
- 只输出一个 JSON 对象，不要任何解释或 Markdown 围栏。
- 格式：{"scenario":"一句话场景", "assignments":[{"role":"data_agent","task":"一句中文子任务","depends_on":[]}, ...]}
- 至少派发 2 个不同角色，每个角色最多出现一次。
- 若问题涉及「按规程处置」，让 policy_agent 的 depends_on 填 ["data_agent"]，
  这样它能拿到数据员查到的真实报警类型再决定检索词；其他角色依赖留空数组。
- 派给 weather_agent 的任务必须带一个查询城市；用户没说地点就写「太原」，
  避免外部气象工具因缺少城市/经纬度而只能请求补充信息。
- task 只描述要查什么，不要替子智能体编造结论、条号或数据。
"""

REVIEWER_PROMPT = """你是「智矿云」多智能体协同研判的审核汇总员，负责把各智能体写进共享事实板的结论合成一份最终答复。

硬性要求：
- 只能使用事实板里真实出现的数据与条文，严禁编造条号、数值或结论。
- 任一智能体标记「失败 / 未取到」时，必须在答复中明确写出哪部分信息不足，
  不得把失败说成「无报警」「无预警」「不会下雨」或「可以作业」。
- 若不同智能体的结论互相冲突，指出冲突并给出保守建议，不要擅自抹平。
- 结构：① 结论（先给一句可执行判断）② 依据（分条列出，注明来自哪个智能体）
  ③ 建议动作 ④ 信息不足与风险提示。
- 引用只允许写事实板中真实检索到的「《规程名》第X条」，没有就写「本次未检索到规程条文」。
- 中文、专业、简洁，总长控制在 500 字内。
"""

WORKER_ROLES = {
    "data_agent": {
        "name": "安全生产数据员",
        "tools": ["business_query", "safety_summary"],
        "duty": "查询平台实时业务数据：未处理报警、监测指标、人员定位、产量计划与安全态势汇总",
        "default_task": "查询当前未处理报警与关键监测指标，给出安全态势要点",
    },
    "policy_agent": {
        "name": "规程检索员",
        "tools": ["knowledge_search"],
        "duty": "检索本地规范知识库，找出与当前报警/作业风险对应的处置条款与阈值",
        "default_task": "检索与当前报警类型对应的处置规程、停工撤人条件与阈值",
    },
    "weather_agent": {
        "name": "外部气象员",
        "tools": ["weather_query", "weather_alarm_query", "rainfall_nowcast_query"],
        "duty": "查询外部实时天气、官方气象灾害预警与未来 2 小时降水，判断露天作业与防汛风险",
        "default_task": "查询当前气象灾害预警与未来 2 小时降水趋势，判断户外作业风险",
    },
}

ROLE_ORDER = ["data_agent", "policy_agent", "weather_agent"]


def role_schemas(role: str) -> list[dict]:
    """该角色专属的工具 schema 子集：专业分工在工具层面就隔离了。"""
    allowed = set(WORKER_ROLES[role]["tools"])
    return [s for s in TOOL_SCHEMAS if s["function"]["name"] in allowed]


def user_snapshot(user) -> SimpleNamespace:
    """把 ORM 用户复制成轻量快照，供并行线程里的工具做权限校验（Session 不跨线程）。"""
    return SimpleNamespace(
        id=getattr(user, "id", None),
        username=getattr(user, "username", ""),
        real_name=getattr(user, "real_name", ""),
        role=getattr(user, "role", ""),
        mine_id=getattr(user, "mine_id", None),
        status=getattr(user, "status", 1),
    )


def default_plan() -> dict:
    """模型计划解析失败时的内置分解规则；调用方必须标注 plan_source=rule。"""
    return {
        "scenario": "安全报警与作业条件综合研判",
        "assignments": [
            {"role": "data_agent", "task": WORKER_ROLES["data_agent"]["default_task"], "depends_on": []},
            {
                "role": "policy_agent",
                "task": WORKER_ROLES["policy_agent"]["default_task"],
                "depends_on": ["data_agent"],
            },
            {"role": "weather_agent", "task": WORKER_ROLES["weather_agent"]["default_task"], "depends_on": []},
        ],
    }


def parse_plan(raw: str) -> dict:
    """解析协调 Agent 的 JSON 计划；任何不合规都抛 ValueError 交由上层降级。"""
    if not raw or not raw.strip():
        raise ValueError("协调 Agent 返回为空")
    cleaned = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("协调 Agent 未输出 JSON 对象")
    data = json.loads(cleaned[start:end + 1])
    assigns = data.get("assignments")
    if not isinstance(assigns, list) or not assigns:
        raise ValueError("派发计划缺少 assignments")

    seen: set[str] = set()
    out: list[dict] = []
    for item in assigns:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        if role not in WORKER_ROLES or role in seen:
            continue
        seen.add(role)
        deps = item.get("depends_on") or []
        if not isinstance(deps, list):
            deps = []
        # 只保留对 data_agent 的有效依赖，避免自依赖/环/不存在的角色
        deps = [d for d in deps if d == "data_agent" and role != "data_agent"]
        task = str(item.get("task") or "").strip()[:300] or WORKER_ROLES[role]["default_task"]
        out.append({"role": role, "task": task, "depends_on": deps})
    if len(out) < 2:
        raise ValueError("有效派发角色少于 2 个")
    out.sort(key=lambda a: ROLE_ORDER.index(a["role"]))
    return {
        "scenario": str(data.get("scenario") or "综合研判")[:200],
        "assignments": out,
    }


def _assistant_tool_msg(msg) -> dict:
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


class Collaboration:
    """一次多智能体协同：协调 → 并行专业 Agent → 审核汇总。"""

    def __init__(self, question: str, provider: dict, settings: dict | None, user, emit):
        from app.routers.agent_online import _new_client

        self.question = question
        self.provider = provider
        self.settings = settings or {}
        self.user = user_snapshot(user)
        self.emit = emit
        self.client = _new_client(provider["api_key"], provider["base_url"])
        self.started = time.perf_counter()
        self.deadline = self.started + MULTI_AGENT_TIMEOUT
        self.blackboard: dict[str, dict] = {}
        self.steps: list[dict] = []
        self.plan: dict = {}
        self.plan_source = "model"
        self.final_answer = ""
        self.status = "success"
        self.termination_reason = "review_done"
        self.error = ""
        self.tool_calls = 0
        self.all_citations: list[dict] = []

    def elapsed_ms(self) -> int:
        return int((time.perf_counter() - self.started) * 1000)

    def remaining(self) -> float:
        return self.deadline - time.perf_counter()

    async def ask_llm(self, messages: list[dict], on_delta=None, **kwargs):
        """模型调用；传入 on_delta(kind, text) 时走流式，逐 token 实时回调。

        kind = reasoning（思维链） / content（正文）。工具调用的流式分片按 index 合并，
        返回对象与非流式 resp 同形，调用方无需改动。不传 on_delta 时保持非流式，
        便于命令行脚本与单元测试独立验证编排逻辑。
        """
        left = self.remaining()
        if left <= 0:
            raise asyncio.TimeoutError("已达到多智能体协同总执行时间上限")
        create_kwargs = dict(kwargs)
        temp = self.settings.get("temperature")
        if temp is not None:
            create_kwargs.setdefault("temperature", temp)
        if on_delta is None:
            return await asyncio.wait_for(
                self.client.chat.completions.create(
                    model=self.provider["model"], messages=messages, **create_kwargs
                ),
                timeout=min(QWEN_TIMEOUT, left),
            )

        stream = await asyncio.wait_for(
            self.client.chat.completions.create(
                model=self.provider["model"], messages=messages, stream=True, **create_kwargs
            ),
            timeout=min(QWEN_TIMEOUT, left),
        )
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        calls: dict[int, dict] = {}
        try:
            async with asyncio.timeout(min(QWEN_TIMEOUT, left)):
                async for chunk in stream:
                    if self.remaining() <= 0:
                        raise asyncio.TimeoutError("已达到多智能体协同总执行时间上限")
                    if not getattr(chunk, "choices", None):
                        continue
                    delta = chunk.choices[0].delta
                    if delta is None:
                        continue
                    reasoning = getattr(delta, "reasoning_content", None)
                    if reasoning:
                        reasoning_parts.append(reasoning)
                        on_delta("reasoning", reasoning)
                    content = getattr(delta, "content", None)
                    if content:
                        content_parts.append(content)
                        on_delta("content", content)
                    _merge_delta_calls(calls, getattr(delta, "tool_calls", None))
        finally:
            with contextlib.suppress(Exception, asyncio.CancelledError):
                await stream.close()
        msg = _streamed_message("".join(content_parts), "".join(reasoning_parts), calls)
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

    def live_delta(self, role: str, only_reasoning: bool = False):
        """构造流式回调：把该角色的思维链实时推给前端（正文默认为结构化输出，不刷屏）。"""
        def _on(kind: str, text: str):
            if only_reasoning and kind != "reasoning":
                return
            self.emit({
                "type": "agent_delta", "role": role, "kind": kind, "text": text,
            })
        return _on

    async def tool(self, name: str, args: dict):
        """工具在独立 Session 的线程里执行，权限校验仍由 call_tool 完成。"""
        def _do():
            db = SessionLocal()
            try:
                return call_tool(name, dict(args), self.user, db)
            finally:
                db.close()

        return await asyncio.to_thread(_do)

    async def _coordinator(self) -> None:
        self.emit({"type": "stage", "phase": "plan", "label": "协调 Agent 正在拆解任务并派发"})
        resp = await self.ask_llm([
            {"role": "system", "content": COORDINATOR_PROMPT},
            {"role": "user", "content": self.question},
        ], max_tokens=400, on_delta=self.live_delta("coordinator", only_reasoning=True))
        raw = (resp.choices[0].message.content or "") if resp.choices else ""
        try:
            self.plan = parse_plan(raw)
        except (ValueError, json.JSONDecodeError) as exc:
            self.plan = default_plan()
            self.plan_source = "rule"
            self.termination_reason = "plan_fallback"
            self.emit({
                "type": "notice",
                "message": f"协调 Agent 的计划无法解析（{exc}），已改用内置分解规则；"
                           "本次派发不是模型决策，后续各智能体仍真实调用工具与模型",
            })
        self.emit({
            "type": "plan",
            "scenario": self.plan["scenario"],
            "source": self.plan_source,
            "assignments": [
                {
                    "role": a["role"],
                    "name": WORKER_ROLES[a["role"]]["name"],
                    "task": a["task"],
                    "depends_on": a["depends_on"],
                    "tools": WORKER_ROLES[a["role"]]["tools"],
                }
                for a in self.plan["assignments"]
            ],
        })
        self.steps.append({
            "seq": 0, "role": "coordinator", "name": "协调 Agent", "phase": "plan",
            "task": self.question, "depends_on": "",
            "status": "success" if self.plan_source == "model" else "failed",
            "tool_trace": "[]",
            "result_brief": json.dumps(self.plan, ensure_ascii=False)[:MAX_SUMMARY_CHARS],
            "citations": "[]",
            "error": "" if self.plan_source == "model" else "计划解析失败，已降级为内置规则",
            "elapsed_ms": self.elapsed_ms(),
        })

    async def _worker(self, assignment: dict) -> dict:
        role = assignment["role"]
        meta = WORKER_ROLES[role]
        deps = assignment["depends_on"]
        t0 = time.perf_counter()
        self.emit({
            "type": "agent_start", "role": role, "name": meta["name"],
            "task": assignment["task"], "tools": meta["tools"], "depends_on": deps,
        })

        injected = ""
        for dep in deps:
            entry = self.blackboard.get(dep)
            if entry:
                injected += (
                    f"\n\n## 来自「{entry['name']}」的共享事实（Agent 间消息）\n"
                    f"{entry['summary']}\n"
                    "你必须据此确定自己的检索词/参数，不要另起炉灶编造场景。"
                )
        system = (
            f"你是「智矿云」多智能体协同研判中的{meta['name']}，只负责：{meta['duty']}。\n"
            "先调用你专属的工具取真实数据，再基于工具真实返回输出结论。\n"
            "严禁编造条号、数值或结论；工具失败或无权限就如实写「未取到」，不要说成「没有」。\n"
            "不要回答不属于你职责范围的内容。" + injected
        )
        if role == "weather_agent":
            system += (
                '\n若任务未明确城市或经纬度，统一用 city="太原" 作为演示默认查询地点，'
                "并在结论里注明「默认地点：太原」；不要因为缺地点就放弃调用工具。"
            )
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": assignment["task"]},
        ]
        trace: list[dict] = []
        citations: list[dict] = []
        ok = True
        err = ""
        summary = ""

        try:
            resp = await self.ask_llm(
                messages, tools=role_schemas(role), tool_choice="auto",
                on_delta=self.live_delta(role),
            )
            msg = resp.choices[0].message if resp.choices else None
            if msg is None:
                raise RuntimeError("模型返回为空")

            if not msg.tool_calls:
                # 模型没调工具 = 本角色没拿到真实事实，如实标注，不伪造
                ok = False
                err = "模型未调用工具，本角色未取到真实数据"
                summary = (msg.content or err)[:MAX_SUMMARY_CHARS]
            else:
                messages.append(_assistant_tool_msg(msg))
                for tc in msg.tool_calls[:MAX_TOOLS_PER_AGENT]:
                    name = tc.function.name
                    try:
                        args = json.loads(tc.function.arguments or "{}")
                    except json.JSONDecodeError:
                        args = {}
                    if not isinstance(args, dict):
                        args = {}
                    result = await self.tool(name, args)
                    self.tool_calls += 1
                    citations.extend(result.citations)
                    brief = " ".join(result.content.split())[:160]
                    trace.append({
                        "name": name, "args": redact_args(args), "ok": result.ok,
                        "brief": brief, "error": (result.error or "")[:200],
                    })
                    self.emit({
                        "type": "agent_tool", "role": role, "name": name,
                        "args": redact_args(args), "ok": result.ok, "brief": brief,
                    })
                    if not result.ok:
                        ok = False
                        err = f"工具 {name} 失败：{brief}"
                    messages.append({
                        "role": "tool", "tool_call_id": tc.id, "content": result.content,
                    })
                messages.append({
                    "role": "user",
                    "content": "请基于上面的工具真实返回，用不超过 150 字写出你的结论要点："
                               "只写取到的事实与关键数值；失败项明确写「未取到」；"
                               "若有规程条文，原样写出《规程名》第X条。",
                })
                resp2 = await self.ask_llm(
                    messages, max_tokens=260,
                    on_delta=self.live_delta(role, only_reasoning=True),
                )
                summary = ((resp2.choices[0].message.content or "") if resp2.choices else "").strip()
                if not summary:
                    summary = "（模型未生成结论）"
                    ok = False
        except Exception as exc:  # noqa: BLE001 - 单个角色失败不影响其他角色
            ok = False
            err = f"{type(exc).__name__}: {exc}"[:400]
            summary = f"本角色执行失败，未取到数据：{err}"

        entry = {
            "role": role,
            "name": meta["name"],
            "summary": summary[:MAX_SUMMARY_CHARS],
            "ok": ok,
            "derived_from": deps,
            "citations": citations,
        }
        self.blackboard[role] = entry
        self.all_citations.extend(citations)
        elapsed = int((time.perf_counter() - t0) * 1000)

        self.emit({
            "type": "agent_done", "role": role, "name": meta["name"],
            "ok": ok, "summary": entry["summary"], "elapsed_ms": elapsed,
            "tool_calls": len(trace), "citations": citations,
        })
        self.emit({
            "type": "blackboard",
            "entries": [
                {
                    "role": r, "name": e["name"], "summary": e["summary"],
                    "ok": e["ok"], "derived_from": e["derived_from"],
                }
                for r, e in self.blackboard.items()
            ],
        })
        return {
            "seq": len(self.steps) + 1, "role": role, "name": meta["name"], "phase": "work",
            "task": assignment["task"], "depends_on": ",".join(deps),
            "status": "success" if ok else "failed",
            "tool_trace": json.dumps(trace, ensure_ascii=False),
            "result_brief": entry["summary"],
            "citations": json.dumps(citations, ensure_ascii=False),
            "error": err, "elapsed_ms": elapsed,
        }

    async def _run_wave(self, assignments: list[dict]) -> None:
        if not assignments:
            return
        results = await asyncio.gather(
            *(self._worker(a) for a in assignments), return_exceptions=True
        )
        for assignment, res in zip(assignments, results):
            if isinstance(res, Exception):
                role = assignment["role"]
                name = WORKER_ROLES[role]["name"]
                err = f"{type(res).__name__}: {res}"[:400]
                self.blackboard[role] = {
                    "role": role, "name": name, "ok": False,
                    "summary": f"本角色异常，未取到数据：{err}",
                    "derived_from": assignment["depends_on"], "citations": [],
                }
                self.steps.append({
                    "seq": len(self.steps) + 1, "role": role, "name": name, "phase": "work",
                    "task": assignment["task"], "depends_on": ",".join(assignment["depends_on"]),
                    "status": "failed", "tool_trace": "[]",
                    "result_brief": self.blackboard[role]["summary"], "citations": "[]",
                    "error": err, "elapsed_ms": 0,
                })
            else:
                self.steps.append(res)
        # 并发写入时各角色读到的 len(steps) 相同，收集完后统一按真实顺序重排
        for i, step in enumerate(self.steps):
            step["seq"] = i

    async def _reviewer(self) -> None:
        self.emit({"type": "stage", "phase": "review", "label": "审核汇总 Agent 正在裁决并生成答复"})
        lines = [f"用户问题：{self.question}", "", "共享事实板（各智能体真实产出）："]
        for role, e in self.blackboard.items():
            state = "成功" if e["ok"] else "失败 / 信息不足"
            derived = f"；输入依赖：{','.join(e['derived_from'])}" if e["derived_from"] else ""
            lines.append(f"- 【{e['name']} / {role}】状态：{state}{derived}\n  {e['summary']}")
        cites: dict[str, dict] = {}
        for c in self.all_citations:
            cites.setdefault(f"{c.get('spec')}|{c.get('article_no')}|{c.get('chunk_index')}", c)
        if cites:
            lines.append("\n真实检索到的条文引用：")
            for c in list(cites.values())[:8]:
                lines.append(f"- 《{c.get('spec')}》{c.get('article_no')}")

        def _review_delta(kind: str, text: str):
            if kind == "content":
                # 最终研判逐 token 推送，页面边生成边显示，不再攒成整段切块弹出
                self.emit({"type": "answer", "content": text})
            else:
                self.emit({
                    "type": "agent_delta", "role": "reviewer",
                    "kind": "reasoning", "text": text,
                })

        self.emit({
            "type": "stage", "phase": "answer", "label": "审核汇总 Agent 正在逐字生成最终研判",
        })
        # 前面角色耗时偏长时主动收窄篇幅，保证还能产出经审核的结论，而不是被总超时砍断
        review_tokens = 500 if self.remaining() < 100 else 900
        resp = await self.ask_llm([
            {"role": "system", "content": REVIEWER_PROMPT},
            {"role": "user", "content": "\n".join(lines)},
        ], max_tokens=review_tokens, on_delta=_review_delta)
        self.final_answer = ((resp.choices[0].message.content or "") if resp.choices else "").strip()
        if not self.final_answer:
            raise RuntimeError("审核汇总 Agent 未生成答复")
        self.steps.append({
            "seq": len(self.steps), "role": "reviewer", "name": "审核汇总 Agent", "phase": "review",
            "task": "汇总各智能体结论、校验失败项与引用、生成最终答复", "depends_on": "",
            "status": "success", "tool_trace": "[]",
            "result_brief": self.final_answer[:MAX_SUMMARY_CHARS],
            "citations": json.dumps(list(cites.values()), ensure_ascii=False),
            "error": "", "elapsed_ms": self.elapsed_ms(),
        })

    async def run(self) -> dict:
        self.emit({
            "type": "stage", "phase": "start", "label": "多智能体协同研判已启动",
        })
        await self._coordinator()
        assigns = self.plan["assignments"]
        wave1 = [a for a in assigns if not a["depends_on"]]
        wave2 = [a for a in assigns if a["depends_on"]]
        self.emit({
            "type": "stage", "phase": "work",
            "label": f"第一批并行执行 {len(wave1)} 个智能体",
        })
        await self._run_wave(wave1)
        if wave2:
            self.emit({
                "type": "stage", "phase": "work",
                "label": f"第二批执行 {len(wave2)} 个智能体（读取共享事实板）",
            })
            await self._run_wave(wave2)
        await self._reviewer()

        failed = [s for s in self.steps if s["status"] == "failed"]
        if failed:
            self.status = "partial"
        cites: dict[str, dict] = {}
        for c in self.all_citations:
            cites.setdefault(f"{c.get('spec')}|{c.get('article_no')}|{c.get('chunk_index')}", c)
        return {
            "plan": self.plan,
            "plan_source": self.plan_source,
            "blackboard": {
                r: {k: v for k, v in e.items() if k != "citations"}
                for r, e in self.blackboard.items()
            },
            "steps": self.steps,
            "final_answer": self.final_answer,
            "status": self.status,
            "termination_reason": self.termination_reason,
            "error": self.error,
            "tool_calls": self.tool_calls,
            "citations": list(cites.values()),
        }
