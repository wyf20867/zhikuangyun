"""MCP 路由：标准 Streamable HTTP 协议端点 + 可视化演示/管理接口。

协议端点 `POST /api/v1/mcp` 遵循 MCP Streamable HTTP 规范：
- JSON-RPC 2.0 单条或批量请求，支持通知（202 无响应体）
- initialize 分配 `Mcp-Session-Id`，后续请求带回；DELETE 结束会话
- 响应支持 application/json 与 text/event-stream；GET 建立 SSE 通知通道
- 鉴权复用项目 JWT，工具执行仍受当前账号的角色/矿山权限约束

其余 `/mcp/*` 接口是演示辅助：用真实 MCP Client 完整握手后取工具/资源/提示词，
前端可逐帧查看 JSON-RPC 报文，而不是只看一个"成功"提示。
"""
from __future__ import annotations

import json
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.core.deps import get_current_user
from app.mcp import protocol as P
from app.mcp.client import HttpTransport, InProcessTransport, MCPClient, StdioTransport
from app.mcp.registry import MCP_TOOLS, PROMPTS, RESOURCES, RESOURCE_TEMPLATES
from app.mcp.server import MCPContext, server

router = APIRouter(prefix="/mcp", tags=["MCP 协议服务"])

SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def _ok(data: Any) -> dict:
    return {"code": 0, "message": "ok", "data": data}


def _sse_line(payload: Any) -> str:
    return "data: " + json.dumps(payload, ensure_ascii=False, default=str) + "\n\n"


async def _sse_stream(payloads: Any):
    items = payloads if isinstance(payloads, list) else [payloads]
    for item in items:
        yield _sse_line(item)


def _client_for(transport: str, user, request: Request) -> MCPClient:
    if transport == "http":
        auth = request.headers.get("authorization", "")
        token = auth[7:] if auth.lower().startswith("bearer ") else ""
        endpoint = str(request.base_url).rstrip("/") + "/api/v1/mcp"
        return MCPClient(HttpTransport(endpoint, token=token, timeout=30))
    if transport == "stdio":
        return MCPClient(StdioTransport())
    if transport == "inprocess":
        return MCPClient(InProcessTransport(user=user))
    raise HTTPException(status_code=400, detail=f"不支持的传输方式：{transport}")


# ---------------------------------------------------------------------------
# 标准 MCP Streamable HTTP 端点
# ---------------------------------------------------------------------------
@router.post("")
async def mcp_endpoint(request: Request, user=Depends(get_current_user)):
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse(
            P.error_result(None, P.PARSE_ERROR, "请求体不是合法 JSON"), status_code=400
        )

    messages = body if isinstance(body, list) else [body]
    session_id = request.headers.get("Mcp-Session-Id")
    ctx = MCPContext(
        transport="streamable-http",
        session=P.sessions.get(session_id),
        user=user,
        base_url=str(request.base_url),
    )

    responses: list[dict] = []
    new_session_id: str | None = None
    for message in messages:
        if isinstance(message, dict) and message.get("method") == "initialize":
            ctx.session = None  # initialize 必须分配新会话
        response = server.dispatch(message, ctx)
        if ctx.session is not None:
            new_session_id = ctx.session.id
        if response is not None:
            responses.append(response)

    headers: dict[str, str] = {}
    if new_session_id:
        headers["Mcp-Session-Id"] = new_session_id

    if not responses:
        # 通知类消息按规范返回 202 Accepted，无响应体
        return Response(status_code=202, headers=headers)

    accept = request.headers.get("accept", "")
    want_sse = "text/event-stream" in accept and "application/json" not in accept
    if want_sse or isinstance(body, list):
        payload = responses if isinstance(body, list) else responses[0]
        return StreamingResponse(
            _sse_stream(payload),
            media_type="text/event-stream",
            headers={**headers, **SSE_HEADERS},
        )

    payload = responses[0] if not isinstance(body, list) else responses
    return JSONResponse(payload, headers=headers)


@router.get("")
async def mcp_sse_channel(request: Request, _=Depends(get_current_user)):
    """GET 建立服务端→客户端 SSE 通知通道（本 Server 不主动推送业务消息）。"""
    session_id = request.headers.get("Mcp-Session-Id")

    async def channel():
        yield "retry: 5000\n\n"
        yield _sse_line({
            "jsonrpc": "2.0",
            "method": "notifications/message",
            "params": {
                "level": "info",
                "logger": P.SERVER_NAME,
                "data": "SSE 通知通道已建立；工具调用请使用 POST /api/v1/mcp",
            },
        })

    headers = dict(SSE_HEADERS)
    if session_id:
        headers["Mcp-Session-Id"] = session_id
    return StreamingResponse(channel(), media_type="text/event-stream", headers=headers)


@router.delete("")
async def mcp_close_session(request: Request, _=Depends(get_current_user)):
    session_id = request.headers.get("Mcp-Session-Id")
    closed = P.sessions.delete(session_id) if session_id else False
    return _ok({"closed": closed, "session_id": session_id})


# ---------------------------------------------------------------------------
# 演示 / 管理接口：全部走真实 MCP Client 握手
# ---------------------------------------------------------------------------
@router.get("/status")
def mcp_status(_=Depends(get_current_user)):
    data = server.describe("streamable-http")
    data["sessions"] = P.sessions.list()
    data["trace_frames"] = len(P.sessions.recent_trace(limit=P.TRACE_LIMIT))
    data["endpoint"] = "/api/v1/mcp"
    data["stdio_entry"] = "backend/scripts/mcp_stdio_server.py"
    return _ok(data)


@router.get("/tools")
def mcp_tools(request: Request, user=Depends(get_current_user)):
    client = _client_for("inprocess", user, request)
    try:
        client.initialize()
        tools = client.list_tools()
        return _ok({"tools": tools, "handshake": client.summary()})
    finally:
        client.close()


@router.get("/resources")
def mcp_resources(request: Request, user=Depends(get_current_user)):
    client = _client_for("inprocess", user, request)
    try:
        client.initialize()
        return _ok({
            "resources": client.list_resources(),
            "templates": client.list_resource_templates(),
            "handshake": client.summary(),
        })
    finally:
        client.close()


@router.get("/prompts")
def mcp_prompts(request: Request, user=Depends(get_current_user)):
    client = _client_for("inprocess", user, request)
    try:
        client.initialize()
        return _ok({"prompts": client.list_prompts(), "handshake": client.summary()})
    finally:
        client.close()


class InvokeIn(BaseModel):
    tool: str = Field(default="safety_summary", description="要调用的工具名")
    arguments: dict = Field(default_factory=dict, description="工具参数")
    transport: str = Field(default="inprocess", description="inprocess / http / stdio")


@router.post("/invoke")
def mcp_invoke(body: InvokeIn, request: Request, user=Depends(get_current_user)):
    """完整客户端握手：initialize → initialized → tools/list → tools/call。"""
    if body.tool not in [t["name"] for t in MCP_TOOLS]:
        raise HTTPException(status_code=400, detail=f"未知工具：{body.tool}")
    t0 = time.perf_counter()
    client = _client_for(body.transport, user, request)
    try:
        initialized = client.initialize()
        tools = client.list_tools()
        client.ping()
        result = client.call_tool(body.tool, body.arguments)
        return _ok({
            "transport": body.transport,
            "elapsed_ms": int((time.perf_counter() - t0) * 1000),
            "initialized": initialized,
            "discovered_tools": [t["name"] for t in tools],
            "result": result,
            "handshake": client.summary(),
        })
    except P.RpcError as exc:
        raise HTTPException(status_code=400, detail=f"MCP {exc.code}: {exc.message}") from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=500, detail=f"MCP 客户端握手失败：{type(exc).__name__}: {exc}"
        ) from exc
    finally:
        client.close()


class ResourceIn(BaseModel):
    uri: str


@router.post("/resources/read")
def mcp_read_resource(body: ResourceIn, request: Request, user=Depends(get_current_user)):
    client = _client_for("inprocess", user, request)
    try:
        client.initialize()
        result = client.read_resource(body.uri)
        return _ok({"uri": body.uri, "result": result, "handshake": client.summary()})
    except P.RpcError as exc:
        raise HTTPException(status_code=400, detail=f"MCP {exc.code}: {exc.message}") from exc
    finally:
        client.close()


class PromptIn(BaseModel):
    name: str
    arguments: dict = Field(default_factory=dict)


@router.post("/prompts/get")
def mcp_get_prompt(body: PromptIn, request: Request, user=Depends(get_current_user)):
    client = _client_for("inprocess", user, request)
    try:
        client.initialize()
        result = client.get_prompt(body.name, body.arguments)
        return _ok({"name": body.name, "result": result, "handshake": client.summary()})
    except P.RpcError as exc:
        raise HTTPException(status_code=400, detail=f"MCP {exc.code}: {exc.message}") from exc
    finally:
        client.close()


@router.get("/trace")
def mcp_trace(limit: int = 60, session_id: str | None = None, _=Depends(get_current_user)):
    return _ok({
        "frames": P.sessions.recent_trace(min(max(limit, 1), P.TRACE_LIMIT), session_id),
        "sessions": P.sessions.list(),
    })


@router.get("/meta")
def mcp_meta(_=Depends(get_current_user)):
    """静态清单，前端首屏不用等握手即可渲染。"""
    return _ok({
        "tools": MCP_TOOLS,
        "resources": RESOURCES,
        "templates": RESOURCE_TEMPLATES,
        "prompts": PROMPTS,
        "capabilities": P.SERVER_CAPABILITIES,
        "server": P.SERVER_INFO,
        "versions": list(P.SUPPORTED_PROTOCOL_VERSIONS),
    })
