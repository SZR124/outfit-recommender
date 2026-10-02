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
# 服务器用的是**只读部署公钥**（~/.ssh/id_ed25519_deploy → Gitee 仓库设置里的「部署公钥」），
# 所以这里不需要任何账号密码；公钥只在仓库设置里加一次（见 docs 部署指南）。
# 如果哪天报 "could not read Username"，说明远端还是 https 而没换成 ssh，执行：
#   git remote set-url origin git@gitee.com:REDACTED/outfit-recommender.git
git pull --ff-only

echo "==> 2/4 构建镜像（构建阶段会跑部署自检，模型缺失会直接失败）"
docker build -t "$IMAGE" . \
  --build-arg "APT_MIRROR=$APT_MIRROR" \
  --build-arg "PIP_INDEX=$PIP_INDEX"

echo "==> 3/4 重启容器"
# 数据用**目录挂载**到 /app/data：数据就在 $APP_DIR/data 里，看得见、能备份、
# 容器重建也不丢；--env-file 让 SECRET_KEY 与 TZ 稳定，否则每次重建都会换密钥、
# 把所有已登录会话踢掉、并退回 UTC（日期会差一天）。
# ⚠️ 这里**不能**用命名卷（-v outfit-data:/app/data）：线上实际跑的是目录挂载，
#    换命名卷会让站点挂到一个空库上——演示账号与已录入衣物在页面上"消失"
#    （文件还在，但服务读的是另一个卷）。2026-10-02 修正。
docker rm -f "$CONTAINER" 2>/dev/null || true
if [ -f .env ]; then
  docker run -d --name "$CONTAINER" --restart unless-stopped \
    -p 127.0.0.1:5000:5000 --env-file .env \
    -v "$APP_DIR/data:/app/data" "$IMAGE"
else
  echo "!! 没有找到 .env，改用临时随机密钥（用户会话会在下次重建时失效）" >&2
  docker run -d --name "$CONTAINER" --restart unless-stopped \
    -p 127.0.0.1:5000:5000 \
    -e SECRET_KEY="$(python3 -c 'import secrets;print(secrets.token_hex(32))')" \
    -v "$APP_DIR/data:/app/data" "$IMAGE"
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
