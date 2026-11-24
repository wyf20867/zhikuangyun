# ============================================================
#  智矿云 · 前后端合一镜像（用于 CloudBase 云托管一键部署）
#  构建上下文 = 项目根目录（docker build -f Dockerfile .）
#  公开端口 80：nginx 同时托管前端静态站 + 反代 /api 到本地 uvicorn
# ============================================================

# ---------- Stage 1: 构建前端 ----------
FROM node:20-alpine AS fe-build
WORKDIR /fe
COPY frontend/package*.json ./
RUN npm config set registry https://registry.npmmirror.com \
 && npm config set fetch-retries 5 \
 && npm config set fetch-timeout 120000 \
 && npm install --no-audit --no-fund --replace-registry-host=always
COPY frontend/ ./
RUN npm run build

# ---------- Stage 2: 运行时（后端 + nginx） ----------
FROM python:3.11-slim AS runtime
WORKDIR /app

# 安装 nginx（用镜像内置 nginx 同时托管前端 + 反代后端，避免跨域）
RUN apt-get update \
 && apt-get install -y --no-install-recommends nginx \
 && rm -f /etc/nginx/sites-enabled/default \
 && rm -rf /var/lib/apt/lists/*

# 后端依赖
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# 后端代码（含固化的知识库 db：backend/data/zhikuangyun.db）
COPY backend/ ./
# 向量模型缓存：查询时需把问题文本转为向量，离线环境无法现场下载，
# 必须与 db 中已有的向量配套固化，否则检索降级、评估全不通过
COPY .model_cache/fastembed /app/.model_cache/fastembed
RUN mkdir -p /app/data /app/.model_cache/fastembed

# 固定向量模型缓存目录（云端挂载此路径可避免重启重新下载）
ENV EMBED_CACHE_DIR=/app/.model_cache/fastembed
# SQLite 绝对路径（落进 /app/data，配合云端挂载持久化）
ENV DATABASE_URL=sqlite:////app/data/zhikuangyun.db
ENV PYTHONUNBUFFERED=1
# 强制 UTF-8：slim 容器默认 C locale(ASCII)，中文日志/AI 流式问答会触发 UnicodeEncodeError
ENV LANG=C.UTF-8 LC_ALL=C.UTF-8 PYTHONUTF8=1 PYTHONIOENCODING=utf-8

# 前端构建产物
COPY --from=fe-build /fe/dist /usr/share/nginx/html

# nginx 配置 + 启动脚本
COPY nginx.cloudbase.conf /etc/nginx/conf.d/default.conf
COPY start.sh /start.sh
RUN chmod +x /start.sh

EXPOSE 80
CMD ["/start.sh"]
