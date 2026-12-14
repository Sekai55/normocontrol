# --- Этап 1: сборка статики ----------------------------------------------
FROM node:20-alpine AS build

WORKDIR /app

# package-lock.json копируется вместе с package.json, иначе npm install
# игнорирует lock-файл и сборки невоспроизводимы. npm ci ставит строго
# по lock-файлу.
COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build


# --- Этап 2: раздача статики ---------------------------------------------
FROM nginx:1.29-alpine

LABEL org.opencontainers.image.title="Нормоконтроль документов Word — frontend" \
      org.opencontainers.image.description="Статика React SPA и reverse proxy к backend" \
      org.opencontainers.image.authors="Sekai55" \
      org.opencontainers.image.source="https://github.com/Sekai55/normocontrol" \
      org.opencontainers.image.licenses="MIT"

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80

# wget (busybox) есть в nginx:alpine — отдельная установка не нужна
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1/ || exit 1
