"""MCP（Model Context Protocol）能力包：协议核心 / Server / Client / 传输。

与项目三工具层的关系：
- `app/core/tools.py` 仍是唯一真实执行入口（权限、参数校验、脱敏、失败处理）
- 本包只在其外面补一层标准协议，让同一批工具可被任意 MCP 客户端发现与调用
"""
from app.mcp.server import MCPContext, MCPServer, server

__all__ = ["MCPContext", "MCPServer", "server"]
