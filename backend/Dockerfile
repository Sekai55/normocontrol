# --- Этап 1: сборка колёс -------------------------------------------------
# build-essential нужен только здесь (на случай, если у какой-то
# транзитивной зависимости нет готового wheel под cp311/manylinux),
# в итоговый образ он не попадает.
FROM python:3.15-slim AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY requirements.txt .
RUN pip wheel --wheel-dir /wheels -r requirements.txt


# --- Этап 2: runtime ------------------------------------------------------
FROM python:3.15-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATABASE_URL=sqlite:////app/data/app.db

LABEL org.opencontainers.image.title="Нормоконтроль документов Word — backend" \
      org.opencontainers.image.description="FastAPI-сервис проверки и автоисправления .docx" \
      org.opencontainers.image.authors="Sekai55" \
      org.opencontainers.image.source="https://github.com/Sekai55/normocontrol" \
      org.opencontainers.image.licenses="MIT"

WORKDIR /app

# Установка только из собранных колёс: сети и компилятора в этом слое нет
COPY --from=builder /wheels /wheels
COPY requirements.txt .
RUN pip install --no-cache-dir --no-index --find-links=/wheels -r requirements.txt \
    && rm -rf /wheels

COPY app ./app

# Каталог для SQLite и файлов заданий. Владелец — непривилегированный
# пользователь: compose монтирует сюда именованный том, и Docker переносит
# права каталога из образа на пустой том (см. README про уже существующий том).
RUN groupadd --system app \
    && useradd --system --gid app --home-dir /app --shell /usr/sbin/nologin app \
    && mkdir -p /app/data/uploads /app/data/fixed \
    && chown -R app:app /app

USER app

EXPOSE 8000

# curl в slim-образе нет, а python есть всегда
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3).status == 200 else 1)"

# --proxy-headers/--forwarded-allow-ips: за nginx-прокси uvicorn иначе видит
# адрес контейнера-прокси вместо клиента и считает схему http.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
