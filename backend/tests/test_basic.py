"""智矿云后端基础自动化测试。

覆盖：认证鉴权、RAG 评估用例播种、矿山级数据隔离（必过项 C-04 的回归）。
运行：在 backend 目录下 `pytest -q`
"""
from app.database import SessionLocal
from app.core.security import hash_password
from app.models.user import User
from app.models.operation import OperationTask


def test_login_ok(client):
    r = client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    assert r.status_code == 200
    assert r.json()["data"]["access_token"]


def test_unauthorized_rejected(client):
    # 未携带令牌访问受保护接口应被拒绝
    r = client.get("/api/v1/auth/me")
    assert r.status_code == 401


def test_eval_cases_seeded(client, auth_header):
    # 启动播种：评估用例应已存在（项目二 R-09）
    r = client.get("/api/v1/agent/eval/cases", headers=auth_header)
    assert r.status_code == 200
    assert len(r.json()["data"]["cases"]) >= 10


def test_mine_isolation(client, auth_header):
    """非 admin 用户只能看到自身所属矿山的数据，跨矿山 mine_id 参数被忽略（C-04）。"""
    db = SessionLocal()
    try:
        # 构造两个不同矿山的用户
        other = User(username="mine_b_user", password_hash=hash_password("x123456"),
                     real_name="矿B用户", role="dispatcher", mine_id=999, status=1)
        db.add(other)
        db.commit()
        db.refresh(other)
        other_id = other.id

        # admin 在矿山 1 创建一条作业任务
        cr = client.post("/api/v1/operations/tasks", headers=auth_header, json={
            "task_type": "transport", "mine_id": 1,
        })
        assert cr.status_code == 200
        admin_task_id = cr.json()["data"]["task_no"]

        # 用矿B用户登录
        tok = client.post("/api/v1/auth/login", json={"username": "mine_b_user", "password": "x123456"}).json()["data"]["access_token"]
        hb = {"Authorization": f"Bearer {tok}"}
        # 即使显式传 mine_id=1，隔离也应强制只看 mine_id=999 → 看不到 admin 的任务
        list_r = client.get("/api/v1/operations/tasks", headers=hb, params={"mine_id": 1})
        assert list_r.status_code == 200
        ids = [t["task_no"] for t in list_r.json()["data"]["list"]]
        assert admin_task_id not in ids

        # 矿B用户自己创建的任务应归属到 999，而非其传入的 1
        cr2 = client.post("/api/v1/operations/tasks", headers=hb, json={
            "task_type": "transport", "mine_id": 1,
        })
        assert cr2.status_code == 200
        created = db.query(OperationTask).filter(OperationTask.task_no == cr2.json()["data"]["task_no"]).first()
        assert created.mine_id == 999
    finally:
        db.close()
