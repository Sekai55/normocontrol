<div align="center">

<img src="docs/banner.svg" alt="Нормоконтроль документов Word" width="100%">

<h1>Нормоконтроль документов Word</h1>

<p><strong>Проверка и автоисправление оформления <code>.docx</code> по ГОСТ и вузовским СТО</strong><br>
формальные правила, структура работы, список источников и опциональный
семантический анализ через LLM.</p>

<p>
  <a href="https://github.com/Sekai55/normocontrol/actions/workflows/ci.yml"><img src="https://github.com/Sekai55/normocontrol/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-22c55e?style=flat-square" alt="License: MIT"></a>
  <a href="backend/requirements.txt"><img src="https://img.shields.io/badge/python-3.11-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11"></a>
  <a href="backend/app/main.py"><img src="https://img.shields.io/badge/FastAPI-0.111-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI"></a>
  <a href="frontend/package.json"><img src="https://img.shields.io/badge/React-18-61DAFB?style=flat-square&logo=react&logoColor=black" alt="React 18"></a>
  <a href="docker-compose.yml"><img src="https://img.shields.io/badge/docker-compose-2496ED?style=flat-square&logo=docker&logoColor=white" alt="Docker Compose"></a>
</p>

<p>
  <a href="#возможности">Возможности</a> ·
  <a href="#быстрый-старт">Быстрый старт</a> ·
  <a href="#api">API</a> ·
  <a href="#настройка">Настройка</a> ·
  <a href="#документация">Документация</a> ·
  <a href="#развёртывание">Развёртывание</a>
</p>

</div>

---

## О проекте

Студент или сотрудник загружает `.docx`, выбирает профиль требований и получает
отчёт: что именно не соответствует оформлению, в каком абзаце и как это должно
выглядеть. Кнопка «Исправить» возвращает готовый файл с приведёнными шрифтами,
интервалами, отступами и полями — без ручного переформатирования.

Проект вырос из реальной задачи нормоконтроля курсовых и выпускных работ БГПУ
(СТО 7.3-2.5.02-2023) и поддерживает как простые профили «шрифт/абзац/поля»,
так и расширенные — с титульным листом, обязательными разделами, оформлением
приложений и проверкой списка источников по ГОСТ Р 7.0.100-2018.

Формальные проверки работают всегда и **не требуют внешних API**. ИИ-анализ
включается опционально и при недоступности модели не ломает проверку — в отчёт
просто добавляется предупреждение.

## Возможности

| Возможность | Что делает |
|---|---|
| **Формальные проверки** | шрифт и размер, межстрочный интервал, отступ первой строки, выравнивание, интервал после абзаца, поля страницы |
| **Структура работы** | обязательные разделы, регистр и центрирование заголовков, отсутствие точки и подчёркивания, буквенная нумерация приложений |
| **Список источников** | каждая запись проверяется отдельно: нумерация, «Фамилия, И. О.», разделители, «Город : Издательство, Год», объём, ISBN/ISSN, `URL :` и дата обращения, алфавитный порядок |
| **Автоисправление** | готовый `.docx` на выходе: форматирование применяется по правилам профиля, титульный лист, бланки ЗАДАНИЕ/РЕФЕРАТ и листинги кода не затрагиваются |
| **Панель «Структура и сведения»** | дерево заголовков с фильтрацией отчёта по разделу, статистика документа, используемые шрифты, непринятые правки и комментарии |
| **Профили** | CRUD и дублирование через UI, встроенные профили из YAML, расширенные правила для конкретного вуза/стандарта |
| **ИИ-анализ (опционально)** | любая модель с OpenAI-совместимым API: Ollama, GigaChat, YandexGPT, Groq, OpenRouter и др. |

## Стек

- **Backend** — Python 3.11, FastAPI, SQLAlchemy + SQLite, python-docx, Pydantic Settings
- **Frontend** — React 18, TypeScript, Vite, TailwindCSS
- **Инфраструктура** — Docker Compose: Caddy (HTTPS с внутренним CA) → nginx → uvicorn

## Быстрый старт

```bash
git clone https://github.com/Sekai55/normocontrol.git
cd normocontrol
cp .env.example .env          # указать APP_DOMAIN, при необходимости — Ollama
docker compose up -d --build
```

Приложение открывается по `https://APP_DOMAIN` (по умолчанию —
`https://normocontrol.lan`). Сертификат подписан собственным CA Caddy: чтобы
браузер не показывал предупреждение, один раз установите корневой сертификат на
клиенте — команды для Windows, Linux и macOS есть в
[инструкции по развёртыванию](docs/deployment.md#3-доверие-корневому-сертификату-один-раз-на-клиента).

При первом запуске backend создаёт SQLite-базу и загружает четыре профиля:
два базовых (ГОСТ, внутренний стандарт) и два расширенных (КР и ВКБР БГПУ).

Для разработки без Caddy и TLS:

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up backend frontend
# frontend: http://localhost:3000 · Swagger: http://127.0.0.1:8000/docs
```

## Как это работает

```mermaid
flowchart LR
    U([Пользователь]) -->|HTTPS| C[Caddy<br/>внутренний CA]
    C --> N[nginx<br/>React SPA]
    N -->|/api| B[FastAPI<br/>python-docx]
    B --> DB[(SQLite<br/>backend-data)]
    B -.->|опционально| L[LLM<br/>Ollama / OpenAI-совместимый API]
```

1. Файл разбирается `python-docx`; каждый абзац классифицируется — титульный
   лист, оглавление, структурный заголовок, глава, подпись таблицы/рисунка,
   листинг, обычный текст.
2. Для своего класса абзаца применяются соответствующие правила профиля —
   поэтому правила основного текста не «портят» титульный лист и бланки.
3. Результаты группируются в отчёт: формальные ошибки, структурные требования,
   список источников, семантические замечания.
4. «Исправить» записывает исправленное форматирование в копию документа.

Подробное описание правил и эвристик — в [docs/analysis.md](docs/analysis.md).

## API

Все эндпоинты доступны по префиксу `/api`, интерактивная документация —
`https://APP_DOMAIN/docs`.

| Метод | Путь | Назначение |
|---|---|---|
| `GET` | `/api/health` | проверка готовности (используется healthcheck) |
| `GET` | `/api/profiles` | список профилей |
| `POST` | `/api/profiles` | создать профиль |
| `GET` | `/api/profiles/{id}` | получить профиль |
| `PUT` | `/api/profiles/{id}` | обновить профиль |
| `DELETE` | `/api/profiles/{id}` | удалить профиль |
| `POST` | `/api/profiles/{id}/duplicate` | дублировать профиль |
| `GET` / `PUT` | `/api/profiles/{id}/extended` | расширенные правила профиля |
| `POST` | `/api/analyze` | полная проверка (правила + ИИ, если включён) |
| `POST` | `/api/analyze/rules-only` | только формальные проверки |
| `POST` | `/api/document/info` | схема документа и справка о нём |
| `POST` | `/api/fix` | автоисправление, возвращает `.docx` |
| `GET` | `/api/llm/status` | состояние ИИ-анализа |
| `POST` | `/api/llm/test` | тест соединения с моделью |
| `GET` / `PUT` | `/api/llm/settings` | настройки ИИ (хранятся в БД) |

Эндпоинты анализа принимают `multipart/form-data`: `file` (`.docx`) и
`profile_id`.

Пример ответа `/api/analyze`:

```json
{
  "formal_issues": [
    {"paragraph": 3, "type": "font_size", "current": "12.0", "expected": "14.0",
     "excerpt": "Введение", "section": "ВВЕДЕНИЕ"}
  ],
  "structural_issues": [],
  "references": null,
  "semantic_issues": [
    {"paragraph": 5, "type": "semantic", "severity": "medium",
     "message": "Термин употреблён непоследовательно", "suggestion": "…"}
  ],
  "warnings": []
}
```

## Настройка

Все параметры задаются в `.env` (шаблон — [.env.example](.env.example)):

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `APP_DOMAIN` | `normocontrol.lan` | имя или IP, по которому открывается приложение |
| `HTTP_PORT` / `HTTPS_PORT` | `80` / `443` | порты на хосте |
| `ENABLE_LLM_ANALYSIS` | `false` | включить семантический анализ |
| `LLM_BASE_URL` | `http://host.docker.internal:11434/v1` | OpenAI-совместимый эндпоинт |
| `LLM_API_KEY` | `ollama` | ключ провайдера |
| `LLM_MODEL_NAME` | `qwen2.5:7b` | название модели |
| `LLM_TIMEOUT` | `120` | таймаут одного запроса к модели, с |
| `CORS_ORIGINS` | пусто | нужен только для прямого доступа к API |
| `TZ` | `Europe/Moscow` | часовой пояс контейнеров |

Настройки LLM, заданные в `.env`, применяются при первой инициализации, дальше
их можно менять на странице «Настройки ИИ» без перезапуска.

## Развёртывание

Полная инструкция для локальной сети — [docs/deployment.md](docs/deployment.md):
DNS/hosts, доверие сертификату, Ollama, firewall, обновление, бэкапы и
диагностика.

```bash
./deploy.sh          # бэкап БД → обновление исходников → сборка → перезапуск
./backup.sh          # дамп SQLite + экспорт корневого сертификата
```

Наружу открыты только 80/443, backend не публикует порт. Данные лежат в
именованном томе `backend-data`.

## Разработка

```bash
# backend
cd backend
python -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload                      # http://127.0.0.1:8000/docs

# frontend
cd frontend
npm ci
npm run dev                                        # http://localhost:5173
```

Vite проксирует `/api` на `http://localhost:8000` (см. `frontend/vite.config.ts`).

## Документация

| Документ | Содержимое |
|---|---|
| [docs/analysis.md](docs/analysis.md) | профили, классификация абзацев, правила проверки, список источников, панель «Структура и сведения» |
| [docs/llm.md](docs/llm.md) | включение ИИ-анализа, провайдеры, особенности GigaChat |
| [docs/deployment.md](docs/deployment.md) | развёртывание в локальной сети, HTTPS с внутренним CA, Ollama, бэкапы |
| [docs/troubleshooting.md](docs/troubleshooting.md) | разбор неочевидных проблем и история исправлений |
| [CONTRIBUTING.md](CONTRIBUTING.md) | как запустить, что проверить перед PR |

## Структура проекта

```text
normocontrol/
├── backend/
│   ├── app/
│   │   ├── main.py               # FastAPI: все эндпоинты
│   │   ├── config.py             # настройки из .env
│   │   ├── models.py             # SQLAlchemy: Profile, LLMSettings
│   │   ├── schemas.py            # Pydantic-схемы
│   │   ├── crud.py               # доступ к данным, сидинг профилей
│   │   ├── database.py           # engine/session (SQLite)
│   │   ├── docx_utils.py         # классификация абзацев, чтение, автоисправление
│   │   ├── document_info.py      # дерево заголовков и справка о документе
│   │   ├── analyzers/
│   │   │   ├── rule_based.py     # формальные проверки
│   │   │   ├── structural_rules.py
│   │   │   ├── references_checker.py
│   │   │   ├── llm_analyzer.py   # OpenAI-совместимый клиент + GigaChat
│   │   │   └── pipeline.py       # оркестрация и graceful fallback
│   │   └── profiles/             # YAML-профили (ГОСТ, КР и ВКБР БГПУ)
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── pages/                # Анализ, Профили, Настройки ИИ
│   │   ├── components/           # отчёт, панели, формы
│   │   └── api/client.ts
│   ├── Dockerfile
│   └── nginx.conf
├── docs/                         # подробная документация
├── .github/                      # CI и шаблоны issues
├── docker-compose.yml            # Caddy + frontend + backend
├── docker-compose.dev.yml        # разработка без TLS
├── Caddyfile                     # HTTPS с внутренним CA
├── deploy.sh / backup.sh
└── .env.example
```

## Ограничения

- Проверяются поля только первой секции документа.
- Точный объём в страницах и фактический номер страницы не проверяются —
  для этого нужен рендеринг в PDF/постраничный макет.
- Миграций БД нет (Alembic не подключён): при изменении схемы том
  `backend-data` пересоздаётся, поэтому `deploy.sh` делает бэкап перед обновлением.
- Встроенной аутентификации нет — приложение рассчитано на доверенную локальную
  сеть; при публикации в интернет добавьте авторизацию на уровне reverse proxy.

## Участие

Issues и pull requests приветствуются. Перед PR загляните в
[CONTRIBUTING.md](CONTRIBUTING.md).

## Лицензия

[MIT](LICENSE) © 2026 **Sekai55** — автор и мейнтейнер проекта.

<div align="center">
<sub>Сделано для тех, кто устал переставлять отступы вручную.</sub>
</div>
