"""MCP Client：完整握手 + 工具发现 + 工具调用，支持三种真实传输。

- HttpTransport：走标准 Streamable HTTP（POST JSON-RPC、Mcp-Session-Id、Bearer 鉴权）
- StdioTransport：拉起独立进程，按行交换 JSON-RPC（外部 MCP 客户端同款方式）
- InProcessTransport：同一进程内走完整协议报文，供 Agent 主链路低延迟复用

无论哪种传输，客户端都严格执行 initialize → notifications/initialized →
tools/list → tools/call，不做「跳过握手直接调函数」的假 MCP。
"""
from __future__ import annotations

import itertools
import json
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from app.mcp import protocol as P
from app.mcp.server import MCPContext, server

CLIENT_INFO = {"name": "zhikuangyun-mcp-client", "version": "1.0.0"}
CLIENT_CAPABILITIES = {"tools": {}, "resources": {}, "prompts": {}, "sampling": {}}


class Transport:
    """传输接口：send(消息, session_id) → (响应或 None, 新的 session_id)。"""

    name = "base"

    def send(self, message: dict, session_id: str | None) -> tuple[dict | None, str | None]:
        raise NotImplementedError

    def close(self) -> None:
        pass


class InProcessTransport(Transport):
    name = "inprocess"

    def __init__(self, user: Any = None):
        self.user = user

    def send(self, message: dict, session_id: str | None) -> tuple[dict | None, str | None]:
        ctx = MCPContext(
            transport=self.name,
            session=P.sessions.get(session_id),
            user=self.user,
        )
        response = server.dispatch(message, ctx)
        sid = ctx.session.id if ctx.session else session_id
        return response, sid


class HttpTransport(Transport):
    name = "streamable-http"

    def __init__(self, endpoint: str, token: str = "", timeout: int = 30):
        self.endpoint = endpoint
        self.token = token
        self.timeout = timeout

    def send(self, message: dict, session_id: str | None) -> tuple[dict | None, str | None]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if session_id:
            headers["Mcp-Session-Id"] = session_id
        req = urllib.request.Request(
            self.endpoint,
            data=json.dumps(message, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                sid = resp.headers.get("Mcp-Session-Id") or session_id
                if resp.status == 202 or "id" not in message:
                    return None, sid
                body = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            try:
                return json.loads(body), session_id
            except json.JSONDecodeError:
                return P.error_result(message.get("id"), P.INTERNAL_ERROR, f"HTTP {exc.code}: {body[:200]}"), session_id

        payload = _parse_body(body)
        if isinstance(payload, dict) and "result" in payload:
            result = payload.get("result") or {}
            sid = (result.get("_meta") or {}).get("sessionId") or sid
        return payload, sid


class StdioTransport(Transport):
    name = "stdio"

    def __init__(self, script: str | None = None, python: str | None = None):
        root = Path(__file__).resolve().parents[2]
        self.script = script or str(root / "scripts" / "mcp_stdio_server.py")
        self.proc = subprocess.Popen(
            [python or sys.executable, self.script],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            bufsize=1,
            cwd=str(root),
        )

    def send(self, message: dict, session_id: str | None) -> tuple[dict | None, str | None]:
        if not self.proc.stdin or not self.proc.stdout:
            raise RuntimeError("stdio 子进程已关闭")
        self.proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()
        if "id" not in message:
            return None, session_id
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("MCP stdio 子进程提前退出")
        response = json.loads(line)
        result = response.get("result") or {}
        sid = (result.get("_meta") or {}).get("sessionId") or session_id
        return response, sid

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def _parse_body(body: str) -> Any:
    """兼容 application/json 与 text/event-stream 两种 Streamable HTTP 响应。"""
    text = body.strip()
    if not text:
        return None
    if text.startswith("{"):
        return json.loads(text)
    frames = []
    for line in text.splitlines():
        if line.startswith("data:"):
            raw = line[5:].strip()
            if raw and raw != "[DONE]":
                try:
                    frames.append(json.loads(raw))
                except json.JSONDecodeError:
                    continue
    return frames[-1] if frames else None


class MCPClient:
    """最小但完整的 MCP 客户端，保留每一帧报文供前端展示握手过程。"""

    _ids = itertools.count(1)

    def __init__(self, transport: Transport, protocol_version: str = P.DEFAULT_PROTOCOL_VERSION):
        self.transport = transport
        self.protocol_version = protocol_version
        self.session_id: str | None = None
        self.server_info: dict = {}
        self.capabilities: dict = {}
        self.instructions: str = ""
        self.frames: list[dict] = []

    def _next_id(self) -> int:
        return next(self._ids)

    def request(self, method: str, params: dict | None = None) -> Any:
        message = {"jsonrpc": "2.0", "id": self._next_id(), "method": method, "params": params or {}}
        self.frames.append({"direction": "request", "method": method, "message": message})
        response, sid = self.transport.send(message, self.session_id)
        self.session_id = sid or self.session_id
        if response is not None:
            self.frames.append({"direction": "response", "method": method, "message": response})
            if "error" in response:
                err = response["error"]
                raise P.RpcError(err.get("code", P.INTERNAL_ERROR), err.get("message", "MCP 错误"), err.get("data"))
            return response.get("result")
        return None

    def notify(self, method: str, params: dict | None = None) -> None:
        message = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        self.frames.append({"direction": "notification", "method": method, "message": message})
        _, sid = self.transport.send(message, self.session_id)
        self.session_id = sid or self.session_id

    def initialize(self) -> dict:
        result = self.request("initialize", {
            "protocolVersion": self.protocol_version,
            "capabilities": CLIENT_CAPABILITIES,
            "clientInfo": CLIENT_INFO,
        })
        self.protocol_version = result.get("protocolVersion") or self.protocol_version
        self.capabilities = result.get("capabilities") or {}
        self.server_info = result.get("serverInfo") or {}
        self.instructions = result.get("instructions") or ""
        if not self.session_id:
            self.session_id = ((result.get("_meta") or {}).get("sessionId"))
        self.notify("notifications/initialized")
        return result

    def ping(self) -> Any:
        return self.request("ping")

    def list_tools(self) -> list[dict]:
        return (self.request("tools/list") or {}).get("tools", [])

    def call_tool(self, name: str, arguments: dict | None = None) -> dict:
        return self.request("tools/call", {"name": name, "arguments": arguments or {}}) or {}

    def list_resources(self) -> list[dict]:
        return (self.request("resources/list") or {}).get("resources", [])

    def list_resource_templates(self) -> list[dict]:
        return (self.request("resources/templates/list") or {}).get("resourceTemplates", [])

    def read_resource(self, uri: str) -> dict:
        return self.request("resources/read", {"uri": uri}) or {}

    def list_prompts(self) -> list[dict]:
        return (self.request("prompts/list") or {}).get("prompts", [])

    def get_prompt(self, name: str, arguments: dict) -> dict:
        return self.request("prompts/get", {"name": name, "arguments": arguments}) or {}

    def set_level(self, level: str) -> Any:
        return self.request("logging/setLevel", {"level": level})

    def complete(self, ref: dict, argument: dict) -> dict:
        return self.request("completion/complete", {"ref": ref, "argument": argument}) or {}

    def close(self) -> None:
        self.transport.close()

    def summary(self) -> dict:
        return {
            "transport": self.transport.name,
            "session_id": self.session_id,
            "protocol_version": self.protocol_version,
            "server": self.server_info,
            "capabilities": self.capabilities,
            "frames": self.frames,
        }
