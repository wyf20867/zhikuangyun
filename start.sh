#!/bin/sh
set -e

# 初始化数据库：建表 + 写入 admin/演示数据，已存在则跳过
python -m scripts.init_db

# 启动后端（同容器 127.0.0.1:8000，仅容器内访问）
uvicorn app.main:app --host 127.0.0.1 --port 8000 &

# 启动 nginx 作为容器主进程（前台运行，保证容器常驻）
nginx -g 'daemon off;'
