"""
Слой доступа к данным (CRUD) для профилей нормоконтроля и настроек LLM.
"""
import copy
from typing import List, Optional
from sqlalchemy.orm import Session

from app import models, schemas


# ---------------------------------------------------------------------------
# Профили
# ---------------------------------------------------------------------------

def get_profiles(db: Session) -> List[models.Profile]:
    return db.query(models.Profile).order_by(models.Profile.id).all()


def get_profile(db: Session, profile_id: int) -> Optional[models.Profile]:
    return db.query(models.Profile).filter(models.Profile.id == profile_id).first()


def get_profile_by_name(db: Session, name: str) -> Optional[models.Profile]:
    return db.query(models.Profile).filter(models.Profile.name == name).first()


def create_profile(db: Session, data: schemas.ProfileCreate, is_builtin: bool = False) -> models.Profile:
    profile = models.Profile(**data.model_dump(), is_builtin=is_builtin)
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def update_profile(db: Session, profile: models.Profile, data: schemas.ProfileUpdate) -> models.Profile:
    for key, value in data.model_dump().items():
        setattr(profile, key, value)
    db.commit()
    db.refresh(profile)
    return profile


def delete_profile(db: Session, profile: models.Profile) -> None:
    db.delete(profile)
    db.commit()


def duplicate_profile(db: Session, profile: models.Profile) -> models.Profile:
    base_name = f"{profile.name} (копия)"
    new_name = base_name
    counter = 2
    while get_profile_by_name(db, new_name):
        new_name = f"{base_name} {counter}"
        counter += 1

    data = schemas.ProfileCreate(
        name=new_name,
        description=profile.description,
        font_name=profile.font_name,
        font_size=profile.font_size,
        line_spacing=profile.line_spacing,
        first_line_indent_cm=profile.first_line_indent_cm,
        alignment=profile.alignment,
        space_after_pt=profile.space_after_pt,
        margin_left_cm=profile.margin_left_cm,
        margin_right_cm=profile.margin_right_cm,
        margin_top_cm=profile.margin_top_cm,
        margin_bottom_cm=profile.margin_bottom_cm,
        heading_style=profile.heading_style,
        heading_font=profile.heading_font,
        heading_size=profile.heading_size,
        heading_alignment=profile.heading_alignment,
    )
    new_profile = create_profile(db, data, is_builtin=False)
    if profile.extended_rules:
        # Копия должна сохранить структурные правила (титульный лист, главы,
        # листинги и т.д.), иначе дубликат "терял" бы расширенный профиль
        new_profile.extended_rules = copy.deepcopy(profile.extended_rules)
        db.commit()
        db.refresh(new_profile)
    return new_profile


def seed_default_profiles(db: Session, profiles_data: List[dict]) -> None:
    """Создаёт предустановленные профили из YAML (плоский формат), если их ещё нет в БД."""
    for item in profiles_data:
        if not get_profile_by_name(db, item["name"]):
            data = schemas.ProfileCreate(**{k: v for k, v in item.items()})
            create_profile(db, data, is_builtin=True)


def seed_extended_profile(db: Session, name: str, flat_data: dict, extended_rules: dict) -> None:
    """
    Создаёт (если ещё нет) профиль с полным расширенным набором правил —
    используется для профилей вида "СТО вуза" (кр_bgpu, vkbr_bgpu и т.п.),
    где помимо шрифта/абзаца/полей есть титульный лист, структура работы,
    список источников, приложения и т.д.
    """
    existing = get_profile_by_name(db, name)
    if existing:
        # Встроенные профили — "источник истины" в YAML: при каждом старте
        # подтягиваем актуальные правила, чтобы исправления профилей доходили
        # до тех, у кого база уже создана. Чтобы настроить профиль под себя,
        # его нужно продублировать — копия (is_builtin=False) не перезаписывается.
        if existing.is_builtin:
            for key, value in schemas.ProfileCreate(name=name, **flat_data).model_dump().items():
                setattr(existing, key, value)
            existing.extended_rules = extended_rules
            db.commit()
        return
    data = schemas.ProfileCreate(name=name, **flat_data)
    profile = models.Profile(**data.model_dump(), is_builtin=True, extended_rules=extended_rules)
    db.add(profile)
    db.commit()
    db.refresh(profile)


# ---------------------------------------------------------------------------
# Расширенные правила профиля
# ---------------------------------------------------------------------------

def get_extended_rules(db: Session, profile: models.Profile) -> Optional[dict]:
    return profile.extended_rules


def update_extended_rules(db: Session, profile: models.Profile, extended_rules: Optional[dict]) -> models.Profile:
    profile.extended_rules = extended_rules
    db.commit()
    db.refresh(profile)
    return profile


# ---------------------------------------------------------------------------
# Настройки LLM
# ---------------------------------------------------------------------------

def get_llm_settings(db: Session) -> models.LLMSettings:
    settings_row = db.query(models.LLMSettings).filter(models.LLMSettings.id == 1).first()
    if not settings_row:
        # Инициализация из .env при первом запуске
        from app.config import get_settings
        cfg = get_settings()
        settings_row = models.LLMSettings(
            id=1,
            enabled=cfg.enable_llm_analysis,
            base_url=cfg.llm_base_url,
            api_key=cfg.llm_api_key,
            model_name=cfg.llm_model_name,
            provider_label="По умолчанию (.env)",
        )
        db.add(settings_row)
        db.commit()
        db.refresh(settings_row)
    return settings_row


def update_llm_settings(db: Session, data: schemas.LLMSettingsIn) -> models.LLMSettings:
    settings_row = get_llm_settings(db)
    settings_row.enabled = data.enabled
    settings_row.base_url = data.base_url
    settings_row.api_key = data.api_key
    settings_row.model_name = data.model_name
    settings_row.provider_label = data.provider_label or settings_row.provider_label
    db.commit()
    db.refresh(settings_row)
    return settings_row
