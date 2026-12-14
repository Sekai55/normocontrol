# Развёртывание в локальной сети

Схема: **Caddy (HTTPS с внутренним CA) → nginx фронтенда → backend**.
Наружу открыты только 80/443; SQLite живёт на именованном томе `backend-data`.

Краткий обзор проекта — в [README](../README.md).

## Требования

- Linux-сервер с Docker Engine 24+ и Compose v2 (проверка: `docker compose version`);
- свободные порты 80/443 (если на хосте уже стоит системный nginx/apache — сначала
  остановите его или измените `HTTP_PORT`/`HTTPS_PORT` в `.env`);
- имя, по которому приложение будет открываться (`normocontrol.lan`) либо IP сервера;
- опционально — Ollama на этом же сервере.

Установка Docker (Ubuntu/Debian):

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"   # затем перелогиниться
```

Firewall (доступ только из локальной сети):

```bash
sudo ufw allow from 192.168.0.0/16 to any port 80 proto tcp
sudo ufw allow from 192.168.0.0/16 to any port 443 proto tcp
```

## 1. Код и настройки

```bash
# git clone <repo> /opt/normocontrol    (или rsync/scp каталога проекта)
cd /opt/normocontrol
cp .env.example .env
nano .env      # как минимум APP_DOMAIN
```

`APP_DOMAIN` может быть как hostname, так и IP-адресом. Для hostname клиенты
должны его резолвить: либо запись на локальном DNS (роутер/dnsmasq/AD), либо
строка в `hosts` на каждой машине:

```
192.168.1.10  normocontrol.lan
```

## 2. Первый запуск

```bash
docker compose up -d --build
docker compose ps        # все три сервиса должны быть healthy/running
```

Проверка: `curl -k https://normocontrol.lan/api/health` → `{"status":"ok"}`.
HTTP автоматически редиректит на HTTPS.

## 3. Доверие корневому сертификату (один раз на клиента)

Без этого браузер покажет предупреждение «сертификат не является доверенным».
Сертификат подписан внутренним CA Caddy, он хранится в томе `caddy-data`.

```bash
docker compose exec -T caddy cat /data/caddy/pki/authorities/local/root.crt > caddy-root.crt
```

Установка на клиентах:

| ОС | Команда |
|---|---|
| Windows (PowerShell от админа) | `certutil -addstore -f Root .\caddy-root.crt` |
| Ubuntu/Debian | `sudo cp caddy-root.crt /usr/local/share/ca-certificates/normocontrol-caddy.crt && sudo update-ca-certificates` |
| macOS | `sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain caddy-root.crt` |

> Firefox по умолчанию использует собственное хранилище сертификатов
> (Настройки → Приватность и защита → Сертификаты → Просмотр сертификатов →
> «Центры сертификации» → Импорт).
>
> Том `caddy-data` удалять нельзя: вместе с ним пропадёт ключ CA, и сертификат
> придётся заново устанавливать на всех клиентах. `backup.sh` копирует
> корневой сертификат автоматически, а `./backup.sh --with-caddy` — ещё и том целиком.

## 4. Ollama на том же сервере (опционально)

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:7b      # или другая модель из .env
```

По умолчанию Ollama слушает только `127.0.0.1`, а backend обращается к ней
через `host.docker.internal`, то есть по адресу хоста — поэтому нужно разрешить
прослушивание:

```bash
sudo systemctl edit ollama
```

```ini
[Service]
Environment="OLLAMA_HOST=0.0.0.0:11434"
```

```bash
sudo systemctl restart ollama
```

И закрыть порт от всей сети, оставив только docker-подсети:

```bash
sudo ufw deny 11434/tcp
sudo ufw insert 1 allow from 172.16.0.0/12 to any port 11434 proto tcp
```

Проверка — страница «Настройки ИИ» → «Проверить соединение» (или
`curl -X POST https://normocontrol.lan/api/llm/test`). Настройки из `.env`
применяются один раз, при первой инициализации; дальше их можно менять в UI
без перезапуска контейнеров.

`LLM_TIMEOUT` (по умолчанию 120 с) ограничивает один запрос к модели и не должен
превышать `proxy_read_timeout` в `frontend/nginx.conf` (300 с).

## 5. Обновление

```bash
./deploy.sh                  # бэкап БД + git pull + сборка + перезапуск
./deploy.sh --no-pull        # если файлы копируются вручную (rsync/scp)
./deploy.sh --no-backup      # если бэкап делается отдельно
```

Вручную то же самое:

```bash
docker compose build --pull
docker compose up -d --remove-orphans
docker image prune -f
```

> В проекте нет миграций (Alembic не подключён). При изменении схемы БД старый
> том придётся удалить: `docker compose down -v` — **это удаляет БД**. Поэтому
> `deploy.sh` по умолчанию делает резервную копию перед обновлением.

## 6. Резервное копирование

```bash
chmod +x deploy.sh backup.sh
crontab -e
```

```cron
0 3 * * * /opt/normocontrol/backup.sh >> /var/log/normocontrol-backup.log 2>&1
```

Копии складываются в `./backups` (SQLite-дамп через backup API, консистентен
даже во время записи), хранятся последние 14 (`KEEP=30 ./backup.sh` — изменить).

Восстановление:

```bash
docker compose stop backend
gunzip -c backups/app-20260101-030000.db.gz > /tmp/app.db
docker compose cp /tmp/app.db backend:/app/data/app.db
docker compose exec -u root backend chown app:app /app/data/app.db
docker compose start backend
```

## 7. Что публикуется наружу

| Порт | Сервис | Доступ |
|---|---|---|
| 80 | Caddy | только редирект на HTTPS |
| 443 | Caddy | приложение (`/`), API (`/api/`), Swagger (`/docs`) |
| 8000 | backend | **не публикуется** — только внутри docker-сети |
| 11434 | Ollama | слушает хост, доступ только из docker-подсетей |

CORS для штатной работы не нужен: все запросы same-origin через Caddy/nginx.
Переменная `CORS_ORIGINS` нужна только для прямого доступа к backend при отладке.

## 8. Типовые проблемы

| Симптом | Причина и решение |
|---|---|
| `502 Bad Gateway` | backend не прошёл healthcheck: `docker compose ps`, `docker compose logs backend --tail 100` |
| `504 Gateway Time-out` на ИИ-проверке | модель не успела ответить: увеличьте `LLM_TIMEOUT` (но меньше 300 с) или используйте модель поменьше |
| `413 Request Entity Too Large` | документ больше 50 МБ — поднимите `client_max_body_size` в `frontend/nginx.conf` и пересоберите frontend |
| Браузер: «сертификат не является доверенным» | не установлен корневой CA (шаг 3) или удалён том `caddy-data` |
| `Caddy` не стартует, порт занят | на хосте работает nginx/apache: остановите его или задайте `HTTP_PORT`/`HTTPS_PORT` |
| `connect ECONNREFUSED 127.0.0.1:11434` / «ИИ-анализ недоступен» | Ollama слушает только loopback: `OLLAMA_HOST=0.0.0.0` (шаг 4) |
| `sqlite3.OperationalError: attempt to write a readonly database` | том `backend-data` создан прошлым запуском от root: `docker compose exec -u root backend chown -R app:app /app/data` |
| Страница `/docs` пустая | Swagger UI подгружает JS с CDN — нужен доступ в интернет у клиента; API при этом работает |
| `./deploy.sh: /usr/bin/env: 'bash\r'` | файл сохранён с CRLF: `sed -i 's/\r$//' deploy.sh backup.sh` или `git config core.autocrlf input` |

