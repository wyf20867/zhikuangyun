# 构建阶段
FROM node:20-alpine AS build
WORKDIR /app
COPY package*.json ./
# 国内网络直连 registry.npmjs.org 会 ECONNRESET；用镜像源并替换 lock 里记录的 host
RUN npm config set registry https://registry.npmmirror.com \
 && npm config set fetch-retries 5 \
 && npm config set fetch-timeout 120000 \
 && npm install --no-audit --no-fund --replace-registry-host=always
COPY . .
RUN npm run build

# 运行阶段
FROM nginx:alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.docker.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
