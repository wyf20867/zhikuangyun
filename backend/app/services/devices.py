"""设备健康度引擎：每天 -7.2 个百分点，按 70/40 阈值自动流转状态。"""
import random
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.device import Device

# 健康度每天自然衰减（百分点）
DAILY_HEALTH_DECAY = 7.2


def apply_health(device: Device, today: date | None = None) -> None:
    """健康度引擎：自上次结算日起每天 -7.2%，并按阈值自动流转状态。

    健康度 = max(0, 当前健康度 - 经过天数 × 7.2)
    状态映射：>= 70% → 正常；<= 40% → 停机；其余 → 告警
    健康度与状态均不接受人工设置，统一由本函数维护。
    """
    today = today or date.today()
    base = device.health_date or (device.created_at.date() if device.created_at else today)
    elapsed = max(0, (today - base).days)
    score = Decimal(device.health_score or 100) - Decimal(elapsed * DAILY_HEALTH_DECAY)
    device.health_score = max(Decimal("0"), score).quantize(Decimal("0.01"))
    device.health_date = today
    s = float(device.health_score)
    device.status = 0 if s >= 70 else (2 if s <= 40 else 1)


def advance_devices(rows: list[Device], db: Session) -> None:
    """对查询结果执行健康度衰减（惰性结算），有变化才写库"""
    changed = False
    for d in rows:
        before = (d.health_score, d.status)
        apply_health(d)
        if (d.health_score, d.status) != before:
            changed = True
    if changed:
        db.commit()


# 各设备类型的关键监测指标：(名称, 单位, 额定下限, 报警上限)
METRIC_DEFS = {
    "采掘设备": [("截割电机温度", "℃", 38, 85), ("液压系统油压", "MPa", 12, 26), ("截割振动烈度", "mm/s", 1.5, 8.0)],
    "运输设备": [("主电机温度", "℃", 40, 88), ("皮带运行速度", "m/s", 1.8, 3.8), ("轴承温升", "K", 10, 58)],
    "通风设备": [("输出风量", "m³/min", 1500, 3400), ("电机温度", "℃", 42, 90), ("出口风压", "kPa", 2.0, 5.5)],
    "排水设备": [("排水流量", "m³/h", 220, 500), ("电机温度", "℃", 40, 88), ("出口压力", "MPa", 0.8, 3.6)],
    "供电设备": [("输出电压", "V", 980, 1180), ("负载率", "%", 40, 98), ("绕组温度", "℃", 45, 115)],
}


def build_metrics(device: Device, score: float) -> list[dict]:
    """按设备类型生成关键指标读数：与健康度联动，同一结算日内数值稳定"""
    defs = METRIC_DEFS.get(device.device_type)
    if not defs:
        return []
    rng = random.Random(f"{device.id}|{device.health_date}|{score}")
    # 状态分档：异常/预警指标个数与健康度对应
    if score >= 85:
        n_bad, n_warn = 0, 0
    elif score >= 70:
        n_bad, n_warn = 0, 1
    elif score > 40:
        n_bad, n_warn = 1, 1
    else:
        n_bad, n_warn = 2, 1
    labels = [2] * n_bad + [1] * n_warn + [0] * (len(defs) - n_bad - n_warn)
    rng.shuffle(labels)
    # 健康度越低，读数越逼近报警上限
    ratio = min(1.0, max(0.0, (100 - score) / 100))
    metrics = []
    for (name, unit, good, bad), m_status in zip(defs, labels):
        # 异常读数贴近上限，正常读数贴近额定下限
        target = bad * 0.92 if m_status == 2 else (bad * 0.75 if m_status == 1 else good)
        value = target + (bad - target) * (ratio * 0.5) + rng.uniform(-0.05, 0.05) * (bad - good)
        value = max(good, min(bad, value))
        metrics.append({"name": name, "unit": unit, "value": round(value, 1), "status": m_status})
    return metrics
