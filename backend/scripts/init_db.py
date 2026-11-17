"""数据库初始化与种子数据"""
from datetime import datetime, date, timedelta
from decimal import Decimal
import random
import sys
from pathlib import Path

# 脚本在 backend/scripts 下，保证能 import backend/app 包
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import Base, engine, SessionLocal
from app.config import settings
from app.core.security import hash_password
from app.models import User, Mine, SafetyMetric, PersonnelTrack, OperationTask, ProductionPlan, Device, Alert, SpecArticle, QaLog
from app.data.spec_seed import SPEC_ARTICLES


def init_db():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.query(Mine).count() == 0:
            mine = Mine(
                mine_code="M4001", mine_name="示范煤矿一号矿",
                mine_type="煤矿", annual_output=Decimal("1800000.00"),
                location="山西省大同市", license_no="C100002026001", status=0,
            )
            db.add(mine); db.commit(); db.refresh(mine)
        else:
            mine = db.query(Mine).first()

        if db.query(User).count() == 0:
            # 初始口令从环境变量读取（见 app/config.py），默认值与历史一致；
            # 公网部署务必在云托管环境变量中覆盖 ADMIN_PASSWORD 等，避免用默认口令。
            users = [
                User(username="admin", password_hash=hash_password(settings.ADMIN_PASSWORD), real_name="系统管理员", role="admin", mine_id=mine.id, phone="13800000001", status=1),
                User(username="safety", password_hash=hash_password(settings.SAFETY_PASSWORD), real_name="王建国", role="safety", mine_id=mine.id, phone="13800000002", status=1),
                User(username="dispatcher", password_hash=hash_password(settings.DISPATCHER_PASSWORD), real_name="李强", role="dispatcher", mine_id=mine.id, phone="13800000003", status=1),
                User(username="maintainer", password_hash=hash_password(settings.MAINTAINER_PASSWORD), real_name="赵工", role="maintainer", mine_id=mine.id, phone="13800000004", status=1),
            ]
            db.add_all(users); db.commit()
            db.refresh(users[1]); db.refresh(users[2])

            # 人员定位数据（按《井下定位坐标规范》在所属区域内生成坐标）
            from app.core.zones import sample_position

            zones = ["采区A", "采区B", "主巷道", "回风巷", "主溜井"]
            for i, u in enumerate(users[1:]):
                zone = zones[i % len(zones)]
                px, py, pz = sample_position(zone)
                track = PersonnelTrack(
                    worker_id=u.id, zone_code=zone,
                    pos_x=Decimal(str(px)),
                    pos_y=Decimal(str(py)),
                    pos_z=Decimal(str(pz)),
                    track_time=datetime.utcnow() - timedelta(minutes=random.randint(0, 30)),
                )
                db.add(track)
            db.commit()

        if db.query(Device).count() == 0:
            devices = [
                Device(mine_id=mine.id, device_code="DV-001", device_name="采掘机A", device_type="采掘机", health_score=Decimal("92.5"), status=0, install_date=date(2023, 5, 1)),
                Device(mine_id=mine.id, device_code="UAVT-07", device_name="无人卡车07", device_type="卡车", health_score=Decimal("88.0"), status=0, install_date=date(2024, 1, 15)),
                Device(mine_id=mine.id, device_code="DR-03", device_name="无人钻机03", device_type="钻机", health_score=Decimal("72.3"), status=1, install_date=date(2022, 11, 20)),
                Device(mine_id=mine.id, device_code="HO-01", device_name="提升机主井", device_type="提升机", health_score=Decimal("95.0"), status=0, install_date=date(2021, 3, 10)),
            ]
            db.add_all(devices); db.commit()

        if db.query(SafetyMetric).count() == 0:
            metric_types = [("瓦斯", "%"), ("一氧化碳", "ppm"), ("粉尘", "mg/m³"), ("水位", "m")]
            zones = ["采区A", "采区B", "主巷道", "回风巷"]
            for _ in range(40):
                mt, unit = random.choice(metric_types)
                m = SafetyMetric(
                    mine_id=mine.id, zone_code=random.choice(zones),
                    metric_type=mt, metric_value=Decimal(str(round(random.uniform(0.1, 1.5), 2))),
                    unit=unit, collect_time=datetime.utcnow() - timedelta(minutes=random.randint(0, 600)),
                )
                db.add(m)
            db.commit()

        if db.query(OperationTask).count() == 0:
            task_types = ["transport", "excavate", "inspect"]
            for i in range(5):
                t = OperationTask(
                    task_no=f"OP20260929{i+1:04d}", mine_id=mine.id,
                    task_type=random.choice(task_types),
                    equipment_no="UAVT-07" if i % 2 == 0 else "DV-001",
                    route=random.choice(["采区A-主溜井", "采区B-主井", "回风巷-主巷道"]),
                    shift=random.choice(["morning", "evening", "night"]),
                    status=random.choice([0, 1, 2]),
                    start_time=datetime.utcnow() - timedelta(hours=i),
                )
                db.add(t)
            db.commit()

        if db.query(ProductionPlan).count() == 0:
            for d in range(7):
                plan = ProductionPlan(
                    mine_id=mine.id, plan_date=date.today() - timedelta(days=d),
                    plan_output=Decimal(str(round(random.uniform(4500, 6000), 2))),
                    actual_output=Decimal(str(round(random.uniform(4000, 5800), 2))),
                    shift=random.choice(["morning", "evening", "night"]),
                    status=2 if d > 0 else 1,
                )
                db.add(plan)
            db.commit()

        if db.query(Alert).count() == 0:
            alert_types = [("瓦斯超限", 3), ("人员越界", 2), ("设备异常", 2), ("粉尘超限", 1)]
            for i in range(8):
                at, lv = random.choice(alert_types)
                zone = random.choice(["采区A", "采区B", "回风巷"])
                a = Alert(
                    mine_id=mine.id, alert_type=at, level=lv, zone_code=zone,
                    content=f"{at} - {zone} 触发",
                    status=random.choice([0, 0, 1]),
                    alert_time=datetime.utcnow() - timedelta(hours=random.randint(1, 72)),
                )
                db.add(a)
            db.commit()

        if db.query(SpecArticle).count() == 0:
            db.add_all([SpecArticle(**item) for item in SPEC_ARTICLES])
            db.commit()

        print("[init_db] 种子数据初始化完成")
    finally:
        db.close()


if __name__ == "__main__":
    init_db()
