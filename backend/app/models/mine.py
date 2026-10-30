"""矿山信息表 t_mine"""
from datetime import datetime
from decimal import Decimal
from sqlalchemy import BigInteger, String, Integer, DateTime, DECIMAL, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, BigIntPK


class Mine(Base):
    __tablename__ = "t_mine"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    mine_code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, comment="矿山编码")
    mine_name: Mapped[str] = mapped_column(String(100), nullable=False, comment="矿山名称")
    mine_type: Mapped[str] = mapped_column(String(20), nullable=False, comment="煤矿/金属矿/非金属矿")
    annual_output: Mapped[Decimal | None] = mapped_column(DECIMAL(14, 2), comment="年设计产能")
    location: Mapped[str | None] = mapped_column(String(100), comment="矿山位置")
    license_no: Mapped[str | None] = mapped_column(String(50), comment="采矿许可证号")
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="0生产 1停产 2技改")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
