"""设备运维路由：健康度评估、台账增删改查

业务规则（健康度引擎、指标生成）在 app/services/devices.py，本层只做校验与响应包装。
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.database import get_db
from app.core.deps import get_current_user, require_roles, effective_mine
from app.models.user import User
from app.models.device import Device
from app.schemas.device import DeviceCreate, DeviceUpdate, DeviceMetricReport
from app.schemas.common import ok, page_result
from app.services.devices import apply_health, advance_devices, build_metrics
from app.services.renumber import renumber_by_time

router = APIRouter(prefix="/devices", tags=["设备运维"])

_guard = require_roles("admin", "maintainer")

# 设备类型固定字典：台账、筛选下拉、新增/编辑表单统一使用这五类
DEVICE_TYPES = ["采掘设备", "运输设备", "通风设备", "排水设备", "供电设备"]


@router.get("/types")
def device_types(_=Depends(_guard)):
    """设备类型字典（固定五类，供筛选下拉与表单使用）"""
    return ok({"list": list(DEVICE_TYPES)})


@router.post("")
def create_device(
    body: DeviceCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    """新增设备（非 admin 强制归属到自身所属矿山）"""
    if db.query(Device).filter(Device.device_code == body.device_code).first():
        raise HTTPException(status_code=400, detail="设备编码已存在")
    if body.device_type not in DEVICE_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"设备类型必须是：{'/'.join(DEVICE_TYPES)}",
        )
    device = Device(**body.model_dump())
    device.mine_id = effective_mine(user, body.mine_id)
    # 新设备从满健康度起步，并设置结算基准日
    apply_health(device)
    db.add(device)
    db.commit()
    db.refresh(device)
    # 编号规则：按创建时间倒序重排，新设备成为 ID=1
    renumber_by_time(db, Device, "created_at")
    new_id = db.query(Device).filter(Device.device_code == device.device_code).first().id
    return ok({"id": new_id, "device_code": device.device_code})


@router.put("/{device_id}")
def update_device(
    device_id: int,
    body: DeviceUpdate,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    """编辑设备"""
    device = db.query(Device).filter(Device.id == device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail="设备不存在")
    data = body.model_dump(exclude_none=True)
    if "device_code" in data and data["device_code"] != device.device_code:
        if db.query(Device).filter(Device.device_code == data["device_code"]).first():
            raise HTTPException(status_code=400, detail="设备编码已存在")
    if "device_type" in data and data["device_type"] not in DEVICE_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"设备类型必须是：{'/'.join(DEVICE_TYPES)}",
        )
    for k, v in data.items():
        setattr(device, k, v)
    # 台账信息变更后按当天重新校准健康度与状态
    apply_health(device)
    db.commit()
    db.refresh(device)
    return ok({"id": device.id, "device_code": device.device_code})


@router.delete("/{device_id}")
def delete_device(
    device_id: int,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    """删除设备"""
    device = db.query(Device).filter(Device.id == device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail="设备不存在")
    code = device.device_code
    db.delete(device)
    db.commit()
    # 删除后重新连续编号（1→N 不留空号）
    renumber_by_time(db, Device, "created_at")
    return ok({"message": f"已删除设备 {code}"})


@router.post("/metrics")
def report_metrics(
    body: DeviceMetricReport,
    db: Session = Depends(get_db),
    _=Depends(_guard),
):
    """设备状态数据上报：触发一次健康度结算（随机衰减/停机恢复）并返回最新健康度与状态"""
    device = db.query(Device).filter(Device.id == body.device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail="设备不存在")
    advance_devices([device], db)
    return ok({
        "id": device.id,
        "health_score": float(device.health_score) if device.health_score else None,
        "status": device.status,
    })


@router.get("/{device_id}/health")
def health(device_id: int, db: Session = Depends(get_db), _=Depends(_guard)):
    """设备健康度评估（查询时先按天衰减到当天，附关键指标与维保建议）"""
    device = db.query(Device).filter(Device.id == device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail="设备不存在")
    advance_devices([device], db)
    score = float(device.health_score) if device.health_score else 0
    status_map = {0: "正常", 1: "告警", 2: "停机"}
    if score >= 85:
        advice = "运行良好，按计划保养"
    elif score >= 70:
        advice = "状态良好，建议加强巡检频次"
    elif score >= 55:
        advice = "存在隐患，建议安排检修"
    elif score > 40:
        advice = "健康度偏低，建议尽快停机检查"
    else:
        advice = "状态较差，建议立即停机检修"
    return ok({
        "id": device.id, "device_code": device.device_code,
        "device_name": device.device_name,
        "health_score": score,
        "status": device.status, "status_text": status_map.get(device.status, "--"),
        "advice": advice,
        "metrics": build_metrics(device, score),
    })


@router.get("")
def list_devices(
    mine_id: int | None = None,
    device_type: str | None = None,
    status_filter: int | None = Query(default=None, alias="status"),
    page: int = 1,
    page_size: int = 20,
    db: Session = Depends(get_db),
    user: User = Depends(_guard),
):
    """设备台账列表"""
    em = effective_mine(user, mine_id)
    q = db.query(Device)
    if em is not None:
        q = q.filter(Device.mine_id == em)
    if device_type:
        q = q.filter(Device.device_type == device_type)
    if status_filter is not None:
        q = q.filter(Device.status == status_filter)
    total = q.count()
    # ID 为自增主键，固定按 ID 升序（1→N），新增设备 ID 递增排在最后
    rows = q.order_by(Device.id).offset((page - 1) * page_size).limit(page_size).all()
    # 惰性结算：每天首次查询时按 8.00%~10.00% 随机衰减，停机一天后恢复 100%
    advance_devices(rows, db)
    items = [
        {
            "id": d.id, "mine_id": d.mine_id, "device_code": d.device_code,
            "device_name": d.device_name, "device_type": d.device_type,
            "health_score": float(d.health_score) if d.health_score else None,
            "status": d.status,
            "install_date": str(d.install_date) if d.install_date else None,
        }
        for d in rows
    ]
    return page_result(items, total, page, page_size)
