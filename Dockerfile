# ============================================================
#  柳州文旅智能体 · 生产镜像
#  多阶段构建：Node 编译前端 → Python 运行时
#  兼容 linux/amd64 与 linux/arm64（Oracle 免费 ARM 实例可直接用）
# ============================================================

# ---------- Stage 1: 构建 Vue 前端 ----------
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------- Stage 2: Python 运行时 ----------
FROM python:3.10-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=Asia/Shanghai \
    PORT=8000 \
    ANONYMIZED_TELEMETRY=False

# libgomp1: onnxruntime(chromadb 依赖) 需要; curl: 健康检查
RUN apt-get update && apt-get install -y --no-install-recommends \
        libgomp1 curl tzdata \
    && ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 依赖源可在构建时覆盖：
#   国内构建 → 默认清华源
#   海外服务器构建 → docker build --build-arg PIP_INDEX_URL=https://pypi.org/simple .
ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
ENV PIP_INDEX_URL=${PIP_INDEX_URL} \
    PIP_DEFAULT_TIMEOUT=60

# 依赖单独一层，代码改动不会触发重装
COPY requirements.docker.txt ./
RUN pip install --upgrade pip \
    && pip install --retries 5 -r requirements.docker.txt

# 业务代码 + 知识库原始资料
COPY . .

# 覆盖为容器内构建的产物
COPY --from=web /web/dist ./frontend/dist

# 清掉宿主机的开发残留，避免把 Windows 的缓存/日志/依赖带进镜像
RUN rm -rf .git .idea .venv venv frontend/node_modules __pycache__ \
           chroma_db data/chat_history.db logs/*.log .pytest_cache \
    && mkdir -p data/uploads chroma_db logs

# 允许运行时挂载的目录在镜像里先存在（首次无卷启动也能跑）
VOLUME ["/app/data", "/app/chroma_db", "/app/logs"]

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${PORT}/health" || exit 1

# 单 worker：全局模型实例 / 摘要缓存 / Chroma 单例都依赖单进程
CMD ["sh", "-c", "exec python -m uvicorn main:app --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
