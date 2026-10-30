"""统一响应封装与分页模型"""
from typing import Any
from pydantic import BaseModel


class ResponseBase(BaseModel):
    """统一响应格式 {"code": 0, "message": "ok", "data": {...}}"""
    code: int = 0
    message: str = "ok"
    data: Any | None = None


class PageQuery(BaseModel):
    """分页查询参数"""
    page: int = 1
    page_size: int = 20


def ok(data: Any = None, message: str = "ok") -> dict:
    return {"code": 0, "message": message, "data": data}


def fail(message: str = "error", code: int = 1, data: Any = None) -> dict:
    return {"code": code, "message": message, "data": data}


def page_result(items: list, total: int, page: int, page_size: int) -> dict:
    return ok({
        "total": total,
        "page": page,
        "page_size": page_size,
        "list": items,
    })
