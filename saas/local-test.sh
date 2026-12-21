#!/usr/bin/env bash
# Local rehearsal of the cluster setup: one Postgres container + N app replicas on one Docker network.
# Single containers only (no Compose), same as the course rules.
# Usage: ./local-test.sh up [replicas]   |   ./local-test.sh down   |   ./local-test.sh status
set -euo pipefail
NET=linkwize-net; DB=linkwize-db; IMG=linkwize:local
PGPASS="${PGPASS:-localdev-pass}"; SECRET="${SECRET_KEY:-localdev-secret-change-me}"
cmd="${1:-up}"; N="${2:-2}"

case "$cmd" in
up)
  docker network inspect $NET >/dev/null 2>&1 || docker network create $NET
  docker build -t $IMG "$(dirname "$0")"
  if ! docker ps -a --format '{{.Names}}' | grep -qx $DB; then
    docker run -d --name $DB --network $NET \
      -e POSTGRES_PASSWORD="$PGPASS" -e POSTGRES_DB=linkwize \
      -v linkwize-pgdata:/var/lib/postgresql/data postgres:16-alpine
  else
    docker start $DB >/dev/null
  fi
  echo "waiting for Postgres..."
  until docker exec $DB pg_isready -h 127.0.0.1 -U postgres -d linkwize >/dev/null 2>&1; do sleep 1; done
  for i in $(seq 1 "$N"); do
    docker rm -f "linkwize-$i" >/dev/null 2>&1 || true
    docker run -d --name "linkwize-$i" --network $NET -p "$((8080 + i - 1)):8000" \
      -e DATABASE_URL="postgresql+psycopg2://postgres:${PGPASS}@${DB}:5432/linkwize" \
      -e SECRET_KEY="$SECRET" -e METRICS_TOKEN=local-metrics $IMG
  done
  echo "replicas on ports 8080..$((8080 + N - 1)). Check: curl localhost:8080/health"
  ;;
status)
  for p in 8080 8081 8082; do curl -fsS "localhost:$p/health" 2>/dev/null && echo " (port $p)" || true; done
  ;;
down)
  docker ps -a --format '{{.Names}}' | grep '^linkwize-[0-9]' | xargs -r docker rm -f
  docker rm -f $DB >/dev/null 2>&1 || true
  docker network rm $NET >/dev/null 2>&1 || true
  echo "stopped. Volume linkwize-pgdata kept; remove with: docker volume rm linkwize-pgdata"
  ;;
*) echo "usage: $0 up [replicas] | status | down"; exit 1 ;;
esac
