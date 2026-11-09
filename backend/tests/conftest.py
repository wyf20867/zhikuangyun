"""测试夹具：使用独立的临时 SQLite 数据库，避免污染开发库。

必须在 import app 之前设置 DATABASE_URL，让 SQLAlchemy engine 指向测试库。
"""
import os
import tempfile

os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mktemp(suffix='.db')}"
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-for-pytest-only")
os.environ.setdefault("JWT_ALGORITHM", "HS256")

import pytest
from fastapi.testclient import TestClient

from app.main import app
from scripts.init_db import init_db


@pytest.fixture(scope="session")
def client():
    # 建表 + 种子数据（含 admin / safety / dispatcher / maintainer 等账号）
    init_db()
    with TestClient(app) as c:
        yield c


@pytest.fixture
def admin_token(client):
    r = client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    assert r.status_code == 200, r.text
    return r.json()["data"]["access_token"]


@pytest.fixture
def auth_header(admin_token):
    return {"Authorization": f"Bearer {admin_token}"}
