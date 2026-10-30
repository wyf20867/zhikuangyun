"""系统管理路由：用户管理、矿山管理"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc, or_

from app.database import get_db
from app.core.deps import get_current_user, require_roles, require_roles
from app.core.security import hash_password
from app.models.user import User
from app.models.mine import Mine
from app.schemas.common import ok, page_result

router = APIRouter(prefix="/system", tags=["系统管理"])

_guard = require_roles("admin")


# ============ 矿山管理 ============
@router.get("/mines")
def list_mines(
    page: int = 1,
    page_size: int = 20,
    db: Session = Depends(get_db),
    _=Depends(_guard),
):
    q = db.query(Mine)
    total = q.count()
    # ID 为自增主键，固定按 ID 升序（1→N）
    rows = q.order_by(Mine.id).offset((page - 1) * page_size).limit(page_size).all()
    items = [
        {
            "id": m.id, "mine_code": m.mine_code, "mine_name": m.mine_name,
            "mine_type": m.mine_type,
            "annual_output": float(m.annual_output) if m.annual_output else None,
            "location": m.location, "license_no": m.license_no, "status": m.status,
        }
        for m in rows
    ]
    return page_result(items, total, page, page_size)


@router.post("/mines")
def create_mine(
    payload: dict,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    mine = Mine(
        mine_code=payload["mine_code"], mine_name=payload["mine_name"],
        mine_type=payload["mine_type"], annual_output=payload.get("annual_output"),
        location=payload.get("location"), license_no=payload.get("license_no"),
        status=payload.get("status", 0),
    )
    db.add(mine)
    db.commit()
    db.refresh(mine)
    return ok({"id": mine.id})


@router.put("/mines/{mine_id}")
def update_mine(mine_id: int, payload: dict, db: Session = Depends(get_db), _=Depends(require_roles("admin"))):
    mine = db.query(Mine).filter(Mine.id == mine_id).first()
    if not mine:
        raise HTTPException(status_code=404, detail="矿山不存在")
    for k in ["mine_name", "mine_type", "annual_output", "location", "license_no", "status"]:
        if k in payload:
            setattr(mine, k, payload[k])
    db.commit()
    return ok({"id": mine.id})


@router.delete("/mines/{mine_id}")
def delete_mine(mine_id: int, db: Session = Depends(get_db), _=Depends(require_roles("admin"))):
    mine = db.query(Mine).filter(Mine.id == mine_id).first()
    if not mine:
        raise HTTPException(status_code=404, detail="矿山不存在")
    db.delete(mine)
    db.commit()
    return ok({"id": mine_id})


# ============ 用户管理 ============
@router.get("/users")
def list_users(
    page: int = 1,
    page_size: int = 20,
    role: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(_guard),
):
    # 管理员可见范围：自己 + 全部非管理员账号（其他管理员互不可见）
    q = db.query(User).filter(or_(User.id == user.id, User.role != "admin"))
    total = q.count()
    # ID 为自增主键，固定按 ID 升序（1→N）
    rows = q.order_by(User.id).offset((page - 1) * page_size).limit(page_size).all()
    items = [
        {
            "id": u.id, "username": u.username, "real_name": u.real_name,
            "role": u.role, "mine_id": u.mine_id, "phone": u.phone, "status": u.status,
            "created_at": u.created_at.strftime("%Y-%m-%d %H:%M:%S") if u.created_at else None,
        }
        for u in rows
    ]
    return page_result(items, total, page, page_size)


@router.post("/users")
def create_user(payload: dict, db: Session = Depends(get_db), _=Depends(require_roles("admin"))):
    if db.query(User).filter(User.username == payload["username"]).first():
        raise HTTPException(status_code=400, detail="用户名已存在")
    user = User(
        username=payload["username"],
        password_hash=hash_password(payload.get("password", "123456")),
        real_name=payload.get("real_name"),
        role=payload.get("role", "safety"),
        mine_id=payload.get("mine_id"),
        phone=payload.get("phone"),
        status=payload.get("status", 1),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return ok({"id": user.id})


@router.put("/users/{user_id}")
def update_user(user_id: int, payload: dict, db: Session = Depends(get_db), _=Depends(require_roles("admin"))):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")
    for k in ["real_name", "role", "mine_id", "phone", "status"]:
        if k in payload:
            setattr(user, k, payload[k])
    if payload.get("password"):
        user.password_hash = hash_password(payload["password"])
    db.commit()
    return ok({"id": user.id})


@router.delete("/users/{user_id}")
def delete_user(user_id: int, db: Session = Depends(get_db), _=Depends(require_roles("admin"))):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")
    db.delete(user)
    db.commit()
    return ok({"id": user_id})
