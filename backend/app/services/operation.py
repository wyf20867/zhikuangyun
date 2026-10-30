"""无人化作业服务层：作业类型与设备编号规范、路线生成、任务状态自动流转。

规则：
1. 每类作业对应固定的设备编号前缀，新增/编辑任务时编号必须以该前缀开头，
   否则判定「编号错误」并拒绝保存。
2. 任务创建满 AUTO_COMPLETE_DAYS 天自动完成（惰性结算，查询时触发）。
"""
from datetime import datetime, timedelta
# 作业类型字典：值 → 显示名 + 设备编号前缀（编号格式：前缀 + 三位流水号）
TASK_TYPES = {
    "transport": {"label": "运输作业", "prefix": "YSZY-"},
    "excavate": {"label": "掘进作业", "prefix": "JJYZ-"},
    "inspect": {"label": "巡检作业", "prefix": "XJZY-"},
    "support": {"label": "支护作业", "prefix": "ZHZY-"},
}


# 任务创建后满 N 天自动完成
AUTO_COMPLETE_DAYS = 2


class EquipmentCodeError(ValueError):
    """设备编号不符合所属作业类型的前缀规范"""


def validate_equipment_no(task_type: str, equipment_no: str | None) -> None:
    """校验设备编号格式：

    - 作业类型必须属于字典（未知类型直接拒绝）
    - 设备编号必须以该类型的前缀开头（空值表示暂不指定设备，放行）
    """
    spec = TASK_TYPES.get(task_type)
    if not spec:
        known = "、".join(f"{v['label']}({k})" for k, v in TASK_TYPES.items())
        raise EquipmentCodeError(f"作业类型错误：必须是 {known} 之一")
    if not equipment_no:
        return
    prefix = spec["prefix"]
    if not equipment_no.startswith(prefix):
        raise EquipmentCodeError(
            f"设备编号错误：{spec['label']}的设备编号必须以 {prefix} 开头，例如 {prefix}001"
        )


def type_label(task_type: str) -> str:
    """作业类型显示文案"""
    spec = TASK_TYPES.get(task_type)
    return spec["label"] if spec else str(task_type)


# 各作业类型的预设作业路线（沿井下真实区域：主巷道/主溜井/采区A/采区B/回风巷）
TASK_ROUTES = {
    "transport": [
        "采区A→主溜井→主巷道",
        "采区B→主溜井→主巷道",
        "主巷道→主井底",
    ],
    "excavate": [
        "主巷道→采区A掘进面",
        "主巷道→采区B掘进面",
        "回风巷→掘进工作面",
    ],
    "inspect": [
        "主巷道→回风巷→主溜井",
        "主井底→运输巷道→回采工作面",
        "采区A→采区B→回风巷",
    ],
    "support": [
        "采区A→回采工作面支护段",
        "采区B→掘进工作面支护段",
        "主巷道→支护材料配送点",
    ],
}


def default_route(task_type: str, seq: int = 0) -> str:
    """取该类型的预设路线（seq 轮换，保证同类型任务路线有多样性）"""
    routes = TASK_ROUTES.get(task_type) or TASK_ROUTES["excavate"]
    return routes[seq % len(routes)]


def next_equipment_no(db, task_type: str) -> str:
    """同类型下一个设备编号：当前最大流水号 +1。

    编号随时间单调递增，保证「最新创建的任务 = 该类型最大编号」。
    """
    from app.models.operation import OperationTask

    prefix = TASK_TYPES[task_type]["prefix"]
    rows = db.query(OperationTask.equipment_no).filter(
        OperationTask.equipment_no.like(f"{prefix}%")
    ).all()
    max_seq = 0
    for (no,) in rows:
        tail = (no or "")[len(prefix):]
        if tail.isdigit():
            max_seq = max(max_seq, int(tail))
    return f"{prefix}{max_seq + 1:03d}"


def apply_task_status(task, now: datetime | None = None) -> None:
    """任务状态引擎：创建满 AUTO_COMPLETE_DAYS 天自动置「已完成」。

    惰性结算（查询时触发），无需定时任务：
    - 只对「待执行 / 执行中」生效，已完成、已取消的任务不动
    - 自动完成时间记为 创建时间 + 2 天；未填开始时间的补为创建时间
    """
    now = now or datetime.utcnow()
    if task.status not in (0, 1):
        return
    created = task.created_at or now
    if now >= created + timedelta(days=AUTO_COMPLETE_DAYS):
        task.start_time = task.start_time or created
        task.end_time = created + timedelta(days=AUTO_COMPLETE_DAYS)
        task.status = 2


def advance_tasks(rows: list, db) -> None:
    """对查询结果执行状态结算，有变化才写库"""
    changed = False
    for t in rows:
        before = (t.status, t.start_time, t.end_time)
        apply_task_status(t)
        if (t.status, t.start_time, t.end_time) != before:
            changed = True
    if changed:
        db.commit()
