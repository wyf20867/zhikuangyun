FROM python:3.11-slim

WORKDIR /app

# 先装依赖，利用层缓存
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 拷贝应用代码
COPY . .

# .dockerignore 排除了 *.db，镜像内不会自带 data/ 目录；SQLite 打不开不存在的目录，必须显式建
RUN mkdir -p /app/data

# 初始化数据库与种子数据（无数据库时自动建表 + 写入演示数据 + 创建 admin 账号）
RUN python -m scripts.init_db

EXPOSE 8000

# 容器启动时先初始化数据库与种子数据（建表 + admin/演示条文等），再启动服务。
# 这样即使 /app/data 被 volume 覆盖（运行时为空），也能正确建库并登录。
CMD ["sh", "-c", "python -m scripts.init_db && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
