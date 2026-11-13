"""MCP 协议层测试：生命周期、三种原语、错误码、会话与客户端握手。

全程真实执行（不 mock 工具）：tools/call 走项目三 call_tool，资源读真实测试库，
stdio 传输真的拉起独立进程，证明这不是"贴了个 MCP 名字"的空壳。
"""
import json

import pytest

from app.mcp import protocol as P
from app.mcp.client import InProcessTransport, MCPClient, StdioTransport

ENDPOINT = "/api/v1/mcp"


def rpc(client, headers, method, params=None, session_id=None, msg_id=1):
    h = dict(headers)
    if session_id:
        h["Mcp-Session-Id"] = session_id
    body = {"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params or {}}
    return client.post(ENDPOINT, json=body, headers=h)


def handshake(client, headers):
    r = rpc(client, headers, "initialize", {
        "protocolVersion": P.DEFAULT_PROTOCOL_VERSION,
        "capabilities": {"tools": {}},
        "clientInfo": {"name": "pytest-client", "version": "1.0.0"},
    })
    assert r.status_code == 200, r.text
    sid = r.headers.get("Mcp-Session-Id")
    assert sid, "initialize 必须分配 Mcp-Session-Id"
    return r.json()["result"], sid


# ---------------------------------------------------------------------------
# 生命周期与错误码
# ---------------------------------------------------------------------------
def test_initialize_and_capabilities(client, auth_header):
    result, sid = handshake(client, auth_header)
    assert result["protocolVersion"] in P.SUPPORTED_PROTOCOL_VERSIONS
    assert result["serverInfo"]["name"] == P.SERVER_NAME
    for key in ("tools", "resources", "prompts", "logging", "completion"):
        assert key in result["capabilities"]
    assert result["_meta"]["transports"] == ["streamable-http", "stdio", "inprocess"]

    ping = rpc(client, auth_header, "ping", session_id=sid).json()["result"]
    assert ping["_meta"]["transport"] == "streamable-http"

    notice = client.post(
        ENDPOINT,
        json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        headers={**auth_header, "Mcp-Session-Id": sid},
    )
    assert notice.status_code == 202
    assert not notice.content


def test_session_delete_and_trace(client, auth_header):
    _, sid = handshake(client, auth_header)
    r = client.get("/api/v1/mcp/trace", headers=auth_header, params={"session_id": sid})
    assert r.status_code == 200
    frames = r.json()["data"]["frames"]
    assert any(f["method"] == "initialize" for f in frames)
    closed = client.delete(ENDPOINT, headers={**auth_header, "Mcp-Session-Id": sid})
    assert closed.json()["data"]["closed"] is True


def test_unknown_method_and_bad_request(client, auth_header):
    r = rpc(client, auth_header, "no/such/method").json()
    assert r["error"]["code"] == P.METHOD_NOT_FOUND
    bad = client.post(ENDPOINT, json={"method": "ping"}, headers=auth_header)
    assert bad.json()["error"]["code"] == P.INVALID_REQUEST
    unauth = client.post(ENDPOINT, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert unauth.status_code == 401


# ---------------------------------------------------------------------------
# tools
# ---------------------------------------------------------------------------
def test_tools_list_and_call(client, auth_header):
    _, sid = handshake(client, auth_header)
    tools = rpc(client, auth_header, "tools/list", session_id=sid).json()["result"]["tools"]
    assert len(tools) == 6
    assert all("inputSchema" in t and t["annotations"]["readOnlyHint"] for t in tools)

    result = rpc(
        client, auth_header, "tools/call",
        {"name": "safety_summary", "arguments": {}}, session_id=sid,
    ).json()["result"]
    assert result["isError"] is False
    assert result["content"][0]["type"] == "text"
    assert result["content"][0]["text"]
    assert result["structuredContent"]["ok"] is True
    assert result["_meta"]["source"] == "app.core.tools.call_tool"


def test_unknown_tool_returns_invalid_params(client, auth_header):
    _, sid = handshake(client, auth_header)
    r = rpc(client, auth_header, "tools/call", {"name": "not_exist"}, session_id=sid).json()
    assert r["error"]["code"] == P.INVALID_PARAMS


# ---------------------------------------------------------------------------
# resources / prompts / logging / completion
# ---------------------------------------------------------------------------
def test_resources_and_templates(client, auth_header):
    _, sid = handshake(client, auth_header)
    listed = rpc(client, auth_header, "resources/list", session_id=sid).json()["result"]
    assert len(listed["resources"]) >= 6
    templates = rpc(client, auth_header, "resources/templates/list", session_id=sid).json()["result"]
    assert len(templates["resourceTemplates"]) == 2

    read = rpc(
        client, auth_header, "resources/read",
        {"uri": "zk://schema/tables"}, session_id=sid,
    ).json()["result"]["contents"][0]
    assert read["mimeType"] == "application/json"
    assert "t_agent_run" in read["text"]

    bad = rpc(client, auth_header, "resources/read", {"uri": "zk://unknown"}, session_id=sid).json()
    assert bad["error"]["code"] == P.INVALID_PARAMS


def test_prompts_and_missing_argument(client, auth_header):
    _, sid = handshake(client, auth_header)
    prompts = rpc(client, auth_header, "prompts/list", session_id=sid).json()["result"]["prompts"]
    assert len(prompts) == 4
    got = rpc(
        client, auth_header, "prompts/get",
        {"name": "safety-disposal", "arguments": {"alarm_type": "瓦斯超限"}}, session_id=sid,
    ).json()["result"]
    assert got["messages"][0]["content"]["type"] == "text"
    assert "瓦斯超限" in got["messages"][0]["content"]["text"]
    missing = rpc(
        client, auth_header, "prompts/get",
        {"name": "safety-disposal", "arguments": {}}, session_id=sid,
    ).json()
    assert missing["error"]["code"] == P.INVALID_PARAMS


def test_logging_and_completion_and_subscribe(client, auth_header):
    _, sid = handshake(client, auth_header)
    level = rpc(client, auth_header, "logging/setLevel", {"level": "debug"}, session_id=sid).json()
    assert level["result"]["_meta"]["level"] == "debug"
    done = rpc(
        client, auth_header, "completion/complete",
        {"ref": {"type": "ref/prompt"}, "argument": {"name": "tool_name", "value": "weather"}},
        session_id=sid,
    ).json()["result"]["completion"]
    assert "weather_query" in done["values"]
    sub = rpc(client, auth_header, "resources/subscribe", {"uri": "zk://safety/overview"}, session_id=sid)
    assert sub.json()["result"]["_meta"]["subscribed"] is True
    unsub = rpc(client, auth_header, "resources/unsubscribe", {"uri": "zk://safety/overview"}, session_id=sid)
    assert unsub.json()["result"]["_meta"]["subscribed"] is False


# ---------------------------------------------------------------------------
# 管理接口 / 客户端三种传输
# ---------------------------------------------------------------------------
def test_management_endpoints(client, auth_header):
    assert client.get("/api/v1/mcp/status", headers=auth_header).json()["data"]["tools"] == 6
    meta = client.get("/api/v1/mcp/meta", headers=auth_header).json()["data"]
    assert len(meta["prompts"]) == 4
    tools = client.get("/api/v1/mcp/tools", headers=auth_header).json()["data"]
    assert len(tools["tools"]) == 6
    assert any(f["method"] == "initialize" for f in tools["handshake"]["frames"])
    res = client.get("/api/v1/mcp/resources", headers=auth_header).json()["data"]
    assert res["resources"] and res["templates"]
    prompts = client.get("/api/v1/mcp/prompts", headers=auth_header).json()["data"]
    assert len(prompts["prompts"]) == 4


def test_invoke_full_handshake(client, auth_header):
    r = client.post("/api/v1/mcp/invoke", json={
        "tool": "safety_summary", "arguments": {}, "transport": "inprocess",
    }, headers=auth_header)
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert len(data["discovered_tools"]) == 6
    assert data["result"]["isError"] is False
    methods = [f["method"] for f in data["handshake"]["frames"]]
    for expected in ("initialize", "notifications/initialized", "tools/list", "ping", "tools/call"):
        assert expected in methods


def test_schema_conversion_roundtrip():
    from app.core.tools import TOOL_SCHEMAS
    mcp = P.openai_schemas_to_mcp(TOOL_SCHEMAS)
    back = P.mcp_tools_to_openai(mcp)
    assert [t["function"]["name"] for t in back] == [t["function"]["name"] for t in TOOL_SCHEMAS]
    assert back[0]["function"]["parameters"] == TOOL_SCHEMAS[0]["function"]["parameters"]


def test_inprocess_and_stdio_clients():
    c = MCPClient(InProcessTransport())
    try:
        assert c.initialize()["serverInfo"]["name"] == P.SERVER_NAME
        assert len(c.list_tools()) == 6
        assert c.call_tool("safety_summary", {})["isError"] is False
    finally:
        c.close()

    s = MCPClient(StdioTransport())
    try:
        assert s.initialize()["protocolVersion"] in P.SUPPORTED_PROTOCOL_VERSIONS
        assert len(s.list_tools()) == 6
    finally:
        s.close()
