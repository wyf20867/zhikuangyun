"""认证路由：登录、刷新 Token、当前用户信息"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.core.security import verify_password, create_access_token, create_refresh_token, decode_token
from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.auth import LoginRequest, RefreshRequest, TokenResponse, UserInfo
from app.schemas.common import ok, fail

router = APIRouter(prefix="/auth", tags=["认证"])


@router.post("/login")
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == body.username).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")
    if user.status != 1:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="账号已被禁用")
    access = create_access_token(user.id, {"role": user.role, "username": user.username})
    refresh = create_refresh_token(user.id)
    return ok(TokenResponse(
        access_token=access,
        refresh_token=refresh,
        username=user.username,
        real_name=user.real_name,
        role=user.role,
    ).model_dump())


@router.post("/refresh")
def refresh_token(body: RefreshRequest, db: Session = Depends(get_db)):
    payload = decode_token(body.refresh_token)
    if not payload or payload.get("type") != "refresh":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="刷新令牌无效")
    user = db.query(User).filter(User.id == int(payload["sub"])).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户不存在")
    access = create_access_token(user.id, {"role": user.role, "username": user.username})
    refresh = create_refresh_token(user.id)
    return ok(TokenResponse(
        access_token=access,
        refresh_token=refresh,
        username=user.username,
        real_name=user.real_name,
        role=user.role,
    ).model_dump())


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return ok(UserInfo.model_validate(user, from_attributes=True).model_dump())
