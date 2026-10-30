"""安全报警表 t_alert"""
from datetime import datetime
from sqlalchemy import BigInteger, String, Integer, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, BigIntPK


class Alert(Base):
    __tablename__ = "t_alert"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    mine_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True, comment="矿山")
    zone_code: Mapped[str | None] = mapped_column(String(50), comment="区域（与监测记录一致）")
    alert_type: Mapped[str] = mapped_column(String(20), nullable=False, comment="瓦斯超限/人员越界/设备异常")
    level: Mapped[int] = mapped_column(Integer, nullable=False, comment="1提示 2一般 3严重")
    content: Mapped[str | None] = mapped_column(String(255), comment="报警内容")
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="0未处理 1已处理")
    handler_id: Mapped[int | None] = mapped_column(BigInteger, comment="处理人 t_user.id")
    alert_time: Mapped[datetime | None] = mapped_column(DateTime, comment="报警时间")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
