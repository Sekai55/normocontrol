"""
Конфигурация приложения.

Настройки читаются из переменных окружения / файла .env через Pydantic Settings.
Настройки LLM, заданные здесь, являются "стартовыми" — фактически действующие
значения могут быть переопределены через БД (см. crud.get_llm_settings) и
изменяются через PUT /api/llm/settings без перезапуска контейнера.
"""
from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # База данных
    database_url: str = "sqlite:///./data/app.db"

    # Директории для файлов
    upload_dir: str = "./data/uploads"
    fixed_dir: str = "./data/fixed"

    # Опциональный ИИ-анализ (значения по умолчанию, если в БД ещё нет настроек)
    enable_llm_analysis: bool = False
    llm_base_url: str = "http://localhost:11434/v1"
    llm_api_key: str = "ollama"
    llm_model_name: str = "qwen2.5:7b"
    llm_timeout: int = 30

    # CORS: список разрешённых origin через запятую
    cors_origins: str = "http://localhost:5173,http://localhost:3000"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
