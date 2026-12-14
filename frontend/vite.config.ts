import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Прокси /api на backend-контейнер во время локальной разработки (npm run dev).
// В production-сборке (Docker) запросы идут через тот же префикс /api,
// который nginx фронтенда проксирует на backend (см. frontend/nginx.conf).
export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
    },
  },
});
