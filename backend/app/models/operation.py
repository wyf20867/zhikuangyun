"""无人化作业任务表 t_operation_task"""
from datetime import datetime
from sqlalchemy import BigInteger, String, Integer, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, BigIntPK


class OperationTask(Base):
    __tablename__ = "t_operation_task"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    task_no: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True, comment="任务编号")
    mine_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True, comment="矿山")
    task_type: Mapped[str] = mapped_column(String(20), nullable=False, comment="无人卡车/远程采掘/无人钻机")
    equipment_no: Mapped[str | None] = mapped_column(String(50), comment="设备编号")
    route: Mapped[str | None] = mapped_column(String(100), comment="作业路线")
    shift: Mapped[str | None] = mapped_column(String(20), comment="班次")
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="0待执行 1执行中 2已完成 3已取消")
    operator_id: Mapped[int | None] = mapped_column(BigInteger, comment="调度员 t_user.id")
    start_time: Mapped[datetime | None] = mapped_column(DateTime, comment="开始时间")
    end_time: Mapped[datetime | None] = mapped_column(DateTime, comment="结束时间")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
