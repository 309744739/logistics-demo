#!/bin/bash
# Installed by an administrator, never copied into place by the deployment user.
set -Eeuo pipefail
umask 077
sha="${1:-}"
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || { echo 'Invalid release commit'; exit 2; }
exec 9>/opt/crossborder/release.lock
flock -n 9 || { echo 'Another deployment is running'; exit 3; }
incoming="/opt/crossborder/incoming/$sha"
image="crossborder:gh-$sha"
[[ -f "$incoming/image.tar.gz" && ! -L "$incoming/image.tar.gz" ]] || exit 4
expected=$(cat "$incoming/image.sha256")
[[ "$expected" =~ ^[0-9a-f]{64}$ ]] || exit 4
actual=$(sha256sum "$incoming/image.tar.gz" | cut -d ' ' -f 1)
[[ "$actual" == "$expected" ]] || { echo 'Archive checksum mismatch'; exit 4; }
gzip -dc "$incoming/image.tar.gz" | docker load
docker image inspect "$image" >/dev/null
previous=$(docker inspect --format '{{.Image}}' crossborder-web)
previous_worker=$(docker inspect --format '{{.Image}}' crossborder-worker)
stamp=$(date -u +%Y%m%dT%H%M%SZ)
backup="/opt/crossborder/backups/${stamp}-${sha:0:12}.db"
switched=0
stopped=0
start_web() {
  docker run -d --name crossborder-web --restart unless-stopped \
    --log-opt max-size=10m --log-opt max-file=3 \
    -p 127.0.0.1:8010:8010 -v /opt/crossborder/shared:/data \
    --env-file /opt/crossborder/shared/runtime.env "$1" >/dev/null
}
start_worker() {
  docker run -d --name crossborder-worker --restart unless-stopped \
    --log-opt max-size=10m --log-opt max-file=3 \
    -v /opt/crossborder/shared:/data --env-file /opt/crossborder/shared/runtime.env \
    "$1" python -m app.jobs >/dev/null
}
rollback() {
  status=$?
  trap - ERR
  if [[ "$switched" == 1 ]]; then
    docker logs --tail 40 crossborder-web 2>&1 || true
    docker rm -f crossborder-web crossborder-worker >/dev/null 2>&1 || true
    start_web "$previous" || true
    start_worker "$previous_worker" || true
    echo "Deployment failed. Previous program restored. Database backup: $backup"
  elif [[ "$stopped" == 1 ]]; then
    docker start crossborder-web crossborder-worker >/dev/null || true
  fi
  exit "$status"
}
trap rollback ERR
stopped=1
docker stop crossborder-worker crossborder-web >/dev/null
python3 - "$backup" <<'PY'
import sqlite3,sys
source=sqlite3.connect('file:/opt/crossborder/shared/crossborder.db?mode=ro',uri=True)
target=sqlite3.connect(sys.argv[1])
source.backup(target)
assert target.execute('pragma integrity_check').fetchone()[0]=='ok'
target.close();source.close()
PY
docker image tag "$previous" "crossborder:rollback-$stamp"
switched=1
docker rm crossborder-web crossborder-worker >/dev/null
start_web "$image"
healthy=0
for attempt in $(seq 1 30); do
  if curl -fsS http://127.0.0.1:8010/api/health >/dev/null; then healthy=1; break; fi
  sleep 2
done
[[ "$healthy" == 1 ]]
curl -fsS http://127.0.0.1:8010/ | grep -q '/logistics/assets/'
start_worker "$image"
sleep 5
[[ $(docker inspect --format '{{.State.Running}}' crossborder-worker) == true ]]
docker exec crossborder-web python -c "import sqlite3; c=sqlite3.connect('/data/crossborder.db'); assert c.execute('pragma integrity_check').fetchone()[0]=='ok'"
printf '%s\n' "$sha" > /opt/crossborder/current-release
printf '%s\n' "$previous" > /opt/crossborder/previous-image
trap - ERR
echo "Deployment succeeded: $sha; database backup: $backup"
