"""
Pydantic-схемы для валидации входа/выхода API и ответов LLM.
"""
from typing import Optional, List, Literal
from pydantic import BaseModel, Field, ConfigDict

Alignment = Literal["left", "center", "right", "justify"]


# ---------------------------------------------------------------------------
# Профили
# ---------------------------------------------------------------------------

class ProfileBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""

    font_name: str = "Times New Roman"
    font_size: float = Field(14.0, gt=0)

    line_spacing: float = Field(1.5, gt=0)
    first_line_indent_cm: float = Field(1.25, ge=0)
    alignment: Alignment = "justify"
    space_after_pt: float = Field(0.0, ge=0)

    margin_left_cm: float = Field(3.0, ge=0)
    margin_right_cm: float = Field(1.5, ge=0)
    margin_top_cm: float = Field(2.0, ge=0)
    margin_bottom_cm: float = Field(2.0, ge=0)

    heading_style: Optional[str] = None
    heading_font: Optional[str] = None
    heading_size: Optional[float] = None
    heading_alignment: Optional[Alignment] = None


class ProfileCreate(ProfileBase):
    pass


class ProfileUpdate(ProfileBase):
    pass


class ProfileOut(ProfileBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    is_builtin: bool
    # True, если у профиля есть расширенный набор правил (титульный лист,
    # структура работы, список источников, приложения и т.д.) — используется
    # фронтендом только для отображения бейджа, сам JSON отдаётся отдельным
    # эндпоинтом GET /api/profiles/{id}/extended, чтобы не раздувать список.
    has_extended_rules: bool = False


class ExtendedRulesOut(BaseModel):
    """Полный расширенный профиль (сырые данные, как в исходном YAML/JSON)."""
    profile_id: int
    extended_rules: Optional[dict] = None


# ---------------------------------------------------------------------------
# Результаты анализа
# ---------------------------------------------------------------------------

class FormalIssue(BaseModel):
    paragraph: int  # индекс абзаца в документе (с 1)
    type: str  # напр. "font_name", "font_size", "alignment", "margins"...
    current: str
    expected: str
    # Место в документе для быстрого поиска через Ctrl+F в Word:
    excerpt: Optional[str] = None   # начало текста абзаца
    section: Optional[str] = None   # ближайший предшествующий заголовок раздела/главы


class SemanticIssue(BaseModel):
    paragraph: Optional[int] = None
    type: str = "semantic"
    severity: Literal["high", "medium", "low"] = "medium"
    message: str
    suggestion: Optional[str] = None


class StructuralIssue(BaseModel):
    """
    Замечание по структурным/оформительским требованиям расширенного профиля
    (титульный лист, обязательные разделы, регистр заголовков, кавычки,
    список источников, буквенная нумерация приложений и т.п.) — то, что не
    относится ни к простому форматированию шрифта/абзаца (FormalIssue),
    ни к содержательному ИИ-анализу (SemanticIssue).
    """
    paragraph: Optional[int] = None
    type: str  # напр. "heading_case", "quote_marks", "missing_section", "references_order"...
    message: str
    expected: Optional[str] = None
    severity: Literal["error", "warning", "info"] = "warning"
    excerpt: Optional[str] = None
    section: Optional[str] = None


class ReferenceIssue(BaseModel):
    """Замечание к одной записи списка источников (или ко всему списку, если entry=None)."""
    entry: Optional[int] = None        # номер источника в списке (с 1, по порядку в документе)
    paragraph: Optional[int] = None    # номер абзаца в документе
    type: str                          # ref_year, ref_access_date, ref_order ...
    message: str
    expected: Optional[str] = None
    severity: Literal["error", "warning", "info"] = "warning"


class ReferenceEntry(BaseModel):
    """Результат проверки одного источника — выводится для КАЖДОГО источника, в т.ч. без замечаний."""
    number: int
    paragraph: int
    excerpt: str                       # начало записи для поиска в Word (Ctrl+F)
    kind: str                          # book / article / electronic / standard / law
    kind_label: str                    # «книга», «статья», «электронный ресурс»...
    issues: List[ReferenceIssue] = []


class ReferencesReport(BaseModel):
    found: bool = False                # найден ли раздел со списком источников
    total: int = 0
    entries: List[ReferenceEntry] = []
    list_issues: List[ReferenceIssue] = []   # замечания ко всему списку (количество, нумерация...)


class AnalyzeResult(BaseModel):
    formal_issues: List[FormalIssue] = []
    structural_issues: List[StructuralIssue] = []
    references: Optional[ReferencesReport] = None
    semantic_issues: List[SemanticIssue] = []
    warnings: List[str] = []


# ---------------------------------------------------------------------------
# LLM
# ---------------------------------------------------------------------------

class LLMStatus(BaseModel):
    enabled: bool
    provider: str
    model: str
    available: bool
    detail: Optional[str] = None


class LLMSettingsIn(BaseModel):
    enabled: bool
    base_url: str
    api_key: str
    model_name: str
    provider_label: Optional[str] = "Пользовательский провайдер"


class LLMSettingsOut(LLMSettingsIn):
    model_config = ConfigDict(from_attributes=True)


class LLMTestResult(BaseModel):
    success: bool
    message: str


# ---------------------------------------------------------------------------
# Внутренняя схема ответа модели (строгий JSON, который просим у LLM)
# ---------------------------------------------------------------------------

class LLMErrorItem(BaseModel):
    type: str = "semantic"
    severity: Literal["high", "medium", "low"] = "medium"
    message: str
    suggestion: Optional[str] = None


class LLMErrorsResponse(BaseModel):
    errors: List[LLMErrorItem] = []


# ---------------------------------------------------------------------------
# Сведения о документе и схема его структуры (POST /api/document/info)
# ---------------------------------------------------------------------------

class OutlineItem(BaseModel):
    """Один пункт схемы документа: заголовок, структурный элемент, приложение и т.п."""
    title: str
    level: int                       # глубина вложенности (1..4) — для отступа в дереве
    kind: str                        # title_page / structural / references / appendix / chapter / section / output / unclassified
    kind_label: str                  # подпись вида по-русски
    paragraph: int                   # номер первого абзаца раздела (с 1)
    end_paragraph: int               # номер последнего абзаца раздела — до следующего пункта схемы
    note: Optional[str] = None       # пояснение: «бланк — не проверяется», «источников: 12» и т.д.


class InfoRow(BaseModel):
    label: str
    value: str
    status: Optional[Literal["ok", "warn", "bad"]] = None
    hint: Optional[str] = None


class InfoGroup(BaseModel):
    title: str
    rows: List[InfoRow] = []


class DocumentInfo(BaseModel):
    file_name: str
    paragraph_count: int             # всего абзацев в документе (для диапазонов схемы)
    outline: List[OutlineItem] = []
    groups: List[InfoGroup] = []
