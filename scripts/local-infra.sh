#!/usr/bin/env bash
# Local PostgreSQL, Redis and MinIO without Docker (ADR 0010).
#
# Uses the same ports, users and passwords as docker-compose.yml, so application settings
# are identical either way. Everything lives under $FORGE_DEV_HOME (default
# ~/.local/share/forge-dev); nothing is installed system-wide.
#
#   scripts/local-infra.sh install   one-off: micromamba + PostgreSQL 16, Redis, MinIO
#   scripts/local-infra.sh up        start all three and wait until they answer
#   scripts/local-infra.sh down      stop them (data is kept)
#   scripts/local-infra.sh status
#   scripts/local-infra.sh reset     stop and delete all local data
set -euo pipefail

HOME_DIR="${FORGE_DEV_HOME:-$HOME/.local/share/forge-dev}"
MM="$HOME_DIR/mm/bin/micromamba"
ENV="$HOME_DIR/env"
BIN="$ENV/bin"
DATA="$HOME_DIR/data"
RUN="$HOME_DIR/run"
LOGS="$HOME_DIR/logs"

PG_USER=forge PG_PASSWORD=forge PG_DB=forge PG_PORT=5432
REDIS_PORT=6379
MINIO_USER=forge-local MINIO_PASSWORD=forge-local-secret MINIO_PORT=9000 MINIO_CONSOLE_PORT=9001

need_install() {
  [[ -x "$BIN/postgres" && -x "$BIN/redis-server" && -x "$BIN/minio" ]] || {
    echo "Local infrastructure is not installed. Run: scripts/local-infra.sh install" >&2
    exit 1
  }
}

install() {
  mkdir -p "$HOME_DIR/mm"
  if [[ ! -x "$MM" ]]; then
    case "$(uname -s)-$(uname -m)" in
      Darwin-arm64) platform=osx-arm64 ;;
      Darwin-x86_64) platform=osx-64 ;;
      Linux-x86_64) platform=linux-64 ;;
      Linux-aarch64) platform=linux-aarch64 ;;
      *) echo "Unsupported platform; use Docker instead." >&2; exit 1 ;;
    esac
    (cd "$HOME_DIR/mm" && curl -Ls "https://micro.mamba.pm/api/micromamba/$platform/latest" | tar -xj bin/micromamba)
  fi
  "$MM" create -y -q -r "$HOME_DIR/root" -p "$ENV" -c conda-forge "postgresql=16" redis-server minio-server
  echo "Installed into $HOME_DIR"
}

pid_alive() { [[ -f "$1" ]] && kill -0 "$(cat "$1")" 2>/dev/null; }

up() {
  need_install
  mkdir -p "$DATA" "$RUN" "$LOGS"

  # PostgreSQL. TCP only: the default socket path can exceed the OS limit in long folders.
  if [[ ! -f "$DATA/pg/PG_VERSION" ]]; then
    pwfile="$(mktemp)"; printf '%s' "$PG_PASSWORD" > "$pwfile"
    "$BIN/initdb" -D "$DATA/pg" -U "$PG_USER" --pwfile="$pwfile" --auth=scram-sha-256 \
      --encoding=UTF8 --locale=C >/dev/null
    rm -f "$pwfile"
  fi
  if ! "$BIN/pg_ctl" -D "$DATA/pg" status >/dev/null 2>&1; then
    "$BIN/pg_ctl" -D "$DATA/pg" -l "$LOGS/postgres.log" -w \
      -o "-p $PG_PORT -c listen_addresses=127.0.0.1 -c unix_socket_directories=''" start >/dev/null
  fi
  export PGPASSWORD="$PG_PASSWORD"
  for db in "$PG_DB" "${PG_DB}_test"; do
    "$BIN/psql" -h 127.0.0.1 -p "$PG_PORT" -U "$PG_USER" -d postgres -tAc \
      "select 1 from pg_database where datname='$db'" | grep -q 1 ||
      "$BIN/psql" -h 127.0.0.1 -p "$PG_PORT" -U "$PG_USER" -d postgres -qc "create database \"$db\""
  done

  # Redis. No persistence: it holds rate-limit counters and the job queue only.
  if ! pid_alive "$RUN/redis.pid"; then
    "$BIN/redis-server" --port "$REDIS_PORT" --bind 127.0.0.1 --save "" --appendonly no \
      --daemonize yes --pidfile "$RUN/redis.pid" --logfile "$LOGS/redis.log" --dir "$RUN" >/dev/null
  fi

  # MinIO (S3-compatible storage for exports).
  if ! pid_alive "$RUN/minio.pid"; then
    mkdir -p "$DATA/minio"
    MINIO_ROOT_USER="$MINIO_USER" MINIO_ROOT_PASSWORD="$MINIO_PASSWORD" \
      nohup "$BIN/minio" server "$DATA/minio" --address "127.0.0.1:$MINIO_PORT" \
      --console-address "127.0.0.1:$MINIO_CONSOLE_PORT" >"$LOGS/minio.log" 2>&1 &
    echo $! > "$RUN/minio.pid"
  fi

  for _ in $(seq 1 40); do
    if "$BIN/redis-cli" -p "$REDIS_PORT" ping >/dev/null 2>&1 &&
      curl -sf "http://127.0.0.1:$MINIO_PORT/minio/health/live" >/dev/null; then
      status; return 0
    fi
    sleep 0.25
  done
  echo "Redis or MinIO did not answer in time; see $LOGS" >&2
  exit 1
}

down() {
  need_install
  "$BIN/pg_ctl" -D "$DATA/pg" -m fast -w stop >/dev/null 2>&1 || true
  for name in redis minio; do
    if pid_alive "$RUN/$name.pid"; then kill "$(cat "$RUN/$name.pid")" 2>/dev/null || true; fi
    rm -f "$RUN/$name.pid"
  done
  echo "Stopped. Data is kept in $DATA"
}

status() {
  need_install
  "$BIN/pg_ctl" -D "$DATA/pg" status >/dev/null 2>&1 &&
    echo "postgres  up    127.0.0.1:$PG_PORT" || echo "postgres  down"
  pid_alive "$RUN/redis.pid" && echo "redis     up    127.0.0.1:$REDIS_PORT" || echo "redis     down"
  pid_alive "$RUN/minio.pid" && echo "minio     up    127.0.0.1:$MINIO_PORT" || echo "minio     down"
}

reset() {
  down
  rm -rf "$DATA" "$RUN" "$LOGS"
  echo "Local data deleted."
}

case "${1:-}" in
  install | up | down | status | reset) "$1" ;;
  *) sed -n '2,13p' "$0"; exit 2 ;;
esac
