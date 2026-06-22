#!/usr/bin/env bash
set -euo pipefail

# Localizacao da raiz do repositorio no servidor. Ajustar se necessario.
APP_DIR="${APP_DIR:-/home/deploy/apps/platform/Code}"
REPO_DIR="${REPO_DIR:-$APP_DIR}"

ENV_FILE="deploy/.env.prod"
COMPOSE_FILE="deploy/compose.prod.yml"
BACKUP_DIR="/opt/backups/postgres"
RETENTION_DAYS=7

log() {
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*"
}

read_env_var() {
  local key="$1" file="$2" value
  value=$(grep -E "^${key}=" "$file" | tail -n1 | cut -d= -f2-)
  value="${value%\"}"; value="${value#\"}"
  value="${value%\'}"; value="${value#\'}"
  printf '%s' "$value"
}

cd "$REPO_DIR"

if [[ ! -f "$ENV_FILE" ]]; then
  log "ERRO: $ENV_FILE nao encontrado em $REPO_DIR" >&2
  exit 1
fi

DB_USER=$(read_env_var DJANGO_DB_USER "$ENV_FILE")
DB_NAME=$(read_env_var DJANGO_DB_NAME "$ENV_FILE")

if [[ -z "$DB_USER" || -z "$DB_NAME" ]]; then
  log "ERRO: DJANGO_DB_USER ou DJANGO_DB_NAME em falta em $ENV_FILE" >&2
  exit 1
fi

mkdir -p "$BACKUP_DIR"

TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="$BACKUP_DIR/backup_${TIMESTAMP}.sql"

log "A iniciar pg_dump -> $BACKUP_FILE"

if docker compose -f "$COMPOSE_FILE" exec -T db pg_dump -U "$DB_USER" -d "$DB_NAME" > "$BACKUP_FILE"; then
  SIZE=$(du -h "$BACKUP_FILE" | cut -f1)
  log "OK: backup gerado ($SIZE) em $BACKUP_FILE"
else
  rc=$?
  log "ERRO: pg_dump falhou (exit $rc)" >&2
  rm -f "$BACKUP_FILE"
  exit "$rc"
fi

DELETED=$(find "$BACKUP_DIR" -maxdepth 1 -name 'backup_*.sql' -type f -mtime +"$RETENTION_DAYS" -print -delete | wc -l)
log "Limpeza concluida: $DELETED backup(s) com mais de $RETENTION_DAYS dias removido(s)"

if command -v rclone >/dev/null 2>&1; then
  log "rclone detetado: a sincronizar $BACKUP_DIR -> gdrive:backups/postgres"
  if rclone sync "$BACKUP_DIR" gdrive:backups/postgres --min-age 1m; then
    log "OK: rclone sync concluido"
  else
    rc=$?
    log "AVISO: rclone sync falhou (exit $rc) — backup local mantido" >&2
  fi
else
  log "rclone nao instalado: a saltar sincronizacao remota"
fi

log "Backup concluido com sucesso"
