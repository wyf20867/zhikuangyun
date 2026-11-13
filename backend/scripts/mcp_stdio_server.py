"""独立 MCP Server（stdio 传输）：供外部 MCP 客户端直接拉起。

启动方式（在 backend 目录下）：
    ../.venv/Scripts/python.exe scripts/mcp_stdio_server.py

外部客户端配置见仓库根目录 `mcp.json.example`。
协议约束：stdout 只输出 JSON-RPC 消息（一行一条），日志一律走 stderr。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ.setdefault("SAFETY_REFRESH_ENABLED", "false")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import Base, engine  # noqa: E402
from app.mcp import protocol as P  # noqa: E402
from app.mcp.server import MCPContext, server  # noqa: E402

try:
    import app.models  # noqa: F401,E402
    Base.metadata.create_all(bind=engine)
except Exception as exc:  # noqa: BLE001
    print(f"[mcp-stdio] 建表跳过：{exc}", file=sys.stderr)


def write(message: dict) -> None:
    sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def handle(message, ctx: MCPContext):
    if isinstance(message, list):
        for part in message:
            response = server.dispatch(part, ctx)
            if response is not None:
                write(response)
        return
    response = server.dispatch(message, ctx)
    if response is not None:
        write(response)


def main() -> None:
    ctx = MCPContext(transport="stdio", user=None)
    print("[mcp-stdio] 智矿云 MCP Server 已就绪", file=sys.stderr)
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            message = json.loads(raw)
        except json.JSONDecodeError:
            write(P.error_result(None, P.PARSE_ERROR, "JSON 解析失败"))
            continue
        try:
            handle(message, ctx)
        except Exception as exc:  # noqa: BLE001
            write(P.error_result(None, P.INTERNAL_ERROR, f"MCP 内部错误：{type(exc).__name__}: {exc}"))


if __name__ == "__main__":
    main()
