"""
ORM-модели.

Profile хранит требования нормоконтроля в виде плоских полей (проще для
формы редактирования на фронтенде и для формальных проверок в python-docx).

LLMSettings — единственная строка настроек ИИ-анализа, которая может быть
изменена через API (PUT /api/llm/settings) без перезапуска приложения.
Значения из .env используются как значения по умолчанию при первом запуске.
"""
from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, JSON
from sqlalchemy.sql import func

from app.database import Base


class Profile(Base):
    __tablename__ = "profiles"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False, unique=True, index=True)
    description = Column(String, default="")

    # Шрифт основного текста
    font_name = Column(String, default="Times New Roman")
    font_size = Column(Float, default=14.0)  # пт

    # Абзац
    line_spacing = Column(Float, default=1.5)  # множитель межстрочного интервала
    first_line_indent_cm = Column(Float, default=1.25)  # см
    alignment = Column(String, default="justify")  # left|center|right|justify
    space_after_pt = Column(Float, default=0.0)  # пт

    # Поля страницы, см
    margin_left_cm = Column(Float, default=3.0)
    margin_right_cm = Column(Float, default=1.5)
    margin_top_cm = Column(Float, default=2.0)
    margin_bottom_cm = Column(Float, default=2.0)

    # Заголовки (опционально — если None/пусто, заголовки не проверяются отдельно)
    heading_style = Column(String, nullable=True)  # напр. "Heading 1"
    heading_font = Column(String, nullable=True)
    heading_size = Column(Float, nullable=True)
    heading_alignment = Column(String, nullable=True)

    is_builtin = Column(Boolean, default=False)  # предустановленный профиль

    # Полный расширенный профиль нормоконтроля (титульный лист, структура работы,
    # реферат/задание, нумерация страниц, оформление рисунков/таблиц/формул,
    # список источников, ссылки, приложения, требования к объёму и т.д.) —
    # хранится как есть, в формате исходного YAML/JSON-профиля (например, СТО вуза).
    # Часть этих правил проверяется structural_rules.py (см. analyzers), часть —
    # носит справочный характер и предназначена для отображения/ручной сверки,
    # так как не может быть проверена по одному .docx без рендеринга страниц
    # (например, точный номер страницы или итоговый объём в страницах).
    extended_rules = Column(JSON, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    @property
    def has_extended_rules(self) -> bool:
        return bool(self.extended_rules)


class LLMSettings(Base):
    """Единственная строка (id=1) с текущими настройками ИИ-анализа."""
    __tablename__ = "llm_settings"

    id = Column(Integer, primary_key=True, default=1)
    enabled = Column(Boolean, default=False)
    base_url = Column(String, default="http://localhost:11434/v1")
    api_key = Column(String, default="ollama")
    model_name = Column(String, default="qwen2.5:7b")
    provider_label = Column(String, default="Ollama (локально)")
