"""Agent 工具层与运行记录自动化测试。

覆盖验收项：
- A-04 工具参数 Pydantic 强校验、工具级角色策略与业务实体权限
- A-06 外部服务失败必须 ok=False，绝不标成成功、不伪造「无预警」
- A-07 参数脱敏、运行记录字段完整
- C-04 运行记录按用户隔离，不能跨账号读取问答内容

不依赖在线大模型：直接调用同步的 call_tool；HTTP 层只测鉴权与记录查询。
运行：在 backend 目录下 `pytest -q`
"""
import pytest

from app.core.security import hash_password
from app.core.tools import (
    ToolPermissionError,
    call_tool,
    check_tool_permission,
    redact_args,
)
from app.database import SessionLocal
from app.models.agent_run import AgentRun
from app.models.user import User


class _User:
    """轻量用户替身：工具层只读取 role / mine_id / id。"""

    def __init__(self, role, user_id=1, mine_id=1):
        self.role = role
        self.id = user_id
        self.mine_id = mine_id


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


# ---------------- A-04 权限一致性 ----------------

def test_business_query_role_policy_matches_rest_routes(client, db):
    """dispatcher 不能借 Agent 工具读到 /safety/* 下受保护的报警数据。"""
    denied = call_tool("business_query", {"entity": "alerts"}, _User("dispatcher"), db)
    assert denied.ok is False
    assert "无权" in denied.content

    allowed = call_tool("business_query", {"entity": "alerts", "limit": 3}, _User("admin"), db)
    assert allowed.ok is True


def test_business_query_entity_roles(client, db):
    """production 遵循 /production/* 的 admin+dispatcher 规则，safety 不得查看。"""
    assert call_tool("business_query", {"entity": "production"}, _User("dispatcher"), db).ok is True
    assert call_tool("business_query", {"entity": "production"}, _User("safety"), db).ok is False


def test_safety_summary_requires_admin_or_safety(client, db):
    """安全态势聚合含报警分级，maintainer / dispatcher 不得使用。"""
    assert call_tool("safety_summary", {}, _User("admin"), db).ok is True
    assert call_tool("safety_summary", {}, _User("maintainer"), db).ok is False


def test_shared_tools_available_to_all_roles():
    """知识检索与公共气象为共享资源，四个角色都通过权限校验。"""
    for role in ("admin", "safety", "dispatcher", "maintainer"):
        check_tool_permission("knowledge_search", {"question": "瓦斯超限处置"}, _User(role))
        check_tool_permission("weather_query", {"city": "太原"}, _User(role))
    with pytest.raises(ToolPermissionError):
        check_tool_permission("safety_summary", {}, _User("dispatcher"))


def test_mine_isolation_still_applies(client, db):
    """非 admin 即使显式传 mine_id，业务工具仍按所属矿山过滤（effective_mine）。"""
    res = call_tool(
        "business_query",
        {"entity": "alerts", "mine_id": 999, "limit": 3},
        _User("safety", mine_id=1),
        db,
    )
    assert res.ok is True
    assert "999" not in res.content


# ---------------- A-04 参数强校验 ----------------

def test_invalid_tool_arguments_are_rejected(db):
    admin = _User("admin")
    cases = [
        ("knowledge_search", {"question": "x", "top_k": 999}),
        ("business_query", {"entity": "not_exist"}),
        ("business_query", {"entity": "alerts", "limit": -1}),
        ("weather_query", {}),
        ("weather_query", {"city": "太原", "unexpected": 1}),
        ("unknown_tool", {}),
    ]
    for name, args in cases:
        res = call_tool(name, args, admin, db)
        assert res.ok is False, f"{name} {args} 应被拒绝"
        assert res.error


def test_malformed_json_arguments_are_rejected(db):
    res = call_tool("knowledge_search", "{bad json", _User("admin"), db)
    assert res.ok is False


# ---------------- A-06 失败判定 ----------------

def test_external_service_failure_is_not_marked_success(db, monkeypatch):
    from app.core import apispace

    def boom(*args, **kwargs):
        raise RuntimeError("模拟外部服务不可用")

    monkeypatch.setattr(apispace, "get", boom)
    res = call_tool(
        "weather_alarm_query", {"lonlat": "112.55,37.87"}, _User("admin"), db
    )
    assert res.ok is False
    assert res.error
    assert res.content.startswith("天气预警查询失败")
    # 失败时绝不能返回「当前无生效预警」这类正常无结果的结论
    assert "当前无生效中的气象灾害预警" not in res.content


def test_missing_token_failure_is_not_marked_success(db, monkeypatch):
    from app.core import apispace

    def no_token(*args, **kwargs):
        raise RuntimeError("未配置 APISPACE_TOKEN")

    monkeypatch.setattr(apispace, "get", no_token)
    res = call_tool(
        "rainfall_nowcast_query", {"lonlat": "112.55,37.87"}, _User("admin"), db
    )
    assert res.ok is False
    assert res.content.startswith("降水预报查询失败")
    # 失败时绝不能返回「当前短时无降水」这类正常无结果的结论
    assert "未来 2 小时分钟级降水预报" not in res.content


def test_invalid_lonlat_is_failure(db):
    res = call_tool(
        "weather_alarm_query", {"lonlat": "不是经纬度"}, _User("admin"), db
    )
    assert res.ok is False


# ---------------- A-07 脱敏与记录字段 ----------------

def test_redact_args_hides_secrets():
    out = redact_args({"api_key": "sk-xxx", "token": "abc", "city": "太原"})
    assert out["api_key"] == "***"
    assert out["token"] == "***"
    assert out["city"] == "太原"


def test_agent_run_model_records_termination():
    cols = {c.name for c in AgentRun.__table__.columns}
    assert {"status", "termination_reason", "tool_calls", "error_message"} <= cols


def test_ask_agent_requires_authentication(client):
    r = client.post("/api/v1/agent/ask-agent", json={"question": "你好"})
    assert r.status_code == 401


def test_agent_runs_are_isolated_by_user(client, admin_token, db):
    """普通用户只能看到自己的运行记录（C-04），且记录带状态与终止原因。"""
    for uname in ("run_user_a", "run_user_b"):
        if not db.query(User).filter(User.username == uname).first():
            db.add(User(
                username=uname,
                password_hash=hash_password("pwd12345"),
                real_name=uname,
                role="safety",
                mine_id=1,
                status=1,
            ))
    db.commit()
    a = db.query(User).filter(User.username == "run_user_a").first()
    b = db.query(User).filter(User.username == "run_user_b").first()
    db.add(AgentRun(
        user_id=a.id, question="A 的问题", answer="A 的回答",
        tool_trace="[]", status="success", termination_reason="model_done",
    ))
    db.add(AgentRun(
        user_id=b.id, question="B 的问题", answer="B 的回答",
        tool_trace="[]", status="failed", termination_reason="timeout",
    ))
    db.commit()

    token = client.post(
        "/api/v1/auth/login",
        json={"username": "run_user_a", "password": "pwd12345"},
    ).json()["data"]["access_token"]
    r = client.get(
        "/api/v1/agent/agent-runs",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 200
    items = r.json()["data"]["list"]
    questions = [i["question"] for i in items]
    assert "A 的问题" in questions
    assert "B 的问题" not in questions
    mine = next(i for i in items if i["question"] == "A 的问题")
    assert mine["status"] == "success"
    assert mine["termination_reason"] == "model_done"
