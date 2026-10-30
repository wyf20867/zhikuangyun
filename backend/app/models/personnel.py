"""人员定位表 t_personnel_track"""
from datetime import datetime
from decimal import Decimal
from sqlalchemy import BigInteger, String, DateTime, DECIMAL, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, BigIntPK


class PersonnelTrack(Base):
    __tablename__ = "t_personnel_track"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    worker_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True, comment="人员 t_user.id")
    zone_code: Mapped[str] = mapped_column(String(50), nullable=False, comment="所在区域")
    pos_x: Mapped[Decimal | None] = mapped_column(DECIMAL(10, 2), comment="X坐标")
    pos_y: Mapped[Decimal | None] = mapped_column(DECIMAL(10, 2), comment="Y坐标")
    pos_z: Mapped[Decimal | None] = mapped_column(DECIMAL(10, 2), comment="Z坐标(深度)")
    track_time: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="定位时间")
    create_time: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
