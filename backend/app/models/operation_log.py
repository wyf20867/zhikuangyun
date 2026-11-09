"""系统操作日志 t_operation_log：自动记录「谁在什么时候干了什么事」"""
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, BigIntPK


class OperationLog(Base):
    __tablename__ = "t_operation_log"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    # 什么时候
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.now, server_default=func.now(), index=True, comment="操作时间"
    )
    # 谁（快照，用户被删除/改名后日志仍可读）
    user_id: Mapped[int | None] = mapped_column(Integer, index=True, comment="操作人 ID")
    username: Mapped[str | None] = mapped_column(String(50), index=True, comment="登录账号")
    real_name: Mapped[str | None] = mapped_column(String(50), comment="姓名")
    role: Mapped[str | None] = mapped_column(String(20), comment="角色快照")
    ip: Mapped[str | None] = mapped_column(String(64), comment="来源 IP")
    # 干了什么事
    action: Mapped[str] = mapped_column(String(50), nullable=False, index=True, comment="动作码")
    description: Mapped[str] = mapped_column(String(255), nullable=False, comment="自动生成的中文描述")
    module: Mapped[str] = mapped_column(String(50), nullable=False, comment="业务模块")
    target: Mapped[str | None] = mapped_column(String(150), comment="操作对象")
    detail: Mapped[str | None] = mapped_column(Text, comment="请求参数（脱敏、截断）")
    # 上下文与结果
    method: Mapped[str] = mapped_column(String(10), nullable=False, comment="HTTP 方法")
    path: Mapped[str] = mapped_column(String(200), nullable=False, comment="接口路径")
    status_code: Mapped[int] = mapped_column(Integer, nullable=False, default=200, comment="响应状态码")
    result: Mapped[str] = mapped_column(String(10), nullable=False, index=True, comment="success / fail")
    error: Mapped[str | None] = mapped_column(String(500), comment="失败原因")
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="耗时毫秒")
    trace_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True, comment="请求链路 ID")
