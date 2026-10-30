"""认证相关 Schema"""
from pydantic import BaseModel


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    username: str
    real_name: str | None = None
    role: str


class RefreshRequest(BaseModel):
    refresh_token: str


class UserInfo(BaseModel):
    id: int
    username: str
    real_name: str | None = None
    role: str
    mine_id: int | None = None
    phone: str | None = None
    status: int
