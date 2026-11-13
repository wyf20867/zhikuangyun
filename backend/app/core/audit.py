"""自动审计日志：统一拦截写操作，记录「谁在什么时候干了什么事」。

设计要点：
- 纯 ASGI 中间件，不改任何业务路由，以后新增接口也会自动被记录；
- 请求体/响应体只采集前 8KB 用于摘要，且原样重放给下游，不影响文档上传等大请求；
- 日志用独立会话在线程池里写入，失败静默，绝不影响业务响应；
- 密码、api_key、token 等敏感字段脱敏后才入库；
- 失败请求（4xx/5xx）同样留痕，弥补按接口手写日志时异常路径漏记的问题。
"""
from __future__ import annotations

import json
import logging
import re
import time
import uuid
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers

from app.core.security import decode_token
from app.database import SessionLocal
from app.models.operation_log import OperationLog
from app.models.user import User

logger = logging.getLogger("zk.audit")

MAX_CAPTURE = 8192       # 请求/响应体最多采集 8KB
DETAIL_LIMIT = 1200      # 入库详情最多 1200 字符
ERROR_LIMIT = 500

SENSITIVE_KEYS = (
    "password", "passwd", "pwd", "api_key", "apikey", "secret",
    "token", "authorization", "access_key", "private_key",
)

MODULE_NAMES = {
    "auth": "认证", "safety": "安全监测", "personnel": "人员定位",
    "operations": "无人化作业", "production": "生产调度",
    "devices": "设备运维", "dashboard": "运营看板",
    "system": "系统管理", "model-service": "模型服务", "logs": "操作日志",
}

ACTION_LABELS = {
    "login": "登录系统", "logout": "退出登录",
    "create": "新增", "update": "修改", "delete": "删除",
    "checkin": "人员打卡", "handle": "处理告警", "reindex": "重建索引",
    "import": "导入数据", "set_default": "设置默认", "test": "连接测试",
    "rerun": "重跑评测", "review": "人工评价", "eval_run": "运行评测",
    "eval_step": "单题评测", "upload_doc": "上传文档", "update_doc": "更新文档",
    "delete_doc": "删除文档", "ask_online": "在线问答", "ask_agent": "Agent 问答",
    "ask_hybrid": "混合问答", "ask": "智能问答", "search": "规范检索",
    "update_status": "更新状态", "report": "数据上报", "report_metrics": "指标上报",
}

# 刷新令牌属高频无业务含义的写请求，不记录
SKIP_PATHS = {"/api/v1/auth/refresh"}


class AuditLogMiddleware:
    """自动为所有 /api/v1 下的写操作生成一条操作日志。"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "GET").upper()
        path = scope.get("path", "")
        if not _should_log(method, path):
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        trace_id = headers.get("x-trace-id") or uuid.uuid4().hex[:16]
        body_chunks: list[bytes] = []
        resp_chunks: list[bytes] = []
        captured_body = 0
        captured_resp = 0
        status_code = 200

        async def wrapped_receive():
            nonlocal captured_body
            message = await receive()
            if message["type"] == "http.request" and captured_body < MAX_CAPTURE:
                chunk = message.get("body", b"") or b""
                take = min(len(chunk), MAX_CAPTURE - captured_body)
                if take:
                    body_chunks.append(chunk[:take])
                    captured_body += take
            return message

        async def wrapped_send(message):
            nonlocal status_code, captured_resp
            if message["type"] == "http.response.start":
                status_code = message.get("status", 200)
            elif message["type"] == "http.response.body" and captured_resp < MAX_CAPTURE:
                chunk = message.get("body", b"") or b""
                take = min(len(chunk), MAX_CAPTURE - captured_resp)
                if take:
                    resp_chunks.append(chunk[:take])
                    captured_resp += take
            await send(message)

        started = time.perf_counter()
        try:
            await self.app(scope, wrapped_receive, wrapped_send)
        finally:
            latency_ms = int((time.perf_counter() - started) * 1000)
            try:
                await run_in_threadpool(
                    _persist,
                    scope, headers, method, path, trace_id,
                    b"".join(body_chunks), b"".join(resp_chunks),
                    status_code, latency_ms,
                )
            except Exception:  # noqa: BLE001
                logger.exception("写入操作日志失败 path=%s", path)


def _should_log(method: str, path: str) -> bool:
    # 查询类请求量大且不属于「干了什么事」，只记录写操作
    if method in ("GET", "HEAD", "OPTIONS", "TRACE"):
        return False
    if not path.startswith("/api/v1") or path.startswith("/api/v1/logs"):
        return False
    # MCP 协议端点与演示接口全是只读（6 个工具只读、资源只读），
    # 且每次 tools/call 都是一次 POST，不应把协议帧记进「写操作」日志
    if path.startswith("/api/v1/mcp"):
        return False
    return path not in SKIP_PATHS


def _persist(scope, headers, method, path, trace_id, raw_body, raw_resp, status_code, latency_ms) -> None:
    db = SessionLocal()
    try:
        body = _parse_json_body(headers, raw_body)
        query = _parse_query(scope)
        resp = _parse_response(raw_resp)

        user_id, username, real_name, role = _identity(headers, body, resp)
        if username and (user_id is None or real_name is None):
            row = db.query(User).filter(User.username == username).first()
            if row:
                user_id = user_id or row.id
                real_name = real_name or row.real_name
                role = role or row.role

        action, module, target, description = _describe(method, path, body, query)
        result = "success" if 200 <= status_code < 400 else "fail"
        error = _error_text(resp, status_code) if result == "fail" else None

        db.add(OperationLog(
            created_at=datetime.now(),
            user_id=user_id,
            username=username,
            real_name=real_name,
            role=role,
            ip=_client_ip(headers, scope),
            action=action,
            description=description,
            module=module,
            target=target,
            detail=_detail_text(headers, query, body),
            method=method,
            path=path[:200],
            status_code=status_code,
            result=result,
            error=error,
            latency_ms=latency_ms,
            trace_id=trace_id,
        ))
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
        logger.exception("写入操作日志失败 path=%s", path)
    finally:
        db.close()


def _parse_json_body(headers, raw: bytes) -> dict:
    content_type = headers.get("content-type", "")
    if "application/json" not in content_type or not raw:
        return {}
    try:
        value = json.loads(raw.decode("utf-8", "ignore"))
        return value if isinstance(value, dict) else {"value": value}
    except (ValueError, UnicodeDecodeError):
        return {}


def _parse_query(scope) -> dict:
    raw = scope.get("query_string", b"")
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "ignore")
    return {k: v[0] for k, v in parse_qs(raw).items() if v}


def _parse_response(raw: bytes) -> dict:
    if not raw:
        return {}
    try:
        value = json.loads(raw.decode("utf-8", "ignore"))
        return value if isinstance(value, dict) else {}
    except (ValueError, UnicodeDecodeError):
        return {}


def _identity(headers, body: dict, resp: dict) -> tuple[int | None, str | None, str | None, str | None]:
    auth = headers.get("authorization", "")
    token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    payload = decode_token(token) if token else None
    if payload and payload.get("type") == "access" and payload.get("sub"):
        try:
            user_id = int(payload["sub"])
        except (TypeError, ValueError):
            user_id = None
        return user_id, payload.get("username"), None, payload.get("role")

    # 登录等无 token 的场景：从请求体取账号，从响应体取姓名/角色
    data = resp.get("data") if isinstance(resp.get("data"), dict) else {}
    username = body.get("username") or data.get("username")
    return None, username or "匿名", data.get("real_name"), data.get("role")


def _client_ip(headers, scope) -> str | None:
    forwarded = headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    client = scope.get("client")
    return str(client[0])[:64] if client else None


def _sanitize(value: Any, depth: int = 0) -> Any:
    if depth > 6:
        return "…"
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            name = str(key)
            result[name] = "***" if any(s in name.lower() for s in SENSITIVE_KEYS) else _sanitize(item, depth + 1)
        return result
    if isinstance(value, list):
        return [_sanitize(item, depth + 1) for item in value[:20]]
    if isinstance(value, str) and len(value) > 300:
        return value[:300] + "…"
    return value


def _detail_text(headers, query: dict, body: dict) -> str | None:
    payload: dict = {}
    if query:
        payload["params"] = _sanitize(query)
    if body:
        payload["body"] = _sanitize(body)
    if not payload and ("multipart" in headers.get("content-type", "") or "x-www-form-urlencoded" in headers.get("content-type", "")):
        payload = {"form": "表单/文件上传（内容不入库）"}
    if not payload:
        return None
    return json.dumps(payload, ensure_ascii=False, default=str)[:DETAIL_LIMIT]


def _error_text(resp: dict, status_code: int) -> str:
    detail = resp.get("detail") or resp.get("message") or ""
    if isinstance(detail, (dict, list)):
        detail = json.dumps(detail, ensure_ascii=False, default=str)
    return (str(detail)[:ERROR_LIMIT] or f"HTTP {status_code}")


def _module(path: str) -> str:
    parts = [p for p in path.split("/") if p]
    seg = parts[2] if len(parts) > 2 else ""
    rest = "/".join(parts[3:])
    if seg == "agent":
        if rest.startswith("eval"):
            return "问答评估"
        if rest.startswith("documents"):
            return "知识库文档"
        if rest.startswith("articles"):
            return "规范条文"
        if rest.startswith("history"):
            return "问答历史"
        return "智能问答"
    return MODULE_NAMES.get(seg, seg or "其他")


def _special_action(path: str, method: str) -> tuple[str, str] | None:
    p = path.rstrip("/")
    if p.endswith("/auth/login"):
        return "login", "登录系统"
    if p.endswith("/auth/logout"):
        return "logout", "退出登录"
    if p.endswith("/checkin"):
        return "checkin", "人员定位打卡"
    if p.endswith("/handle"):
        return "handle", "处理安全告警"
    if p.endswith("/reindex"):
        return "reindex", "重建向量索引"
    if p.endswith("/import"):
        return "import", "导入数据"
    if p.endswith("/default"):
        return "set_default", "设置默认模型服务"
    if p.endswith("/test"):
        return "test", "测试模型连接"
    if p.endswith("/rerun"):
        return "rerun", "重跑评测"
    if p.endswith("/review"):
        return "review", "提交人工评价"
    if p.endswith("/eval/run"):
        return "eval_run", "运行 RAG 评测"
    if p.endswith("/eval/step"):
        return "eval_step", "执行单题评测"
    if "/documents" in p:
        if method == "POST":
            return "upload_doc", "上传知识库文档"
        if method in ("PUT", "PATCH"):
            return "update_doc", "更新知识库文档"
        if method == "DELETE":
            return "delete_doc", "删除知识库文档"
    if p.endswith("/ask-online"):
        return "ask_online", "发起在线问答"
    if p.endswith("/ask-agent"):
        return "ask_agent", "发起 Agent 问答"
    if p.endswith("/ask-hybrid"):
        return "ask_hybrid", "发起混合检索问答"
    if p.endswith("/ask"):
        return "ask", "发起智能问答"
    if p.endswith("/search"):
        return "search", "检索施工规范"
    if p.endswith("/status"):
        return "update_status", "更新作业任务状态"
    if p.endswith("/report"):
        return "report", "上报安全监测数据"
    if p.endswith("/metrics") and method == "POST":
        return "report_metrics", "上报设备指标"
    return None


def _target(path: str, body: dict, query: dict) -> str | None:
    matched = re.search(r"/(\d+)(?=/|$)", path)
    if matched:
        return f"#{matched.group(1)}"
    source = {**body, **query}
    for key in (
        "username", "name", "title", "mine_name", "spec_name", "task_no",
        "plan_no", "device_name", "worker_name", "model", "vendor", "question",
    ):
        value = source.get(key)
        if isinstance(value, (str, int, float)) and str(value).strip():
            return str(value)[:60]
    return None


def _describe(method: str, path: str, body: dict, query: dict) -> tuple[str, str, str | None, str]:
    module = _module(path)
    target = _target(path, body, query)
    suffix = f"（{target}）" if target else ""
    special = _special_action(path, method)
    if special:
        action, phrase = special
    else:
        action = {"POST": "create", "PUT": "update", "PATCH": "update", "DELETE": "delete"}.get(method, method.lower())
        phrase = {"POST": "新增了", "PUT": "修改了", "PATCH": "修改了", "DELETE": "删除了"}.get(method, "操作了") + f" {module}"
    return action, module, target, (phrase + suffix)[:255]
