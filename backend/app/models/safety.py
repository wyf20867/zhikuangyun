"""安全环境指标表 t_safety_metric"""
from datetime import datetime
from decimal import Decimal
from sqlalchemy import BigInteger, String, DateTime, DECIMAL, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, BigIntPK


class SafetyMetric(Base):
    __tablename__ = "t_safety_metric"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    mine_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True, comment="矿山")
    zone_code: Mapped[str] = mapped_column(String(50), nullable=False, comment="监测区域")
    metric_type: Mapped[str] = mapped_column(String(20), nullable=False, comment="瓦斯/一氧化碳/粉尘/水位")
    metric_value: Mapped[Decimal] = mapped_column(DECIMAL(10, 2), nullable=False, comment="指标值")
    unit: Mapped[str | None] = mapped_column(String(10), comment="单位")
    collect_time: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="采集时间")
    # 数据来源：manual=页面/接口人工录入，auto=每日自动刷新生成。
    # 列表用于区分展示；清理按采集时间删最旧，同刻才优先删 auto。
    source: Mapped[str] = mapped_column(
        String(16), nullable=False, default="manual", server_default=text("'manual'"),
        comment="数据来源 manual/auto",
    )
    create_time: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
