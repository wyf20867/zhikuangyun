"""多智能体协同研判测试：派发计划、角色隔离、共享事实板依赖、父子运行记录。

这里用「编排替身」替换模型与工具返回，只验证编排逻辑与持久化；
真实模型 + 真实工具的端到端演示见 scripts/demo_multi_agent.py。
"""
import json
from types import SimpleNamespace

import pytest

from app.core.tools import ToolResult
from app.models.multi_agent_run import MultiAgentRun, MultiAgentStep
from app.services import multi_agent as ma
from app.database import SessionLocal

PLAN = {
    "scenario": "瓦斯报警与暴雨停工综合研判",
    "assignments": [
        {"role": "data_agent", "task": "查当前未处理报警", "depends_on": []},
        {"role": "policy_agent", "task": "检索瓦斯超限处置规程", "depends_on": ["data_agent"]},
        {"role": "weather_agent", "task": "查气象预警与短时降水", "depends_on": []},
    ],
}


def _msg(content=None, tool_calls=None):
    return SimpleNamespace(content=content, tool_calls=tool_calls)


def _resp(msg):
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


def _tc(name, args):
    return SimpleNamespace(
        id=f"call_{name}",
        function=SimpleNamespace(name=name, arguments=json.dumps(args, ensure_ascii=False)),
    )


def _role_of(system: str) -> str:
    for role, meta in ma.WORKER_ROLES.items():
        if meta["name"] in system:
            return role
    return "data_agent"


def _install_fakes(monkeypatch, coordinator_reply=None):
    """用确定性的模型/工具替身，保证测试不依赖网络与真实密钥。"""
    async def fake_ask_llm(self, messages, on_delta=None, **kwargs):
        def _reply(msg, reasoning=""):
            # 模拟真实模型逐 token 回调：验证前端拿到的不是一整块文本
            for kind, text in (("reasoning", reasoning), ("content", msg.content or "")):
                if on_delta and text:
                    for i in range(0, len(text), 4):
                        on_delta(kind, text[i:i + 4])
            return _resp(msg)

        system = messages[0]["content"]
        if "协调员" in system:
            return _reply(_msg(content=coordinator_reply if coordinator_reply is not None
                               else json.dumps(PLAN, ensure_ascii=False)))
        if "审核汇总员" in system:
            return _reply(_msg(content="【测试结论】综合三方事实，建议先撤人再复核规程依据。"))
        role = _role_of(system)
        if kwargs.get("tools"):
            tool = ma.WORKER_ROLES[role]["tools"][0]
            args = {"question": "瓦斯超限处置"} if tool == "knowledge_search" else (
                {"entity": "alerts"} if tool == "business_query" else {"city": "太原"}
            )
            return _reply(_msg(tool_calls=[_tc(tool, args)]), reasoning="需要先调用工具取得真实数据")
        return _reply(_msg(content=f"【{role} 测试结论】已基于工具真实返回写出要点。"))

    async def fake_tool(self, name, args):
        citations = (
            [{"spec": "煤矿安全规程", "article_no": "第100条", "chunk_index": 0}]
            if name == "knowledge_search" else []
        )
        return ToolResult(ok=True, content=f"{name} 的测试返回内容", citations=citations)

    monkeypatch.setattr(ma.Collaboration, "ask_llm", fake_ask_llm)
    monkeypatch.setattr(ma.Collaboration, "tool", fake_tool)
    monkeypatch.setattr(
        "app.routers.agent_multi._resolve_provider",
        lambda db: {"api_key": "test-key", "base_url": "http://localhost", "model": "test-model", "name": "test"},
    )


def _events(response):
    out = []
    for line in response.text.splitlines():
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload and payload != "[DONE]":
            out.append(json.loads(payload))
    return out


def test_parse_plan_normalizes_dependencies():
    plan = ma.parse_plan(json.dumps({
        "scenario": "x",
        "assignments": [
            {"role": "data_agent", "task": "查报警"},
            {"role": "policy_agent", "task": "查规程", "depends_on": ["data_agent", "weather_agent", "ghost"]},
            {"role": "policy_agent", "task": "重复角色应丢弃"},
        ],
    }, ensure_ascii=False))
    assert [a["role"] for a in plan["assignments"]] == ["data_agent", "policy_agent"]
    assert plan["assignments"][1]["depends_on"] == ["data_agent"]


@pytest.mark.parametrize("raw", ["", "not json", "{}", '{"assignments":[]}',
                                 '{"assignments":[{"role":"unknown","task":"x"}]}'])
def test_parse_plan_invalid_falls_back(raw):
    with pytest.raises(ValueError):
        ma.parse_plan(raw)


def test_role_tool_schemas_are_isolated():
    for role, meta in ma.WORKER_ROLES.items():
        names = [s["function"]["name"] for s in ma.role_schemas(role)]
        assert names, role
        assert set(names) == set(meta["tools"]), role
    assert "knowledge_search" not in [s["function"]["name"] for s in ma.role_schemas("data_agent")]
    assert "business_query" not in [s["function"]["name"] for s in ma.role_schemas("policy_agent")]
    assert ma.default_plan()["assignments"][1]["depends_on"] == ["data_agent"]


def test_multi_agent_ask_requires_auth(client):
    r = client.post("/api/v1/agent/multi/ask", json={"question": "测试"})
    assert r.status_code == 401


def test_multi_agent_end_to_end(client, auth_header, monkeypatch):
    _install_fakes(monkeypatch)
    r = client.post(
        "/api/v1/agent/multi/ask",
        json={"question": "当前瓦斯报警该怎么处置？暴雨预警下要不要撤人？"},
        headers=auth_header,
    )
    assert r.status_code == 200, r.text[:400]
    events = _events(r)
    kinds = {e["type"] for e in events}
    assert {"stage", "plan", "agent_start", "agent_tool", "agent_done",
            "blackboard", "answer", "done"} <= kinds

    plan = next(e for e in events if e["type"] == "plan")
    assert plan["source"] == "model"
    dep = next(a for a in plan["assignments"] if a["role"] == "policy_agent")
    assert dep["depends_on"] == ["data_agent"]

    boards = [e for e in events if e["type"] == "blackboard"]
    last = boards[-1]["entries"]
    policy = next(x for x in last if x["role"] == "policy_agent")
    assert policy["derived_from"] == ["data_agent"], "规程员必须读数据员的共享事实"

    done = next(e for e in events if e["type"] == "done")
    assert done["run_id"]
    assert done["status"] == "success"
    assert done["tool_calls"] == 3
    assert done["agent_count"] == 5

    answer_events = [e for e in events if e["type"] == "answer"]
    assert len(answer_events) > 1, "最终答复必须逐 token 流式推送，不能整段一次弹出"
    assert "测试结论" in "".join(e["content"] for e in answer_events)
    assert any(e["type"] == "agent_delta" for e in events), "各角色思考过程应实时推送"

    listed = client.get("/api/v1/agent/multi/runs", headers=auth_header)
    assert listed.status_code == 200
    assert listed.json()["data"]["total"] >= 1

    detail = client.get(f"/api/v1/agent/multi/runs/{done['run_id']}", headers=auth_header)
    assert detail.status_code == 200
    steps = detail.json()["data"]["steps"]
    assert len(steps) == 5
    assert [s["seq"] for s in steps] == [0, 1, 2, 3, 4], "并发写入后步骤序号必须连续"
    coordinator = next(s for s in steps if s["role"] == "coordinator")
    assert coordinator["parent_step_id"] is None
    others = [s for s in steps if s["role"] != "coordinator"]
    assert all(s["parent_step_id"] == coordinator["id"] for s in others)
    assert any(s["depends_on"] == ["data_agent"] for s in steps)

    db = SessionLocal()
    try:
        assert db.query(MultiAgentRun).count() >= 1
        assert db.query(MultiAgentStep).count() >= 5
    finally:
        db.close()


def test_streaming_llm_merges_reasoning_and_tool_chunks():
    """流式分片：思维链/正文逐 token 回调，tool_calls 的 name/arguments 跨分片合并。"""
    import asyncio
    from types import SimpleNamespace as NS

    def d(content=None, reasoning=None, calls=None):
        return NS(choices=[NS(delta=NS(
            content=content, reasoning_content=reasoning, tool_calls=calls,
        ))])

    def tc(index, call_id=None, name=None, args=None):
        return NS(index=index, id=call_id, function=NS(name=name, arguments=args))

    chunks = [
        d(reasoning="需要"),
        d(reasoning="先查业务库", content="好的，"),
        d(content="我来查一下。", calls=[tc(0, call_id="call_1", name="business_query", args='{"entity":')]),
        d(calls=[tc(0, args='"alerts"}')]),
        d(),
    ]

    class FakeStream:
        def __aiter__(self):
            async def gen():
                for c in chunks:
                    yield c
            return gen()

        async def close(self):
            pass

    class FakeCompletions:
        async def create(self, **kwargs):
            assert kwargs["stream"] is True
            return FakeStream()

    collab = ma.Collaboration(
        "测试问题", {"api_key": "x", "base_url": "http://localhost", "model": "m"},
        {}, NS(id=1, role="admin", mine_id=None), lambda e: None,
    )
    collab.client = NS(chat=NS(completions=FakeCompletions()))

    seen = []
    resp = asyncio.run(collab.ask_llm(
        [{"role": "user", "content": "查报警"}],
        on_delta=lambda kind, text: seen.append((kind, text)),
    ))
    msg = resp.choices[0].message
    assert msg.content == "好的，我来查一下。"
    assert "".join(t for k, t in seen if k == "content") == msg.content
    assert "".join(t for k, t in seen if k == "reasoning") == "需要先查业务库"
    assert len(msg.tool_calls) == 1
    call = msg.tool_calls[0]
    assert call.id == "call_1"
    assert call.function.name == "business_query"
    assert json.loads(call.function.arguments) == {"entity": "alerts"}


def test_plan_fallback_is_marked_not_faked(client, auth_header, monkeypatch):
    _install_fakes(monkeypatch, coordinator_reply="协调模型这次没输出 JSON")
    r = client.post("/api/v1/agent/multi/ask", json={"question": "测试降级"}, headers=auth_header)
    events = _events(r)
    plan = next(e for e in events if e["type"] == "plan")
    assert plan["source"] == "rule"
    assert any("内置分解规则" in e["message"] for e in events if e["type"] == "notice")
    done = next(e for e in events if e["type"] == "done")
    assert done["plan_source"] == "rule"
