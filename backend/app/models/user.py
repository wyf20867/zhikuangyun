"""用户表 t_user"""
from datetime import datetime
from sqlalchemy import BigInteger, String, Integer, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, BigIntPK


class User(Base):
    __tablename__ = "t_user"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True, comment="登录账号")
    password_hash: Mapped[str] = mapped_column(String(128), nullable=False, comment="密码哈希 BCrypt")
    real_name: Mapped[str | None] = mapped_column(String(50), comment="姓名")
    role: Mapped[str] = mapped_column(String(20), nullable=False, comment="角色 admin/safety/dispatcher/maintainer")
    mine_id: Mapped[int | None] = mapped_column(BigInteger, comment="所属矿山")
    phone: Mapped[str | None] = mapped_column(String(20), comment="手机号")
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="1启用 0禁用")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
