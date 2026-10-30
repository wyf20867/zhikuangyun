"""设备台账表 t_device"""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import BigInteger, String, Integer, Date, DateTime, DECIMAL, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, BigIntPK


class Device(Base):
    __tablename__ = "t_device"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    mine_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True, comment="矿山")
    device_code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, comment="设备编码")
    device_name: Mapped[str] = mapped_column(String(100), nullable=False, comment="设备名称")
    device_type: Mapped[str] = mapped_column(String(20), nullable=False, comment="采掘机/卡车/钻机/提升机")
    health_score: Mapped[Decimal | None] = mapped_column(DECIMAL(6, 2), comment="健康度评分")
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="0正常 1告警 2停机")
    install_date: Mapped[date | None] = mapped_column(Date, comment="投运日期")
    health_date: Mapped[date | None] = mapped_column(Date, comment="健康度最近结算日（每天衰减的基准日）")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
