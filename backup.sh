#!/usr/bin/env bash
#
# Резервное копирование данных приложения:
#   ./backup.sh                 # SQLite + корневой сертификат Caddy
#   ./backup.sh --with-caddy    # дополнительно весь том caddy-data (CA + ключи)
#
# Переменные окружения:
#   BACKUP_DIR — куда складывать копии (по умолчанию ./backups)
#   KEEP       — сколько последних копий БД хранить (по умолчанию 14)
#
# Бэкап БД делается через sqlite3 backup API внутри контейнера, а не
# копированием файла: копия консистентна даже при записи в момент бэкапа.
#
set -euo pipefail

cd "$(dirname "$0")"

BACKUP_DIR="${BACKUP_DIR:-$(pwd)/backups}"
KEEP="${KEEP:-14}"

WITH_CADDY=0
if [[ "${1:-}" == "--with-caddy" ]]; then
  WITH_CADDY=1
elif [[ $# -gt 0 ]]; then
  echo "Неизвестный аргумент: $1 (допустимо: --with-caddy)" >&2
  exit 1
fi

COMPOSE=(docker compose)
mkdir -p "$BACKUP_DIR/certs"

if ! "${COMPOSE[@]}" ps --status running --services 2>/dev/null | grep -qx backend; then
  echo "Контейнер backend не запущен — бэкапить нечего." >&2
  exit 1
fi

ts="$(date +%Y%m%d-%H%M%S)"

echo "==> Бэкап SQLite"
"${COMPOSE[@]}" exec -T backend python - "$ts" <<'PY'
import pathlib
import sqlite3
import sys

ts = sys.argv[1]
out_dir = pathlib.Path("/app/data/backups")
out_dir.mkdir(parents=True, exist_ok=True)
dst_path = out_dir / f"app-{ts}.db"

src = sqlite3.connect("/app/data/app.db")
dst = sqlite3.connect(dst_path)
with dst:
    src.backup(dst)
dst.close()
src.close()
print(dst_path)
PY

container="$("${COMPOSE[@]}" ps -q backend)"
docker cp "$container:/app/data/backups/app-$ts.db" "$BACKUP_DIR/app-$ts.db"
"${COMPOSE[@]}" exec -T backend rm -f "/app/data/backups/app-$ts.db"
gzip -f "$BACKUP_DIR/app-$ts.db"
echo "    сохранено: $BACKUP_DIR/app-$ts.db.gz"

echo "==> Экспорт корневого сертификата Caddy"
if "${COMPOSE[@]}" ps --status running --services 2>/dev/null | grep -qx caddy; then
  "${COMPOSE[@]}" exec -T caddy cat /data/caddy/pki/authorities/local/root.crt \
    > "$BACKUP_DIR/certs/caddy-root.crt"
  echo "    сохранено: $BACKUP_DIR/certs/caddy-root.crt"
else
  echo "    контейнер caddy не запущен, пропущено"
fi

if [[ $WITH_CADDY -eq 1 ]]; then
  echo "==> Бэкап тома caddy-data (CA и сертификаты)"
  "${COMPOSE[@]}" exec -T caddy tar czf - -C /data . > "$BACKUP_DIR/caddy-data-$ts.tgz"
  echo "    сохранено: $BACKUP_DIR/caddy-data-$ts.tgz"
fi

echo "==> Ротация (оставляем $KEEP последних копий БД)"
ls -1t "$BACKUP_DIR"/app-*.db.gz 2>/dev/null \
  | tail -n "+$((KEEP + 1))" \
  | xargs -r rm -f

echo "Готово."
