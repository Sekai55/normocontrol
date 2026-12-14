"""
Точка входа FastAPI-приложения "Нормоконтроль документов Word".

Регистрирует все API-эндпоинты:
- CRUD профилей нормоконтроля;
- анализ документа (полный и rules-only);
- автоисправление документа;
- статус/тест/настройки опционального ИИ-анализа.
"""
import os
import urllib.parse
from typing import Optional
import yaml
from fastapi import FastAPI, Depends, HTTPException, Request, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.orm import Session
from io import BytesIO

from app.config import get_settings
from app.database import Base, engine, get_db
from app import crud, schemas, docx_utils, document_info
from app.analyzers import pipeline
from app.analyzers.llm_analyzer import LLMAnalyzer, LLMAnalysisError

settings = get_settings()

# Создаём таблицы БД при старте (для простоты — без Alembic-миграций,
# т.к. проект рассчитан на docker-compose up "из коробки")
Base.metadata.create_all(bind=engine)

app = FastAPI(title="Нормоконтроль документов Word", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """
    Страховочная сетка: без явного обработчика любое непойманное исключение
    Starlette отдаёт как ПРОСТОЙ ТЕКСТ "Internal Server Error" (без JSON), а
    axios на фронтенде читает detail из JSON — в итоге вместо настоящей причины
    человек видел общую фразу "что-то пошло не так". Так уже случалось с
    конструктором LLMAnalyzer (см. llm_analyzer.py) и легко может повториться
    в другом месте — эта заглушка гарантирует, что тело ответа всегда JSON
    с текстом ошибки, даже если конкретный эндпоинт не обернул её сам.
    """
    return JSONResponse(status_code=500, content={"detail": f"{type(exc).__name__}: {exc}"})


def _load_full_profile_yaml(path: str) -> tuple[str, dict, dict]:
    """
    Разбирает "полный" YAML-профиль (см. profiles/kr_bgpu.yaml, vkbr_bgpu.yaml):
    возвращает (имя_профиля, плоские_поля_для_модели_Profile, весь_словарь_как_extended_rules).

    Сопоставление с плоской моделью Profile — best-effort: используется для
    того, чтобы базовые формальные проверки (шрифт/абзац/поля) работали сразу
    же, без ожидания полноценного UI-редактора расширенных правил.值 по
    умолчанию heading_style="Heading 1" — это допущение (в исходном YAML нет
    прямого указания на стиль Word для структурных заголовков).
    """
    with open(path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    p = raw.get("profile", {})
    font = raw.get("font", {})
    paragraph = raw.get("paragraph", {})
    margins = raw.get("page", {}).get("margins_cm", {})
    heading = raw.get("headings", {}).get("structural", {})

    flat = {
        "description": p.get("description", ""),
        "font_name": font.get("name", "Times New Roman"),
        "font_size": font.get("size", 14),
        "line_spacing": paragraph.get("line_spacing", 1.5),
        "first_line_indent_cm": paragraph.get("first_line_indent_cm", 1.25),
        "alignment": paragraph.get("alignment", "justify"),
        "space_after_pt": paragraph.get("space_after_pt", 0),
        "margin_left_cm": margins.get("left", 3.0),
        "margin_right_cm": margins.get("right", 1.5),
        "margin_top_cm": margins.get("top", 2.0),
        "margin_bottom_cm": margins.get("bottom", 2.0),
        "heading_style": "Heading 1",  # допущение, см. docstring
        "heading_font": heading.get("font_name", font.get("name", "Times New Roman")),
        "heading_size": heading.get("font_size", font.get("size", 14)),
        "heading_alignment": heading.get("alignment", "center"),
    }
    return p.get("name"), flat, raw


@app.on_event("startup")
def seed_profiles_on_startup():
    """Загружает предустановленные профили из YAML в БД, если их там ещё нет."""
    profiles_dir = os.path.join(os.path.dirname(__file__), "profiles")

    yaml_path = os.path.join(profiles_dir, "default_profiles.yaml")
    if os.path.exists(yaml_path):
        with open(yaml_path, "r", encoding="utf-8") as f:
            profiles_data = yaml.safe_load(f) or []
        db = next(get_db())
        try:
            crud.seed_default_profiles(db, profiles_data)
        finally:
            db.close()

    # Расширенные профили конкретных вузов/стандартов (титульный лист,
    # структура работы, список источников, приложения и т.д.)
    for filename in ("kr_bgpu.yaml", "vkbr_bgpu.yaml"):
        full_path = os.path.join(profiles_dir, filename)
        if not os.path.exists(full_path):
            continue
        name, flat, extended = _load_full_profile_yaml(full_path)
        if not name:
            continue
        db = next(get_db())
        try:
            crud.seed_extended_profile(db, name, flat, extended)
        finally:
            db.close()

    os.makedirs(settings.upload_dir, exist_ok=True)
    os.makedirs(settings.fixed_dir, exist_ok=True)


@app.get("/api/health")
def health_check():
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Профили нормоконтроля
# ---------------------------------------------------------------------------

@app.get("/api/profiles", response_model=list[schemas.ProfileOut])
def list_profiles(db: Session = Depends(get_db)):
    return crud.get_profiles(db)


@app.post("/api/profiles", response_model=schemas.ProfileOut)
def create_profile(data: schemas.ProfileCreate, db: Session = Depends(get_db)):
    if crud.get_profile_by_name(db, data.name):
        raise HTTPException(status_code=400, detail="Профиль с таким именем уже существует")
    return crud.create_profile(db, data)


@app.get("/api/profiles/{profile_id}", response_model=schemas.ProfileOut)
def get_profile(profile_id: int, db: Session = Depends(get_db)):
    profile = crud.get_profile(db, profile_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Профиль не найден")
    return profile


@app.put("/api/profiles/{profile_id}", response_model=schemas.ProfileOut)
def update_profile(profile_id: int, data: schemas.ProfileUpdate, db: Session = Depends(get_db)):
    profile = crud.get_profile(db, profile_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Профиль не найден")
    existing = crud.get_profile_by_name(db, data.name)
    if existing and existing.id != profile_id:
        raise HTTPException(status_code=400, detail="Профиль с таким именем уже существует")
    return crud.update_profile(db, profile, data)


@app.delete("/api/profiles/{profile_id}")
def delete_profile(profile_id: int, db: Session = Depends(get_db)):
    profile = crud.get_profile(db, profile_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Профиль не найден")
    crud.delete_profile(db, profile)
    return {"status": "deleted"}


@app.post("/api/profiles/{profile_id}/duplicate", response_model=schemas.ProfileOut)
def duplicate_profile(profile_id: int, db: Session = Depends(get_db)):
    profile = crud.get_profile(db, profile_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Профиль не найден")
    return crud.duplicate_profile(db, profile)


@app.get("/api/profiles/{profile_id}/extended", response_model=schemas.ExtendedRulesOut)
def get_profile_extended_rules(profile_id: int, db: Session = Depends(get_db)):
    """
    Возвращает полный расширенный профиль (титульный лист, структура работы,
    список источников, приложения и т.д.) как есть — справочно и для того,
    чтобы можно было при необходимости отредактировать его через PUT.
    """
    profile = crud.get_profile(db, profile_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Профиль не найден")
    return schemas.ExtendedRulesOut(profile_id=profile.id, extended_rules=profile.extended_rules)


@app.put("/api/profiles/{profile_id}/extended", response_model=schemas.ExtendedRulesOut)
def update_profile_extended_rules(profile_id: int, data: dict, db: Session = Depends(get_db)):
    """
    Заменяет расширенный профиль целиком. Принимает произвольный JSON-объект
    (структура — как в profiles/kr_bgpu.yaml / vkbr_bgpu.yaml), поскольку
    расширенные правила намеренно не типизированы жёстко: у разных вузов и
    стандартов состав полей отличается, а structural_rules.py читает только
    те ключи, которые умеет проверять, остальные использует как справочные.
    """
    profile = crud.get_profile(db, profile_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Профиль не найден")
    updated = crud.update_extended_rules(db, profile, data)
    return schemas.ExtendedRulesOut(profile_id=updated.id, extended_rules=updated.extended_rules)


# ---------------------------------------------------------------------------
# Анализ документа
# ---------------------------------------------------------------------------

async def _load_docx_and_profile(file: UploadFile, profile_id: int, db: Session):
    profile = crud.get_profile(db, profile_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Профиль не найден")
    if not file.filename.lower().endswith(".docx"):
        raise HTTPException(status_code=400, detail="Ожидается файл в формате .docx")

    content = await file.read()
    try:
        doc = docx_utils.load_document(content)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Не удалось прочитать документ: {exc}")

    return doc, profile


@app.post("/api/analyze", response_model=schemas.AnalyzeResult)
async def analyze_document(
    file: UploadFile = File(...),
    profile_id: int = Form(...),
    db: Session = Depends(get_db),
):
    doc, profile = await _load_docx_and_profile(file, profile_id, db)
    return pipeline.run_pipeline(db, doc, profile, rules_only=False)


@app.post("/api/analyze/rules-only", response_model=schemas.AnalyzeResult)
async def analyze_document_rules_only(
    file: UploadFile = File(...),
    profile_id: int = Form(...),
    db: Session = Depends(get_db),
):
    doc, profile = await _load_docx_and_profile(file, profile_id, db)
    return pipeline.run_pipeline(db, doc, profile, rules_only=True)

@app.post("/api/document/info", response_model=schemas.DocumentInfo)
async def get_document_info(
    file: UploadFile = File(...),
    profile_id: Optional[int] = Form(None),
    db: Session = Depends(get_db),
):
    """
    Схема документа (дерево заголовков) и подробная справка о нём — для боковых
    панелей интерфейса. Вызывается сразу после выбора файла, до проверки.
    profile_id необязателен: с профилем, у которого есть расширенные правила,
    дополнительно выводится список обязательных разделов и их наличие.
    """
    profile = None
    if profile_id is not None:
        profile = crud.get_profile(db, profile_id)
        if not profile:
            raise HTTPException(status_code=404, detail="Профиль не найден")
    if not (file.filename or "").lower().endswith(".docx"):
        raise HTTPException(status_code=400, detail="Ожидается файл в формате .docx")
    content = await file.read()
    try:
        doc = docx_utils.load_document(content)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Не удалось прочитать документ: {exc}")
    return document_info.build_document_info(content, file.filename, doc, profile)



# ---------------------------------------------------------------------------
# Автоисправление
# ---------------------------------------------------------------------------

@app.post("/api/fix")
async def fix_document(
    file: UploadFile = File(...),
    profile_id: int = Form(...),
    db: Session = Depends(get_db),
):
    doc, profile = await _load_docx_and_profile(file, profile_id, db)

    try:
        fixed_doc = docx_utils.apply_fixes(doc, profile)
        output_bytes = docx_utils.save_document_to_bytes(fixed_doc)
    except Exception as exc:
        # Не даём упасть в "голую" 500-ю без объяснения — фронтенд теперь
        # умеет показывать detail даже для responseType: "blob" (см. client.ts).
        raise HTTPException(status_code=500, detail=f"Не удалось исправить документ: {exc}")

    original_name = os.path.splitext(file.filename)[0]
    out_filename = f"{original_name}_fixed.docx"

    # ВАЖНО: имя файла почти всегда содержит кириллицу (например,
    # "Курсовая_работа.docx"), а HTTP-заголовки допускают только
    # ASCII/latin-1 — прямая подстановка кириллицы в filename="..."
    # вызывает UnicodeEncodeError и падает 500-й ошибкой именно здесь
    # (это и было причиной "Кнопка Исправить не работает"). Кодируем имя
    # по RFC 5987/6266: ASCII-заглушка в filename + percent-encoded UTF-8
    # в filename*, которую понимают все современные браузеры.
    ascii_fallback = "document_fixed.docx"
    quoted_filename = urllib.parse.quote(out_filename)

    return StreamingResponse(
        BytesIO(output_bytes),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{ascii_fallback}"; '
                f"filename*=UTF-8''{quoted_filename}"
            )
        },
    )


# ---------------------------------------------------------------------------
# ИИ-анализ: статус / тест соединения / настройки
# ---------------------------------------------------------------------------

@app.get("/api/llm/status", response_model=schemas.LLMStatus)
def llm_status(db: Session = Depends(get_db)):
    llm_settings = crud.get_llm_settings(db)
    if not llm_settings.enabled:
        return schemas.LLMStatus(
            enabled=False,
            provider=llm_settings.provider_label,
            model=llm_settings.model_name,
            available=False,
            detail="ИИ-анализ отключён в настройках",
        )
    try:
        analyzer = LLMAnalyzer(
            base_url=llm_settings.base_url,
            api_key=llm_settings.api_key,
            model_name=llm_settings.model_name,
            timeout=settings.llm_timeout,
        )
        analyzer.test_connection()
        available = True
        detail = None
    except LLMAnalysisError as exc:
        available = False
        detail = str(exc)
    except Exception as exc:  # pragma: no cover - страховка от непредвиденных ошибок SDK
        available = False
        detail = f"{type(exc).__name__}: {exc}"

    return schemas.LLMStatus(
        enabled=True,
        provider=llm_settings.provider_label,
        model=llm_settings.model_name,
        available=available,
        detail=detail,
    )


@app.post("/api/llm/test", response_model=schemas.LLMTestResult)
def llm_test(db: Session = Depends(get_db)):
    llm_settings = crud.get_llm_settings(db)
    try:
        analyzer = LLMAnalyzer(
            base_url=llm_settings.base_url,
            api_key=llm_settings.api_key,
            model_name=llm_settings.model_name,
            timeout=settings.llm_timeout,
        )
        analyzer.test_connection()
        return schemas.LLMTestResult(success=True, message="Соединение с LLM успешно установлено")
    except LLMAnalysisError as exc:
        return schemas.LLMTestResult(success=False, message=str(exc))
    except Exception as exc:  # pragma: no cover - страховка от непредвиденных ошибок SDK
        return schemas.LLMTestResult(success=False, message=f"{type(exc).__name__}: {exc}")


@app.put("/api/llm/settings", response_model=schemas.LLMSettingsOut)
def update_llm_settings(data: schemas.LLMSettingsIn, db: Session = Depends(get_db)):
    return crud.update_llm_settings(db, data)


@app.get("/api/llm/settings", response_model=schemas.LLMSettingsOut)
def get_llm_settings(db: Session = Depends(get_db)):
    return crud.get_llm_settings(db)
