#!/usr/bin/env bash
# ============================================================
#  数据库备份（长期挂在服务器上跑）
#
#  用法：
#    bash deploy/backup.sh              # 手动跑一次
#    crontab -e 里加一行（每天 3:30）：
#    30 3 * * * /opt/outfit-recommender/deploy/backup.sh >> /opt/outfit-recommender/logs/backup.log 2>&1
#
#  为什么不用 cp：SQLite 在写入过程中被直接复制，可能拷到"写了一半"的状态，
#  恢复时才发现库坏了。这里用 SQLite 自己的 backup API 做一致性快照。
#
#  为什么写进 data/backups：容器的 /app/data 是宿主机目录挂载，
#  备份落在其中，容器重建也不丢；且不用给容器额外的挂载权限。
#
#  可用环境变量覆盖：APP_DIR / CONTAINER / BACKUP_DIR / KEEP
# ============================================================
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/outfit-recommender}"
CONTAINER="${CONTAINER:-outfit}"
BACKUP_DIR="${BACKUP_DIR:-$APP_DIR/data/backups}"
KEEP="${KEEP:-14}"          # 保留最近多少份

if ! docker ps --format '{{.Names}}' | grep -qx "$CONTAINER"; then
    echo "[backup] $(date '+%F %T') 容器 $CONTAINER 未运行，跳过"
    exit 1
fi

# 一致性快照：在容器内用 sqlite3 的 backup API 写到 /app/data/backups/
docker exec -i "$CONTAINER" python - <<'PY'
import datetime, pathlib, sqlite3, sys

src_path = pathlib.Path('/app/data/outfit_rec.db')
if not src_path.exists():
    print('[backup] 找不到数据库 %s' % src_path, file=sys.stderr)
    sys.exit(2)

out_dir = pathlib.Path('/app/data/backups')
out_dir.mkdir(exist_ok=True)
stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
out_path = out_dir / ('outfit_rec-%s.db' % stamp)

src = sqlite3.connect(str(src_path))
dst = sqlite3.connect(str(out_path))
with dst:
    src.backup(dst)          # 一致性快照，不受并发写影响
dst.close()
src.close()
print(out_path)
PY

# 轮转：只留最近 KEEP 份
if [ "$KEEP" -gt 0 ]; then
    ls -1t "$BACKUP_DIR"/outfit_rec-*.db 2>/dev/null \
        | tail -n +$((KEEP + 1)) \
        | xargs -r rm -f
fi

LATEST="$(ls -1t "$BACKUP_DIR"/outfit_rec-*.db 2>/dev/null | head -1)"
COUNT="$(ls -1 "$BACKUP_DIR"/outfit_rec-*.db 2>/dev/null | wc -l)"
echo "[backup] $(date '+%F %T') 完成：$LATEST（当前共 $COUNT 份，保留 $KEEP 份）"
