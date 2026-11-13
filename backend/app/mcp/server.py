"""MCP Server：把项目三的工具、数据库资源与提示词模板暴露为 MCP 原语。

- 传输无关：`dispatch()` 只处理一条 JSON-RPC 2.0 消息，stdio / HTTP / 进程内共用
- 工具真实执行：不再写一套业务实现，直接调用 `app.core.tools.call_tool`，
  参数强校验、角色/矿山权限、参数脱敏、失败不虚报全部沿用项目三
- 资源只读：只暴露结构、统计与脱敏后的运行摘要，不暴露口令哈希等敏感字段
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func as sa_func

import app.models  # noqa: F401 —— 确保 Base.metadata 中已注册全部 ORM 表
from app.core.tools import call_tool
from app.database import Base, SessionLocal
from app.mcp import protocol as P
from app.mcp.registry import (
    COMPLETION_VALUES,
    MCP_TOOLS,
    MCP_TOOL_NAMES,
    PROMPTS,
    RESOURCES,
    RESOURCE_TEMPLATES,
)
from app.models import (
    AgentRun,
    AgentSetting,
    Alert,
    SafetyMetric,
    SpecArticle,
    SpecArticleVec,
    SpecChunk,
    SpecChunkVec,
    SpecDocument,
    User,
)


@dataclass
class MCPContext:
    transport: str = "inprocess"
    session: P.Session | None = None
    user: Any = None
    base_url: str = ""


class MCPServer:
    def methods(self) -> list[str]:
        return [
            "initialize", "ping",
            "tools/list", "tools/call",
            "resources/list", "resources/templates/list", "resources/read",
            "resources/subscribe", "resources/unsubscribe",
            "prompts/list", "prompts/get",
            "logging/setLevel", "completion/complete",
        ]

    def describe(self, transport: str = "") -> dict:
        return {
            "server": P.SERVER_INFO,
            "protocol_version": P.DEFAULT_PROTOCOL_VERSION,
            "supported_versions": list(P.SUPPORTED_PROTOCOL_VERSIONS),
            "capabilities": P.SERVER_CAPABILITIES,
            "instructions": P.INSTRUCTIONS,
            "methods": self.methods(),
            "transports": ["streamable-http", "stdio", "inprocess"],
            "current_transport": transport,
            "tools": len(MCP_TOOLS),
            "resources": len(RESOURCES),
            "resource_templates": len(RESOURCE_TEMPLATES),
            "prompts": len(PROMPTS),
            "sessions": len(P.sessions.list()),
        }

    # ------------------------------------------------------------------
    # JSON-RPC 分发
    # ------------------------------------------------------------------
    def dispatch(self, message: Any, ctx: MCPContext) -> dict | None:
        """处理一条消息；返回响应 dict，通知类消息返回 None（协议规定不回复）。"""
        if not P.is_valid_request(message):
            msg_id = message.get("id") if isinstance(message, dict) else None
            return P.error_result(msg_id, P.INVALID_REQUEST, "不是合法的 JSON-RPC 2.0 请求")

        method = message["method"]
        params = message.get("params") or {}
        if not isinstance(params, dict):
            params = {}
        self._record(ctx, "request", method, params)

        if P.is_notification(message):
            self._notification(method, params, ctx)
            return None

        try:
            result = self._handle(method, params, ctx)
            response = P.ok_result(message.get("id"), result)
        except P.RpcError as exc:
            response = P.error_result(message.get("id"), exc.code, exc.message, exc.data)
        except Exception as exc:  # noqa: BLE001 —— 协议层不把内部异常抛给传输层
            response = P.error_result(
                message.get("id"), P.INTERNAL_ERROR,
                f"MCP 内部错误：{type(exc).__name__}: {exc}",
            )
        self._record(ctx, "response", method, response)
        return response

    def _record(self, ctx: MCPContext, direction: str, method: str, payload: Any) -> None:
        try:
            text = json.dumps(payload, ensure_ascii=False, default=str)
        except Exception:  # noqa: BLE001
            text = str(payload)
        P.sessions.record(ctx.session, {
            "direction": direction,
            "method": method,
            "transport": ctx.transport,
            "payload": text[:2000],
        })

    def _notification(self, method: str, params: dict, ctx: MCPContext) -> None:
        if method == "notifications/initialized" and ctx.session:
            ctx.session.initialized = True
        elif method == "notifications/cancelled" and ctx.session:
            ctx.session.trace.append({"direction": "notice", "method": method, "reason": params.get("reason")})
        elif method.startswith("notifications/"):
            self._record(ctx, "notice", method, params)

    # ------------------------------------------------------------------
    # 方法与原语
    # ------------------------------------------------------------------
    def _handle(self, method: str, params: dict, ctx: MCPContext) -> dict:
        if method == "initialize":
            version = P.negotiate_version(params.get("protocolVersion"))
            session = P.sessions.create(
                version, params.get("clientInfo"), params.get("clientCapabilities")
            )
            ctx.session = session
            return {
                "protocolVersion": version,
                "capabilities": P.SERVER_CAPABILITIES,
                "serverInfo": P.SERVER_INFO,
                "instructions": P.INSTRUCTIONS,
                "_meta": {
                    "supportedVersions": list(P.SUPPORTED_PROTOCOL_VERSIONS),
                    "sessionId": session.id,
                    "transports": ["streamable-http", "stdio", "inprocess"],
                    "toolSource": "app/core/tools.py:TOOL_SCHEMAS",
                },
            }

        if method == "ping":
            return {"_meta": {"transport": ctx.transport}}

        if method == "tools/list":
            return {"tools": MCP_TOOLS, "_meta": {"count": len(MCP_TOOLS)}}

        if method == "tools/call":
            return self._call_tool(params, ctx)

        if method == "resources/list":
            return {"resources": RESOURCES, "_meta": {"count": len(RESOURCES)}}

        if method == "resources/templates/list":
            return {"resourceTemplates": RESOURCE_TEMPLATES}

        if method == "resources/read":
            uri = str(params.get("uri") or "")
            if not uri:
                raise P.RpcError(P.INVALID_PARAMS, "resources/read 缺少 uri")
            text, mime = self._read_resource(uri, ctx)
            return {"contents": [{"uri": uri, "mimeType": mime, "text": text}]}

        if method in ("resources/subscribe", "resources/unsubscribe"):
            uri = str(params.get("uri") or "")
            if ctx.session:
                if method == "resources/subscribe":
                    ctx.session.subscriptions.add(uri)
                else:
                    ctx.session.subscriptions.discard(uri)
            return {"_meta": {"uri": uri, "subscribed": uri in (ctx.session.subscriptions if ctx.session else set())}}

        if method == "prompts/list":
            return {"prompts": PROMPTS, "_meta": {"count": len(PROMPTS)}}

        if method == "prompts/get":
            return self._get_prompt(params)

        if method == "logging/setLevel":
            level = str(params.get("level") or "info")
            if ctx.session:
                ctx.session.log_level = level
            return {"_meta": {"level": level}}

        if method == "completion/complete":
            return self._complete(params)

        raise P.RpcError(P.METHOD_NOT_FOUND, f"不支持的 MCP 方法：{method}")

    # ------------------------------------------------------------------
    # 工具：真实执行，复用项目三工具层
    # ------------------------------------------------------------------
    @staticmethod
    def _actor(ctx: MCPContext):
        if ctx.user is not None:
            return ctx.user
        db = SessionLocal()
        try:
            u = db.query(User).filter(User.username == "admin", User.status == 1).first()
            if u:
                from types import SimpleNamespace
                return SimpleNamespace(
                    id=u.id, username=u.username, real_name=u.real_name,
                    role=u.role, mine_id=u.mine_id, status=u.status,
                )
        finally:
            db.close()
        from types import SimpleNamespace
        return SimpleNamespace(
            id=0, username="mcp-stdio", real_name="MCP 本地服务账号",
            role="admin", mine_id=None, status=1,
        )

    def _call_tool(self, params: dict, ctx: MCPContext) -> dict:
        name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        if name not in MCP_TOOL_NAMES:
            raise P.RpcError(
                P.INVALID_PARAMS,
                f"未知工具 {name}，可用：{', '.join(MCP_TOOL_NAMES)}",
            )
        if not isinstance(arguments, dict):
            raise P.RpcError(P.INVALID_PARAMS, "arguments 必须是 JSON 对象")

        actor = self._actor(ctx)
        db = SessionLocal()
        try:
            result = call_tool(name, arguments, actor, db)
        finally:
            db.close()

        return {
            "content": [{"type": "text", "text": result.content}],
            "isError": not result.ok,
            "structuredContent": {
                "ok": result.ok,
                "citations": result.citations,
                "error": result.error,
                "chars": len(result.content),
            },
            "_meta": {
                "actor": getattr(actor, "username", None),
                "role": getattr(actor, "role", None),
                "transport": ctx.transport,
                "source": "app.core.tools.call_tool",
            },
        }

    # ------------------------------------------------------------------
    # 资源：只读、脱敏
    # ------------------------------------------------------------------
    def _read_resource(self, uri: str, ctx: MCPContext) -> tuple[str, str]:
        actor = self._actor(ctx)
        db = SessionLocal()
        try:
            if uri == "zk://schema/tables":
                data = {
                    t.name: [{"column": c.name, "type": str(c.type)} for c in t.columns]
                    for t in Base.metadata.sorted_tables
                }
                return self._json({"tables": data, "count": len(data)})

            if uri == "zk://knowledge/stats":
                return self._json({
                    "内置规程条文": db.query(SpecArticle).count(),
                    "条文向量": db.query(SpecArticleVec).count(),
                    "上传资料": db.query(SpecDocument).count(),
                    "资料分块": db.query(SpecChunk).count(),
                    "分块向量": db.query(SpecChunkVec).count(),
                })

            if uri == "zk://agent/latest-run":
                q = db.query(AgentRun)
                if getattr(actor, "role", None) != "admin":
                    q = q.filter(AgentRun.user_id == getattr(actor, "id", 0))
                r = q.order_by(AgentRun.id.desc()).first()
                if not r:
                    return self._json({"message": "暂无运行记录"})
                try:
                    trace = json.loads(r.tool_trace or "[]")
                except json.JSONDecodeError:
                    trace = []
                return self._json({
                    "id": r.id, "question": r.question, "status": r.status,
                    "termination_reason": r.termination_reason,
                    "tool_calls": r.tool_calls, "tool_rounds": r.tool_rounds,
                    "elapsed_ms": r.elapsed_ms, "tool_trace": trace[:10],
                })

            if uri == "zk://safety/overview":
                by_level = dict(
                    db.query(Alert.level, sa_func.count(Alert.id))
                    .filter(Alert.status == 0).group_by(Alert.level).all()
                )
                return self._json({
                    "未处理报警": sum(by_level.values()),
                    "按等级": by_level,
                    "监测记录数": db.query(SafetyMetric).count(),
                    "每日自动刷新记录": db.query(SafetyMetric)
                        .filter(SafetyMetric.source == "auto").count(),
                })

            if uri == "zk://agent/settings":
                s = db.query(AgentSetting).first()
                if not s:
                    return self._json({"message": "尚未保存编排配置"})
                return self._json({
                    "agent_name": s.agent_name,
                    "temperature": s.temperature,
                    "retrieval_enabled": bool(s.retrieval_enabled),
                    "top_k": s.top_k,
                    "system_prompt_preview": (s.system_prompt or "")[:200],
                })

            if uri == "zk://mcp/capabilities":
                return self._json(self.describe(ctx.transport))

            m = re.fullmatch(r"zk://docs/(\d+)", uri)
            if m:
                doc_id = int(m.group(1))
                doc = db.query(SpecDocument).filter(SpecDocument.id == doc_id).first()
                if not doc:
                    raise P.RpcError(P.INVALID_PARAMS, f"资料 {doc_id} 不存在")
                chunks = (
                    db.query(SpecChunk).filter(SpecChunk.doc_id == doc_id)
                    .order_by(SpecChunk.chunk_index).limit(20).all()
                )
                body = "\n\n".join(f"[片段 {c.chunk_index}] {c.content}" for c in chunks)
                return f"# {doc.name}\n\n{body}"[:20000], "text/plain"

            m = re.fullmatch(r"zk://tools/([A-Za-z0-9_]+)", uri)
            if m:
                tool = next((t for t in MCP_TOOLS if t["name"] == m.group(1)), None)
                if not tool:
                    raise P.RpcError(P.INVALID_PARAMS, f"工具 {m.group(1)} 不存在")
                return self._json(tool)
        finally:
            db.close()

        raise P.RpcError(P.INVALID_PARAMS, f"未知资源 URI：{uri}")

    @staticmethod
    def _json(data: Any) -> tuple[str, str]:
        return json.dumps(data, ensure_ascii=False, indent=2, default=str), "application/json"

    # ------------------------------------------------------------------
    # 提示词模板
    # ------------------------------------------------------------------
    def _get_prompt(self, params: dict) -> dict:
        name = str(params.get("name") or "")
        args = params.get("arguments") or {}
        definition = next((p for p in PROMPTS if p["name"] == name), None)
        if not definition:
            raise P.RpcError(P.INVALID_PARAMS, f"未知提示词：{name}")
        for required in (a["name"] for a in definition["arguments"] if a.get("required")):
            if not str(args.get(required) or "").strip():
                raise P.RpcError(P.INVALID_PARAMS, f"提示词 {name} 缺少必填参数 {required}")

        text = self._render_prompt(name, args)
        return {
            "description": definition["description"],
            "messages": [{"role": "user", "content": {"type": "text", "text": text}}],
            "_meta": {"arguments": args},
        }

    @staticmethod
    def _render_prompt(name: str, a: dict) -> str:
        if name == "safety-disposal":
            return (
                f"你是矿山安全处置研判助手。当前报警类型：{a.get('alarm_type')}；"
                f"矿山：{a.get('mine') or '未指定'}。\n"
                "请按以下顺序工作：① 调用 business_query / safety_summary 查真实报警与监测指标；"
                "② 用 knowledge_search 检索对应的规程处置条款（严禁编造条号）；"
                "③ 涉及暴雨/露天作业时调用 weather_alarm_query 与 rainfall_nowcast_query；"
                "④ 综合真实数据给出撤人、停工、通风或复检建议，并标注真实引用出处。"
                "工具失败时如实说明信息不足，不得把失败说成「无报警」。"
            )
        if name == "shift-handover":
            return (
                f"生成 {a.get('date') or '本班次'} {a.get('mine')} 的交接班风险提示：\n"
                "先查未处理报警与最新监测指标，再统计产量与设备状态，最后列出"
                "「遗留风险 / 需接班人复核事项 / 建议动作」三部分。所有数字必须来自工具真实返回。"
            )
        if name == "citation-audit":
            return (
                "你是引用审查员。请逐条核对下面回答中出现的规程名称与条号是否确有检索依据，"
                "指出无依据、张冠李戴或推断过度之处，并给出「通过 / 需补证 / 不通过」结论。\n"
                f"【原始提问】{a.get('question')}\n【待核查回答】{a.get('answer')}"
            )
        return (
            "你是工具规划员。请先判断下面的问题需要哪些 MCP 工具，给出调用顺序与依赖，"
            "不要直接作答，也不要编造数据。\n"
            f"【问题】{a.get('question')}\n"
            f"【可用工具】{', '.join(MCP_TOOL_NAMES)}"
        )

    @staticmethod
    def _complete(params: dict) -> dict:
        argument = params.get("argument") or {}
        ref = params.get("ref") or {}
        name = argument.get("name") or ref.get("type") or ""
        partial = str(argument.get("value") or "").lower()
        candidates = COMPLETION_VALUES.get(name)
        if candidates is None:
            candidates = [v for group in COMPLETION_VALUES.values() for v in group]
        values = [c for c in candidates if partial in c.lower()][:20]
        return {"completion": {"values": values, "total": len(values), "hasMore": False}}


server = MCPServer()
