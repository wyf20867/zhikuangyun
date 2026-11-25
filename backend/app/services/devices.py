"""设备健康度引擎：每天随机下降 8.00~10.00 个百分点，停机一天后恢复 100% 重新循环。"""
import random
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.device import Device

# 每天随机衰减区间（百分点），按 0.01 精度结算
DECAY_MIN = Decimal("8.00")
DECAY_MAX = Decimal("10.00")
STOP_THRESHOLD = Decimal("40")
HEALTHY_SCORE = Decimal("100")
ZERO = Decimal("0")


def _daily_decay(device_id: int | None, day: date) -> Decimal:
    """按「设备 + 日期」做种子，保证同一天多次查询结果稳定、不同设备衰减不同。"""
    rng = random.Random(f"device-health|{device_id}|{day.isoformat()}")
    value = Decimal(str(rng.uniform(float(DECAY_MIN), float(DECAY_MAX))))
    return value.quantize(Decimal("0.01"))


def apply_health(device: Device, today: date | None = None) -> None:
    """逐日结算健康度，自上次结算日补跑到今天。

    规则：
    1. 运行中的设备每天随机下降 8.00%~10.00 个百分点（同一天固定）；
    2. 健康度 <= 40% 判定为「停机」；
    3. 停机后等一天（健康度 0%），随后恢复到 100% 并继续每天下降；
    4. 状态阈值：>= 70% 正常，<= 40% 停机，其余告警。
    健康度与状态均不接受人工设置，统一由本函数维护。
    """
    today = today or date.today()
    score = Decimal(device.health_score) if device.health_score is not None else HEALTHY_SCORE
    running = device.status != 2

    if device.health_date is None:
        device.health_score = score.quantize(Decimal("0.01"))
        device.health_date = today
        if running:
            device.status = 0 if score >= 70 else (2 if score <= STOP_THRESHOLD else 1)
        return

    base = device.health_date
    elapsed = min(max(0, (today - base).days), 400)
    if elapsed == 0:
        return

    if score <= STOP_THRESHOLD and running:
        running = False

    for offset in range(1, elapsed + 1):
        day = base + timedelta(days=offset)
        if running:
            score = max(ZERO, score - _daily_decay(device.id, day))
            if score <= STOP_THRESHOLD:
                running = False
        elif score > ZERO:
            # 停机后的等待日：保持停机，健康度归零
            score = ZERO
        else:
            # 等满一天，恢复满健康度并重新进入衰减循环
            score = HEALTHY_SCORE
            running = True

    device.health_score = score.quantize(Decimal("0.01"))
    device.status = (0 if score >= 70 else (2 if score <= STOP_THRESHOLD else 1)) if running else 2
    device.health_date = today


def advance_devices(rows: list[Device], db: Session) -> None:
    """对查询结果执行健康度逐日结算（惰性补跑），有变化才写库"""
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
