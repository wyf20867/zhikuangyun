"""编号重置服务：业务记录按业务时间倒序重排自增 ID。

规则：最新时间的记录 ID = 1，越旧 ID 越大。
这样列表统一按 ID 升序（1→N）展示时，天然就是「时间最新的在最上面」。
"""
from sqlalchemy import desc
from sqlalchemy.orm import Session


def renumber_by_time(db: Session, model, time_field: str) -> int:
    """按指定时间字段倒序重建 ID（最新=1）。

    实现为「全表读取 → 删除 → 按新序号写回」：
    本项目数据库无真实外键约束，且各业务表数据量小（百~千行），安全可行。
    """
    # 次级排序用 ID 升序：同一时刻的多条记录也保持从小到大，不出现 6,5,4,3,2,1 的倒挂
    rows = db.query(model).order_by(desc(getattr(model, time_field)), model.id).all()
    if not rows:
        return 0
    data = [{c.name: getattr(r, c.name) for c in model.__table__.columns} for r in rows]
    db.query(model).delete()
    db.flush()
    for i, item in enumerate(data, start=1):
        item["id"] = i
        db.add(model(**item))
    db.commit()
    return len(data)
