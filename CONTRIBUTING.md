# Как участвовать в проекте

Спасибо за интерес! Ниже — минимальный набор сведений, чтобы правки было легко
проверить и принять.

## Запуск для разработки

```bash
# backend
cd backend
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload          # http://127.0.0.1:8000/docs

# frontend (в отдельном терминале)
cd frontend
npm ci
npm run dev                            # http://localhost:5173
```

Vite проксирует `/api` на `http://localhost:8000`.

Полный стек в контейнерах (без Caddy и TLS):

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up backend frontend
```

## Устройство проекта

| Где | Что |
|---|---|
| `backend/app/main.py` | маршруты FastAPI |
| `backend/app/analyzers/rule_based.py` | формальные проверки (шрифт, интервал, поля) |
| `backend/app/analyzers/structural_rules.py` | структура работы, заголовки, приложения |
| `backend/app/analyzers/references_checker.py` | проверка списка источников |
| `backend/app/docx_utils.py` | классификация абзацев, чтение с учётом стилей, автоисправление |
| `backend/app/document_info.py` | дерево заголовков и справка о документе |
| `backend/app/profiles/*.yaml` | встроенные профили (в т.ч. расширенные) |
| `frontend/src/pages/` | страницы «Анализ», «Профили», «Настройки ИИ» |
| `frontend/src/components/ReportTable.tsx` | отчёт и переводы типов замечаний |

Правила проверки описаны в [docs/analysis.md](docs/analysis.md), ИИ-часть —
в [docs/llm.md](docs/llm.md).

## Перед pull request

```bash
# frontend
cd frontend && npm ci && npm run build     # включает tsc -b

# compose и скрипты
cp .env.example .env
docker compose config > /dev/null
docker compose -f docker-compose.yml -f docker-compose.dev.yml config > /dev/null
bash -n deploy.sh backup.sh
```

Если меняется поведение проверки — приложите к описанию PR пример `.docx`
(обезличенный) и ожидаемый/фактический результат. Если меняется схема БД —
упомяните, что потребуется пересоздание тома `backend-data`.

## Стиль

- Python — PEP 8, 4 пробела, тип-хинты там, где это не усложняет чтение;
  комментарии объясняют «почему», а не «что».
- TypeScript/React — функциональные компоненты, хуки, 2 пробела.
- Новые типы замечаний (`type` в API) — технические идентификаторы; перевод для
  интерфейса добавляется в `ISSUE_TYPE_LABELS`/`SEVERITY_LABELS` в
  `frontend/src/components/ReportTable.tsx`.
- Сообщения коммитов — в повелительном наклонении, можно по-русски
  (`Добавить проверку висячего отступа`).

## Лицензия

Отправляя PR, вы соглашаетесь, что ваш вклад распространяется под
[лицензией MIT](LICENSE).
