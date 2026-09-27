# ============================================================
#  智能着装推荐系统 —— 生产镜像
#
#  构建：
#     docker build -t outfit-recommender .
#
#  运行：
#     docker run -d --name outfit \
#       -p 5000:5000 \
#       -e SECRET_KEY="<随机字符串>" \
#       -v outfit-data:/app/data \
#       outfit-recommender
#
#  说明：
#     · 镜像内**不含 .env**（已在 .dockerignore 排除），密钥一律运行时注入
#     · 数据卷挂载到 /app/data，使 SQLite 数据库与用户反馈在重建镜像后仍保留
#     · 构建阶段会跑一次部署自检，模型缺失等静默降级问题在这里就暴露
# ============================================================
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_ENV=production \
    HOST=0.0.0.0 \
    PORT=5000

WORKDIR /app

# curl 供 HEALTHCHECK 使用。
# numpy / pandas / scikit-learn 均有 manylinux 预编译 wheel，无需安装编译器。
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

# 先装依赖：这一层能被缓存，改业务代码时不必重装
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# 部署自检（仅本地检查，不依赖外网）。
# 特意不用 `|| true`：模型文件在 .gitignore 里，从 git 拉代码构建时极易遗漏，
# 而遗漏后系统**不报错、只是推荐结果变了**——宁可让构建失败，也不要静默降级。
RUN python scripts/check_deploy.py --local-only

EXPOSE 5000

# 模型加载约 11 秒，start-period 放宽到 60 秒，避免启动期被误判为不健康
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD curl -fsS http://127.0.0.1:5000/healthz || exit 1

# --preload：模型在主进程加载一次后 fork，各 worker 通过写时复制共享，
# 内存占用与 worker 数量无关（模型驻留约 198 MB）
CMD ["gunicorn", "--preload", "--workers", "2", \
     "--bind", "0.0.0.0:5000", "--timeout", "60", \
     "--access-logfile", "-", "--error-logfile", "-", \
     "wsgi:app"]
