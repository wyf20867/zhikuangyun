"""刷新过期数据：把人员定位时间更新到当前，确保看板井下人数有数据"""
from datetime import datetime, timedelta
from decimal import Decimal
import random
import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import SessionLocal
from app.models import PersonnelTrack, User, SafetyMetric, ProductionPlan

db = SessionLocal()
try:
    # 1. 更新所有人员定位记录的时间为最近 30 分钟内
    tracks = db.query(PersonnelTrack).all()
    if tracks:
        zones = ["采区A", "采区B", "主巷道", "回风巷", "主溜井"]
        for i, t in enumerate(tracks):
            t.track_time = datetime.utcnow() - timedelta(minutes=random.randint(0, 30))
            t.zone_code = zones[i % len(zones)]
            t.pos_x = Decimal(str(round(random.uniform(100, 400), 2)))
            t.pos_y = Decimal(str(round(random.uniform(50, 200), 2)))
            t.pos_z = Decimal(str(round(random.uniform(-700, -300), 2)))
        print(f"已刷新 {len(tracks)} 条人员定位记录时间到当前")

    # 2. 补充最新安全指标数据（确保曲线有最近的数据点）
    users = db.query(User).filter(User.role != "admin").all()
    mine_id = 1
    metric_types = [("瓦斯", "%"), ("一氧化碳", "ppm"), ("粉尘", "mg/m³"), ("水位", "m")]
    zones_s = ["采区A", "采区B", "主巷道", "回风巷"]
    added = 0
    for _ in range(20):
        mt, unit = random.choice(metric_types)
        m = SafetyMetric(
            mine_id=mine_id, zone_code=random.choice(zones_s),
            metric_type=mt,
            metric_value=Decimal(str(round(random.uniform(0.1, 1.2), 2))),
            unit=unit,
            collect_time=datetime.utcnow() - timedelta(minutes=random.randint(0, 120)),
        )
        db.add(m)
        added += 1
    print(f"已补充 {added} 条最新安全指标数据")

    # 3. 把产量计划日期平移到最近 7 天，保证看板/生产调度趋势图有数据
    plans = db.query(ProductionPlan).order_by(ProductionPlan.plan_date).all()
    if plans:
        today = datetime.utcnow().date()
        start = today - timedelta(days=len(plans) - 1)
        for i, p in enumerate(plans):
            p.plan_date = start + timedelta(days=i)
            p.status = 2 if p.plan_date < today else 1
        print(f"已平移 {len(plans)} 条产量计划日期到最近 {len(plans)} 天")

    db.commit()
    print("数据刷新完成")
finally:
    db.close()
