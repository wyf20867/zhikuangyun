"""人员定位路由：入井登记、实时位置"""
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.database import get_db
from app.core.deps import get_current_user, require_roles, effective_mine
from app.core.zones import ZONE_RANGES, DEFAULT_RANGE, sample_position
from app.models.personnel import PersonnelTrack
from app.models.user import User
from app.schemas.personnel import CheckinRequest, TrackUpdate
from app.schemas.common import ok, page_result
from app.services.renumber import renumber_by_time

router = APIRouter(prefix="/personnel", tags=["人员定位"])

_guard = require_roles("admin", "safety")


@router.post("/checkin")
def checkin(
    body: CheckinRequest,
    db: Session = Depends(get_db),
    user: User = Depends(_guard),
):
    """入井登记：登记后按《井下定位坐标规范》在对应区域生成定位点
    （模拟定位卡首次报点），若请求携带 pos_x/pos_y/pos_z 则以请求值为准"""
    if body.pos_x is not None and body.pos_y is not None and body.pos_z is not None:
        pos_x, pos_y, pos_z = body.pos_x, body.pos_y, body.pos_z
    else:
        pos_x, pos_y, pos_z = sample_position(body.zone_code)

    track = PersonnelTrack(
        worker_id=body.worker_id,
        zone_code=body.zone_code,
        pos_x=Decimal(str(round(pos_x, 2))),
        pos_y=Decimal(str(round(pos_y, 2))),
        pos_z=Decimal(str(round(pos_z, 2))),
        # 定位时间戳按本地（北京）时间记录，与页面显示的时间基准保持一致
        track_time=datetime.now(),
    )
    db.add(track)
    db.commit()
    db.refresh(track)
    # 编号规则：按定位时间倒序重排，最新定位记录成为 ID=1
    renumber_by_time(db, PersonnelTrack, "track_time")
    return ok({
        "id": db.query(PersonnelTrack).order_by(PersonnelTrack.id).first().id,
        "track_time": track.track_time.strftime("%Y-%m-%d %H:%M:%S"),
        "pos_x": float(track.pos_x),
        "pos_y": float(track.pos_y),
        "pos_z": float(track.pos_z),
    })


@router.get("/positions")
def positions(
    zone: str | None = None,
    mine_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(_guard),
):
    """井下人员实时位置（取每个人员最新一条定位）"""
    em = effective_mine(user, mine_id)
    q = db.query(PersonnelTrack, User).join(User, PersonnelTrack.worker_id == User.id)
    if zone:
        q = q.filter(PersonnelTrack.zone_code == zone)
    if em is not None:
        q = q.filter(User.mine_id == em)
    # 取每个 worker 最新定位
    all_rows = q.order_by(desc(PersonnelTrack.track_time)).all()
    seen = set()
    positions = []
    for track, user in all_rows:
        if track.worker_id in seen:
            continue
        seen.add(track.worker_id)
        positions.append({
            "worker": user.real_name or user.username,
            "worker_id": user.id,
            "zone_code": track.zone_code,
            "x": float(track.pos_x) if track.pos_x is not None else None,
            "y": float(track.pos_y) if track.pos_y is not None else None,
            "z": float(track.pos_z) if track.pos_z is not None else None,
            "time": track.track_time.strftime("%Y-%m-%d %H:%M:%S"),
        })
    # 按工号升序展示
    positions.sort(key=lambda p: p["worker_id"])
    return ok({"zone": zone or "全部区域", "count": len(positions), "positions": positions})


@router.get("/checkin/today")
def checkin_today(
    mine_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(_guard),
):
    """今日入井考勤统计"""
    em = effective_mine(user, mine_id)
    today = datetime.utcnow().date()
    q = db.query(PersonnelTrack).filter(PersonnelTrack.track_time >= today)
    if em is not None:
        q = q.join(User, PersonnelTrack.worker_id == User.id).filter(User.mine_id == em)
    rows = q.all()
    workers = {r.worker_id for r in rows}
    return ok({"count": len(workers), "records": len(rows)})


@router.get("/workers")
def workers(db: Session = Depends(get_db), _=Depends(_guard)):
    """可选工号列表（入井登记下拉用，仅返回工号与姓名，不暴露联系方式）"""
    rows = (
        db.query(User.id, User.username, User.real_name)
        .filter(User.mine_id.isnot(None))
        .order_by(User.id)
        .all()
    )
    return ok({
        "list": [{"id": r[0], "name": r[2] or r[1]} for r in rows]
    })


@router.get("/zones")
def zones(db: Session = Depends(get_db), _=Depends(_guard)):
    """区域字典（合并定位记录与安全监测记录中实际存在的区域，供下拉筛选）"""
    from app.models.safety import SafetyMetric
    track_zones = {r[0] for r in db.query(PersonnelTrack.zone_code).distinct().all() if r[0]}
    metric_zones = {r[0] for r in db.query(SafetyMetric.zone_code).distinct().all() if r[0]}
    return ok({"list": sorted(track_zones | metric_zones)})


@router.get("/tracks")
def list_tracks(
    worker_id: int | None = None,
    zone: str | None = None,
    mine_id: int | None = None,
    page: int = 1,
    page_size: int = 20,
    db: Session = Depends(get_db),
    user: User = Depends(_guard),
):
    """定位记录分页列表（支持编辑/删除的明细数据）"""
    em = effective_mine(user, mine_id)
    q = db.query(PersonnelTrack, User).join(User, PersonnelTrack.worker_id == User.id)
    if em is not None:
        q = q.filter(User.mine_id == em)
    if worker_id:
        q = q.filter(PersonnelTrack.worker_id == worker_id)
    if zone:
        q = q.filter(PersonnelTrack.zone_code == zone)
    total = q.count()
    # ID 为自增主键，固定按 ID 升序（1→N）
    rows = q.order_by(PersonnelTrack.id).offset((page - 1) * page_size).limit(page_size).all()
    items = [
        {
            "id": t.id, "worker_id": t.worker_id, "worker": u.real_name or u.username,
            "zone_code": t.zone_code,
            "pos_x": float(t.pos_x) if t.pos_x is not None else None,
            "pos_y": float(t.pos_y) if t.pos_y is not None else None,
            "pos_z": float(t.pos_z) if t.pos_z is not None else None,
            "track_time": t.track_time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        for t, u in rows
    ]
    return page_result(items, total, page, page_size)


@router.put("/tracks/{track_id}")
def update_track(
    track_id: int,
    body: TrackUpdate,
    db: Session = Depends(get_db),
    _=Depends(_guard),
):
    """编辑定位记录"""
    track = db.query(PersonnelTrack).filter(PersonnelTrack.id == track_id).first()
    if not track:
        raise HTTPException(status_code=404, detail="定位记录不存在")
    data = body.model_dump(exclude_none=True)
    for k in ("pos_x", "pos_y", "pos_z"):
        if k in data:
            setattr(track, k, Decimal(str(round(data[k], 2))))
    if "zone_code" in data:
        track.zone_code = data["zone_code"]
    if "track_time" in data:
        track.track_time = data["track_time"]
    db.commit()
    return ok({"id": track.id})


@router.delete("/tracks/{track_id}")
def delete_track(
    track_id: int,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    """删除定位记录"""
    track = db.query(PersonnelTrack).filter(PersonnelTrack.id == track_id).first()
    if not track:
        raise HTTPException(status_code=404, detail="定位记录不存在")
    db.delete(track)
    db.commit()
    # 删除后重新连续编号（1→N 不留空号）
    renumber_by_time(db, PersonnelTrack, "track_time")
    return ok({"message": "定位记录已删除"})
