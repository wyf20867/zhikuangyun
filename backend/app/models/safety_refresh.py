"""安全监测每日刷新运行日志 t_safety_refresh_log

作用：
1. 幂等 —— 记录每天「自动刷新」是否已执行，服务重启后不会重复生成同一批数据；
2. 可观察 —— 每次生成了多少条、清理了多少条旧记录、清理后总数是多少都能回看；
3. 前端状态 —— 「上次刷新 / 下次刷新」直接取自本表。
"""
from datetime import datetime

from sqlalchemy import BigInteger, Date, DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, BigIntPK


class SafetyRefreshLog(Base):
    __tablename__ = "t_safety_refresh_log"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    run_date: Mapped[datetime] = mapped_column(Date, nullable=False, index=True, comment="归属刷新日期")
    run_type: Mapped[str] = mapped_column(String(16), nullable=False, default="auto", comment="auto/manual/startup")
    created_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="本次新增记录数")
    deleted_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="本次清理旧记录数")
    total_after: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="执行后监测记录总数")
    note: Mapped[str | None] = mapped_column(String(200), comment="跳过原因或异常摘要")
    executed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), comment="执行时间")
