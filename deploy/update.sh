#!/usr/bin/env bash
# ============================================================
#  更新线上服务（在服务器上跑）
#
#    bash deploy/update.sh
#
#  做四件事：拉代码 → 重建镜像 → 重启容器 → 健康检查。
#  健康检查不过会打印日志尾部并退出非零，便于发现"服务起来了但模型没加载"
#  这类静默降级（本项目的头号坑，见 docs/阿里云部署指南.md 3.3）。
# ============================================================
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/outfit-recommender}"
IMAGE="${IMAGE:-outfit-recommender}"
CONTAINER="${CONTAINER:-outfit}"
# 大陆服务器必须走国内源，否则 apt/pip 会慢到像卡死（实测过）
APT_MIRROR="${APT_MIRROR:-mirrors.aliyun.com}"
PIP_INDEX="${PIP_INDEX:-https://mirrors.aliyun.com/pypi/simple/}"

cd "$APP_DIR"

echo "==> 1/4 拉取最新代码"
# 私有仓库需要凭据；最省事的办法是把上游仓库设为公开，或配置 credential.helper
git pull --ff-only

echo "==> 2/4 构建镜像（构建阶段会跑部署自检，模型缺失会直接失败）"
docker build -t "$IMAGE" . \
  --build-arg "APT_MIRROR=$APT_MIRROR" \
  --build-arg "PIP_INDEX=$PIP_INDEX"

echo "==> 3/4 重启容器"
# 数据卷 outfit-data 保留 SQLite 与用户反馈；--env-file 让 SECRET_KEY 稳定，
# 否则每次重建都会换密钥、把所有已登录会话踢掉。
docker rm -f "$CONTAINER" 2>/dev/null || true
if [ -f .env ]; then
  docker run -d --name "$CONTAINER" --restart unless-stopped \
    -p 127.0.0.1:5000:5000 --env-file .env \
    -v outfit-data:/app/data "$IMAGE"
else
  echo "!! 没有找到 .env，改用临时随机密钥（用户会话会在下次重建时失效）" >&2
  docker run -d --name "$CONTAINER" --restart unless-stopped \
    -p 127.0.0.1:5000:5000 \
    -e SECRET_KEY="$(python3 -c 'import secrets;print(secrets.token_hex(32))')" \
    -v outfit-data:/app/data "$IMAGE"
fi

echo "==> 4/4 健康检查"
sleep 5
health="$(curl -fsS http://127.0.0.1:5000/healthz || true)"
echo "$health"
if ! printf '%s' "$health" | grep -q '"ok": *true'; then
  echo "!! /healthz 未返回 ok，最近日志：" >&2
  docker logs --tail 40 "$CONTAINER" >&2
  exit 1
fi

echo "==> 完成。用 docker logs -f $CONTAINER 跟踪日志。"
