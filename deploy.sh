#!/usr/bin/env bash
#
# Обновление приложения на сервере:
#   ./deploy.sh                 # бэкап + git pull + сборка + перезапуск
#   ./deploy.sh --no-backup     # без бэкапа БД
#   ./deploy.sh --no-pull       # без git pull (если файлы копируются rsync/scp)
#
set -euo pipefail

cd "$(dirname "$0")"

COMPOSE=(docker compose)
DO_PULL=1
DO_BACKUP=1

while [[ $# -gt 0 ]]; do
  case "$1" in
    --no-pull)   DO_PULL=0 ;;
    --no-backup) DO_BACKUP=0 ;;
    -h|--help)
      sed -n '2,10p' "$0"
      exit 0
      ;;
    *)
      echo "Неизвестный аргумент: $1 (см. --help)" >&2
      exit 1
      ;;
  esac
  shift
done

if [[ ! -f .env ]]; then
  echo "Нет файла .env. Выполните: cp .env.example .env и укажите APP_DOMAIN." >&2
  exit 1
fi

if [[ $DO_BACKUP -eq 1 ]]; then
  if "${COMPOSE[@]}" ps --status running --services 2>/dev/null | grep -qx backend; then
    echo "==> Резервная копия БД перед обновлением"
    if ! ./backup.sh; then
      echo "ВНИМАНИЕ: бэкап не удался (см. вывод выше). Продолжаем: ${0} --no-backup" >&2
    fi
  else
    echo "==> Приложение ещё не запущено, бэкап пропущен"
  fi
fi

if [[ $DO_PULL -eq 1 ]]; then
  if [[ -d .git ]]; then
    echo "==> git pull"
    git pull --ff-only
  else
    echo "==> Каталог не под git, обновление исходников пропущено"
  fi
fi

echo "==> Сборка образов"
"${COMPOSE[@]}" build --pull

echo "==> Запуск (пересоздаются только изменённые сервисы)"
"${COMPOSE[@]}" up -d --remove-orphans

echo "==> Чистка неиспользуемых образов"
docker image prune -f >/dev/null

echo "==> Состояние"
"${COMPOSE[@]}" ps

echo
echo "Готово. Проверка: curl -k https://$(grep -E '^APP_DOMAIN=' .env | cut -d= -f2)/api/health"
