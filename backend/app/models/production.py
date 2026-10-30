"""产量计划表 t_production_plan"""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import BigInteger, String, Integer, Date, DateTime, DECIMAL, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, BigIntPK


class ProductionPlan(Base):
    __tablename__ = "t_production_plan"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    mine_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True, comment="矿山")
    plan_date: Mapped[date] = mapped_column(Date, nullable=False, comment="计划日期")
    plan_output: Mapped[Decimal] = mapped_column(DECIMAL(14, 2), nullable=False, comment="计划产量(吨)")
    actual_output: Mapped[Decimal] = mapped_column(DECIMAL(14, 2), default=0, comment="实际产量(历史累计，不随计划产量回溯)")
    shift: Mapped[str | None] = mapped_column(String(20), comment="班次")
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="0待执行 1执行中 2已完成")
    last_settle_date: Mapped[date | None] = mapped_column(Date, comment="进度最近结算日（每天按当时计划产量的10%累加）")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
