"""
Работа с документами .docx через python-docx.

Здесь сосредоточена вся логика формального нормоконтроля:
- чтение параметров шрифта / абзаца / полей страницы;
- сравнение с требованиями профиля;
- автоисправление документа по правилам профиля.

КЛАССИФИКАЦИЯ АБЗАЦЕВ. Разные части работы оформляются по-разному, поэтому
каждый абзац сначала классифицируется (classify_paragraph), и только потом к
нему применяются соответствующие правила:

  title_page          титульный лист — оформляется по особому образцу
                      (центрирование, свои шрифты и т.д.), НЕ проверяется и
                      НЕ исправляется;
  special_page        содержимое ЗАДАНИЯ и РЕФЕРАТА — типовой бланк вуза/
                      министерства со своим оформлением (таблицы, интервалы),
                      как и титульный лист — НЕ проверяется и НЕ исправляется;
  toc                 строки автоматического оглавления (стили TOC*) — у них
                      свои табуляции и выравнивание, не трогаем;
  code                листинг программного кода (Courier New и т.п.) —
                      проверяется отдельно по правилам code_listings, а не
                      по правилам основного текста;
  structural_heading  ЗАДАНИЕ, РЕФЕРАТ, ОГЛАВЛЕНИЕ, ВВЕДЕНИЕ, ЗАКЛЮЧЕНИЕ,
                      СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ, ПРИЛОЖЕНИЯ,
                      «Приложение А» — по центру, без отступа (п. 6.1.9 СТО);
  chapter_heading     «1 Название главы» — с абзацным отступом, по ширине;
  section_heading     «1.1 Название параграфа» — так же, как глава;
  heading             (только для обычных профилей без расширенных правил)
                      любой абзац со стилем Heading*/Заголовок*;
  reference_entry      запись списка использованных источников — форматирование абзаца
                      проверяется как у обычного текста, содержание — отдельным
                      анализатором (analyzers/references_checker.py);
  unclassified_heading абзац похож на заголовок (стиль Heading*/outline-level),
                      но его уровень (глава/подраздел/структурный элемент)
                      нельзя определить надёжно — НЕ проверяется и НЕ правится,
                      чтобы не применить к нему чужие правила оформления;
  body                обычный текст.

Пустые абзацы пропускаются формальными проверками, чтобы не плодить ложные
срабатывания.

ФОРМАТИРОВАНИЕ АБЗАЦА И НАСЛЕДОВАНИЕ ОТ СТИЛЯ. Если межстрочный интервал,
отступ, выравнивание или интервал после абзаца не заданы прямо на самом
абзаце, а настроены на уровне стиля (обычная и часто более правильная
практика в Word — изменить стиль один раз, а не форматировать каждый абзац
вручную), `paragraph.paragraph_format.XXX` вернёт None, хотя Word фактически
применяет значение стиля. Проверки читают эти параметры через _resolve_pf(),
которая идёт вверх по цепочке стилей, как это делает сам Word — иначе
корректно оформленный через стиль документ показывал бы отступ/интервал как
"не задано" или 0, хотя фактически всё верно.
"""
import re
from dataclasses import dataclass, field
from io import BytesIO
from typing import List, Optional, Tuple

from docx import Document
from docx.shared import Pt, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.text.paragraph import Paragraph

from app.models import Profile
from app.schemas import FormalIssue

# Соответствие строкового значения выравнивания и enum python-docx
ALIGNMENT_MAP = {
    "left": WD_ALIGN_PARAGRAPH.LEFT,
    "center": WD_ALIGN_PARAGRAPH.CENTER,
    "right": WD_ALIGN_PARAGRAPH.RIGHT,
    "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
}
ALIGNMENT_MAP_REVERSE = {v: k for k, v in ALIGNMENT_MAP.items()}

HEADING_STYLE_PREFIXES = ("Heading", "Title", "Заголовок", "Название")

# Официальные названия структурных элементов (п. 6.1.9 СТО 7.3-2.5.02-2023)
STRUCTURAL_TITLES = {
    "ЗАДАНИЕ",
    "РЕФЕРАТ",
    "ОГЛАВЛЕНИЕ",
    "СОДЕРЖАНИЕ",
    "ОГЛАВЛЕНИЕ (СОДЕРЖАНИЕ)",
    "ВВЕДЕНИЕ",
    "ЗАКЛЮЧЕНИЕ",
    "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ",
    "ПРИЛОЖЕНИЯ",
}
# Заголовок отдельного приложения: «Приложение А» (п. 6.6.5 — по центру)
APPENDIX_LABEL_RE = re.compile(r"^ПРИЛОЖЕНИЕ\s+[А-ЯЁ0-9]\b")

# Шрифты, по которым абзац считается листингом кода
MONOSPACE_FONTS = {
    "courier new", "courier", "consolas", "lucida console", "monaco", "menlo",
    "source code pro", "fira code", "fira mono", "jetbrains mono",
    "cascadia code", "cascadia mono", "dejavu sans mono", "liberation mono",
}

# Стили автоматического оглавления
TOC_STYLE_PREFIXES = ("toc", "оглавление", "содержание", "table of contents")

# «1 Название» / «1.1 Название» / «1.1.1 Название» (после номера — пробел или
# табуляция, затем буква; иначе «2020 год» или «3.5 раза» принимались бы за заголовок)
CHAPTER_RE = re.compile(r"^\d+\.?\s+[\"«(]?[^\W\d_]")
SECTION_RE = re.compile(r"^\d+(?:\.\d+)+\.?\s+[\"«(]?[^\W\d_]")

# Подписи: «Таблица 1 – Название», «Продолжение таблицы 1», «Листинг 2 – …», «Рисунок А.1 – …».
# Тире после номера обязательно (кроме «Продолжение таблицы N»), поэтому обычное
# предложение «Таблица 1 показывает рост» подписью не считается.
_NUM = r"(?:[А-ЯЁA-Z]\.)?\d+(?:[.,]\d+)*"
_DASH = r"[–—‒−\-]"   # короткое/длинное тире, цифровое тире, знак минус, дефис
CAPTION_PATTERNS = (
    ("caption_table", re.compile(rf"^(?:Таблица\s+{_NUM}\s*{_DASH}\s*\S|(?:Продолжение|Окончание)\s+таблицы\s+{_NUM}\s*$)", re.IGNORECASE)),
    # Подпись листинга оформляется так же, как подпись таблицы (слева, без отступа).
    # Допускаем и «Листинг 1. Название» / «Листинг 1: Название» — частая описка
    # вместо тире, но подпись остаётся подписью и должна проверяться.
    ("caption_listing", re.compile(rf"^Листинг\s+{_NUM}\s*(?:{_DASH}|[.:])\s*\S", re.IGNORECASE)),
    ("caption_figure", re.compile(rf"^Рисунок\s+{_NUM}\s*{_DASH}\s*\S", re.IGNORECASE)),
)
CAPTION_KINDS = tuple(k for k, _ in CAPTION_PATTERNS)

# Виды абзацев со «своими» целевыми параметрами оформления (не общие правила текста)
# «Вывод по главе», «Выводы по главе 1», «Вывод к главе 2» — упоминаются в
# профиле как special_rules.output_after_chapter, но отдельным обязательным
# структурным элементом не являются (могут вообще отсутствовать, например
# в КР), поэтому не входят в STRUCTURAL_TITLES/structure.elements. По месту
# расположения (посередине строки) оформляются как структурные заголовки,
# но без требований к регистру/точке — в профиле это не оговорено.
CHAPTER_OUTPUT_RE = re.compile(r"^выводы?\s+(?:по|к)\s+главе(?:\s+\d+)?\.?\s*$", re.IGNORECASE)

HEADING_KINDS = ("structural_heading", "chapter_heading", "section_heading", "heading", "chapter_output_heading")
SPECIAL_KINDS = HEADING_KINDS + CAPTION_KINDS

# Строка ручного оглавления: «1.1 Название ........ 7» — не заголовок
_TOC_LINE_RE = re.compile(r"(\.{4,}|…{2,}|\t\s*\d+\s*$)")


# ---------------------------------------------------------------------------
# Загрузка / сохранение
# ---------------------------------------------------------------------------

def load_document(file_bytes: bytes) -> Document:
    return Document(BytesIO(file_bytes))


def save_document_to_bytes(doc: Document) -> bytes:
    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# Вспомогательные функции определения типа абзаца
# ---------------------------------------------------------------------------

def _style_name(paragraph: Paragraph) -> str:
    # paragraph.style.name может оказаться None у документов с повреждённой
    # или нестандартной таблицей стилей — подстраховываемся, чтобы не падать.
    return ((paragraph.style.name if paragraph.style else "") or "")


def _is_heading(paragraph: Paragraph) -> bool:
    return any(_style_name(paragraph).startswith(p) for p in HEADING_STYLE_PREFIXES)


def _outline_level(paragraph: Paragraph) -> Optional[int]:
    """
    Уровень структуры (outline level) абзаца или его стиля: 0..8, либо None
    (текст). Так распознаются заголовки с собственными стилями («Глава»,
    «Мой заголовок 2»), у которых имя стиля не начинается с Heading/Заголовок.
    """
    try:
        vals = paragraph._p.xpath("./w:pPr/w:outlineLvl/@w:val")
        if vals:
            lvl = int(vals[0])
            return lvl if lvl < 9 else None
        style = paragraph.style
        depth = 0
        while style is not None and depth < 10:
            vals = style.element.xpath("./w:pPr/w:outlineLvl/@w:val")
            if vals:
                lvl = int(vals[0])
                return lvl if lvl < 9 else None
            style = style.base_style
            depth += 1
    except Exception:
        pass
    return None


def is_heading_like(paragraph: Paragraph) -> bool:
    """Стиль заголовка по имени ИЛИ заданный outline-level."""
    return _is_heading(paragraph) or _outline_level(paragraph) is not None


def _named_heading_level(paragraph: Paragraph) -> Optional[int]:
    """
    НАДЁЖНЫЙ уровень заголовка — только по цифре в имени стиля («Heading 2»,
    «Заголовок 3»). В отличие от _heading_level, не использует outline-level
    как источник цифры уровня: это значение можно выставить вручную в
    диалоге "Абзац" независимо от реального места заголовка в структуре
    документа, и полагаться на него при решении "это глава или подраздел"
    рискованно (наблюдался случай: заголовок 2-го уровня с outline-level=1
    ошибочно принимался за главу верхнего уровня, требующую ПРОПИСНЫХ букв).
    """
    if not _is_heading(paragraph):
        return None
    m = re.search(r"(\d+)\s*$", _style_name(paragraph))
    return int(m.group(1)) if m else None


def _heading_level(paragraph: Paragraph) -> Optional[int]:
    """Уровень заголовка: по цифре в имени стиля («Heading 2»), иначе по outline-level."""
    named = _named_heading_level(paragraph)
    if named is not None:
        return named
    lvl = _outline_level(paragraph)
    return lvl + 1 if lvl is not None else None


def norm_title(text: str) -> str:
    """Нормализация текста заголовка для сравнения: пробелы, точка в конце, регистр."""
    return re.sub(r"\s+", " ", text.strip()).rstrip(".").strip().upper()


def structural_title_of(paragraph: Paragraph) -> Optional[str]:
    """Возвращает нормализованное название, если абзац — структурный заголовок."""
    t = norm_title(paragraph.text)
    if t in STRUCTURAL_TITLES or APPENDIX_LABEL_RE.match(t):
        return t
    return None


def is_chapter_output_heading(paragraph: Paragraph) -> bool:
    """«Вывод по главе», «Выводы по главе 2» и т.п. — определяется по тексту,
    а не по стилю/уровню (который для таких коротких подзаголовков часто
    выставлен непредсказуемо), поэтому срабатывает независимо от оформления."""
    text = re.sub(r"\s+", " ", paragraph.text.strip())
    return bool(CHAPTER_OUTPUT_RE.match(text))


def is_toc_paragraph(paragraph: Paragraph) -> bool:
    return _style_name(paragraph).lower().startswith(TOC_STYLE_PREFIXES)


def _style_font_name(paragraph: Paragraph) -> Optional[str]:
    style = paragraph.style
    depth = 0
    while style is not None and depth < 10:
        if style.font is not None and style.font.name:
            return style.font.name
        style = style.base_style
        depth += 1
    return None


def is_code_paragraph(paragraph: Paragraph, code_style_names: Optional[List[str]] = None) -> bool:
    """
    Абзац считается листингом кода, если:
    - имя его стиля содержит одно из code_listings.style_names, ИЛИ
    - весь непустой текст набран моноширинным шрифтом (Courier New, Consolas...).
    """
    if not paragraph.text.strip():
        return False
    sname = _style_name(paragraph).lower()
    if code_style_names and any(n in sname for n in code_style_names):
        return True
    runs = [r for r in paragraph.runs if r.text.strip()]
    if not runs:
        return False
    style_font = (_style_font_name(paragraph) or "").lower()
    for r in runs:
        run_font = (r.font.name or style_font).lower()
        if run_font not in MONOSPACE_FONTS:
            return False
    return True


def _all_bold(paragraph: Paragraph) -> bool:
    runs = [r for r in paragraph.runs if r.text.strip()]
    return bool(runs) and all(bool(r.bold) or bool(r.font.bold) for r in runs)


def _has_numbering(paragraph: Paragraph) -> bool:
    """Есть ли у абзаца автонумерация Word (на самом абзаце или в его стиле)."""
    try:
        pPr = paragraph._p.pPr
        if pPr is not None and pPr.numPr is not None:
            return True
        style = paragraph.style
        depth = 0
        while style is not None and depth < 10:
            el = style.element
            if el.pPr is not None and el.pPr.numPr is not None:
                return True
            style = style.base_style
            depth += 1
    except Exception:
        pass
    return False


def numbered_heading_kind(paragraph: Paragraph) -> Optional[str]:
    """
    Определяет, является ли абзац заголовком главы/подраздела основной части:
    'chapter' — «1 Название», 'section' — «1.1 Название», иначе None.

    Заголовки в реальных работах часто оформлены НЕ стилем Heading, а обычным
    абзацем, поэтому признаков два уровня:
    - сильный: стиль заголовка / outline-level / весь текст полужирный —
      тогда достаточно номера в начале (точка в конце допускается, чтобы
      её можно было показать как ошибку);
    - слабый (обычный абзац): текст начинается с номера, короткий (до 250
      символов) и НЕ заканчивается знаком препинания — предложения
      («2 января состоялась встреча.») под это не подпадают. Строки ручного
      оглавления (с отточием / номером страницы после табуляции) исключены.
    Заголовки с автонумерацией Word (номера нет в тексте) определяются ТОЛЬКО
    по цифре в имени стиля («Heading 1», «Заголовок 2») — это единственный
    надёжный источник уровня. Уровень по outline-level здесь намеренно не
    используется (см. _named_heading_level): если уровень определить надёжно
    не получилось, функция возвращает None, а не угадывает главу по умолчанию.
    """
    text = paragraph.text.strip()
    if not text or _TOC_LINE_RE.search(text):
        return None
    heading_like = is_heading_like(paragraph)
    strong = heading_like or _all_bold(paragraph)
    weak = len(text) <= 250 and not text.endswith((".", ":", ";", ",", "!", "?"))
    if strong or weak:
        if SECTION_RE.match(text):
            return "section"
        if CHAPTER_RE.match(text):
            return "chapter"
    if heading_like and _has_numbering(paragraph):
        level = _named_heading_level(paragraph)
        if level is None:
            return None
        return "chapter" if level == 1 else "section"
    return None


def caption_kind(paragraph: Paragraph) -> Optional[str]:
    """'caption_table' / 'caption_listing' / 'caption_figure' либо None."""
    text = re.sub(r"\s+", " ", paragraph.text.strip())
    if not text or len(text) > 300:
        return None
    for kind, pattern in CAPTION_PATTERNS:
        if pattern.match(text):
            return kind
    return None


def _has_page_break(paragraph: Paragraph) -> bool:
    el = paragraph._p
    return bool(el.xpath('.//w:br[@w:type="page"]') or el.xpath("./w:pPr/w:sectPr"))


# ---------------------------------------------------------------------------
# Контекст документа: где кончается титульный лист, какие стили считать кодом
# ---------------------------------------------------------------------------

# Названия структурных элементов, которые оформляются НЕ как обычный текст
# работы, а по своим правилам — их содержимое, как и титульный лист, НЕ
# проверяется по правилам профиля (п. 6.3.1–6.3.7 СТО):
#   ЗАДАНИЕ, РЕФЕРАТ      — типовой бланк вуза/министерства (таблицы, свои интервалы);
#   ОГЛАВЛЕНИЕ/СОДЕРЖАНИЕ — список глав со своими отступами/табуляцией. Если
#                           оглавление автособираемое (стиль TOC*), оно и так
#                           уже отфильтровывается через is_toc_paragraph(); это
#                           на случай, если оглавление напечатано вручную
#                           обычным стилем абзаца — тогда его строки (вида
#                           "1.1 Название") иначе принимались бы за настоящие
#                           заголовки глав/подразделов и требовали их отступ.
SPECIAL_PAGE_TITLES = {"ЗАДАНИЕ", "РЕФЕРАТ", "ОГЛАВЛЕНИЕ", "СОДЕРЖАНИЕ", "ОГЛАВЛЕНИЕ (СОДЕРЖАНИЕ)"}


@dataclass
class DocContext:
    title_end: int = 0                      # абзацы с индексом < title_end — титульный лист
    code_style_names: List[str] = field(default_factory=list)
    extended: dict = field(default_factory=dict)
    is_extended: bool = False               # есть расширенный профиль с описанием заголовков
    heading_style_enabled: bool = False     # для обычных профилей: проверять ли заголовки отдельно
    special_page_indices: set = field(default_factory=set)  # абзацы внутри ЗАДАНИЯ/РЕФЕРАТА
    reference_start: Optional[int] = None   # индекс заголовка «СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ»
    reference_indices: set = field(default_factory=set)     # абзацы-записи списка источников


def find_title_page_end(doc: Document, extended: Optional[dict]) -> int:
    """
    Индекс первого абзаца ПОСЛЕ титульного листа. Титульный лист заканчивается
    перед первым структурным элементом (ЗАДАНИЕ / РЕФЕРАТ / ОГЛАВЛЕНИЕ /
    СОДЕРЖАНИЕ / ВВЕДЕНИЕ ...). Если такого заголовка нет, но в профиле описан
    титульный лист — используем первый разрыв страницы/раздела.
    Для профилей без описания титульного листа возвращает 0 (ничего не пропускаем).
    """
    if not extended or not extended.get("title_page"):
        return 0
    paras = doc.paragraphs
    for i, p in enumerate(paras):
        if is_toc_paragraph(p):
            continue
        if norm_title(p.text) in STRUCTURAL_TITLES:
            return i
    for i, p in enumerate(paras):
        if _has_page_break(p):
            return i + 1
    return 0


def _compute_special_page_indices(doc: Document, title_end: int, is_extended: bool) -> set:
    """
    Индексы абзацев внутри ЗАДАНИЯ/РЕФЕРАТА — от заголовка (не включая его самого)
    до следующего заголовка (структурного, главы/подраздела или просто со стилем
    Heading — стиль заголовка надёжнее слабой эвристики "похоже на заголовок",
    поэтому выход из "особой" зоны проверяется только по нему, чтобы обычный
    текст бланка вроде "1. Тема работы: ..." не завершал зону раньше времени).
    """
    if not is_extended:
        return set()
    special = set()
    in_special = False
    for idx, p in enumerate(doc.paragraphs):
        if idx < title_end:
            continue
        text = p.text.strip()
        if not text:
            continue
        structural = structural_title_of(p)
        if structural or is_heading_like(p):
            in_special = bool(structural) and structural in SPECIAL_PAGE_TITLES
            continue
        if in_special:
            special.add(idx)
    return special


def _compute_reference_zone(doc: Document, title_end: int, special: set, is_extended: bool,
                            extended: dict) -> Tuple[Optional[int], set]:
    """
    Зона списка использованных источников: абзацы после заголовка «СПИСОК
    ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ» и до следующего структурного элемента
    (ПРИЛОЖЕНИЯ / «Приложение А» ...) либо заголовка 1-го уровня. Каждый
    непустой абзац зоны — одна запись списка (kind = "reference_entry").

    Нужна по двум причинам: (1) записи вида "1. Иванов И. Книга" иначе могли
    приниматься за заголовки глав по слабой эвристике «число + название»;
    (2) у списка своя проверка (analyzers/references_checker.py).
    Подзаголовки внутри списка (например, «Нормативные акты» со стилем
    Heading 2+) в зону не входят и разделяют список на независимо упорядоченные группы.
    """
    if not is_extended:
        return None, set()
    refs_cfg = extended.get("references") or {}
    title = norm_title(refs_cfg.get("title") or "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ")
    paras = doc.paragraphs
    start = None
    for idx, p in enumerate(paras):
        if idx < title_end or idx in special or is_toc_paragraph(p):
            continue
        if structural_title_of(p) == title:
            start = idx          # берём последнее вхождение (первое могло быть в ручном оглавлении)
    if start is None:
        return None, set()
    zone = set()
    for idx in range(start + 1, len(paras)):
        p = paras[idx]
        if not p.text.strip():
            continue
        if structural_title_of(p):
            break
        if is_heading_like(p):
            if (_heading_level(p) or 1) <= 1:
                break
            continue              # подзаголовок внутри списка — не запись
        zone.add(idx)
    return start, zone


def build_context(doc: Document, extended: Optional[dict], heading_style_enabled: bool = False) -> DocContext:
    extended = extended or {}
    code_cfg = extended.get("code_listings") or {}
    title_end = find_title_page_end(doc, extended)
    is_extended = bool(extended.get("headings"))
    special = _compute_special_page_indices(doc, title_end, is_extended)
    ref_start, ref_zone = _compute_reference_zone(doc, title_end, special, is_extended, extended)
    return DocContext(
        title_end=title_end,
        code_style_names=[s.lower() for s in code_cfg.get("style_names", [])],
        extended=extended,
        is_extended=is_extended,
        heading_style_enabled=heading_style_enabled,
        special_page_indices=special,
        reference_start=ref_start,
        reference_indices=ref_zone,
    )


def classify_paragraph(index: int, paragraph: Paragraph, ctx: DocContext) -> str:
    """index — 0-based индекс абзаца в doc.paragraphs."""
    if index < ctx.title_end:
        return "title_page"
    if not paragraph.text.strip():
        return "empty"
    if is_toc_paragraph(paragraph):
        return "toc"
    if index in ctx.special_page_indices:
        # Содержимое ЗАДАНИЯ/РЕФЕРАТА — бланк со своим оформлением, как и
        # титульный лист: не проверяем и не правим (см. SPECIAL_PAGE_TITLES)
        return "special_page"
    if index in ctx.reference_indices:
        # Запись списка использованных источников: по оформлению абзаца — обычный
        # текст, а по содержанию проверяется отдельно (references_checker.py)
        return "reference_entry"
    if ctx.is_extended:
        # Подписи проверяем раньше кода: стиль подписи мог называться «Листинг»
        cap = caption_kind(paragraph)
        if cap:
            return cap
    if is_code_paragraph(paragraph, ctx.code_style_names):
        return "code"
    if ctx.is_extended:
        if structural_title_of(paragraph):
            return "structural_heading"
        if is_chapter_output_heading(paragraph):
            return "chapter_output_heading"
        kind = numbered_heading_kind(paragraph)
        if kind:
            return f"{kind}_heading"
        if is_heading_like(paragraph):
            # Заголовок без номера: уровень 1 (Heading 1, Title) — по образцу
            # структурных элементов (по центру); глубже — как подраздел. Если
            # уровень нельзя определить надёжно (по имени стиля) — не гадаем
            # и не проверяем вовсе, чтобы не приписать заголовку чужие правила
            # оформления (см. _named_heading_level)
            level = _named_heading_level(paragraph)
            if level is None:
                return "unclassified_heading"
            return "structural_heading" if level <= 1 else "section_heading"
        return "body"
    if ctx.heading_style_enabled and _is_heading(paragraph):
        return "heading"
    return "body"


# ---------------------------------------------------------------------------
# Целевые параметры оформления для разных видов абзацев
# ---------------------------------------------------------------------------

def _heading_target(profile: Profile, ctx: DocContext, kind: str) -> Tuple[str, float, str, Optional[float]]:
    """
    Возвращает (шрифт, размер_пт, выравнивание, отступ_первой_строки_см | None)
    для заголовков и подписей (таблиц / рисунков / листингов).
    """
    if not ctx.is_extended:
        return (
            profile.heading_font or profile.font_name,
            profile.heading_size or profile.font_size,
            profile.heading_alignment or profile.alignment,
            None,
        )

    ext = ctx.extended
    if kind in CAPTION_KINDS:
        # Подписи: без абзацного отступа; таблицы и листинги — по левому краю,
        # рисунки — по центру (п. 6.10–6.11 СТО и соответствующие поля профиля)
        section, default_align = {
            "caption_table": ("tables", "left"),
            "caption_listing": ("code_listings", "left"),
            "caption_figure": ("figures", "center"),
        }[kind]
        cfg = ext.get(section) or {}
        no_indent = cfg.get("caption_no_indent", True)
        return (
            profile.font_name,
            cfg.get("caption_font_size") or profile.font_size,
            cfg.get("caption_alignment") or default_align,
            0.0 if no_indent else profile.first_line_indent_cm,
        )

    headings = ext.get("headings", {})
    if kind == "structural_heading":
        s = headings.get("structural", {})
        return (
            s.get("font_name") or profile.heading_font or profile.font_name,
            s.get("font_size") or profile.heading_size or profile.font_size,
            s.get("alignment") or "center",
            0.0,  # структурные заголовки — без абзацного отступа
        )

    if kind == "chapter_output_heading":
        # Только положение по центру (п. профиля не оговаривает ни регистр,
        # ни шрифт отдельно) — шрифт/размер берём как у обычного текста.
        return (profile.font_name, profile.font_size, "center", 0.0)

    cfg = headings.get("chapter" if kind == "chapter_heading" else "section", {})
    return (
        cfg.get("font_name") or profile.font_name,
        cfg.get("font_size") or profile.font_size,
        cfg.get("alignment") or profile.alignment,
        cfg.get("first_line_indent_cm", profile.first_line_indent_cm),
    )


def paragraph_has_page_field(paragraph: Paragraph) -> bool:
    """
    Есть ли в абзаце поле номера страницы Word (PAGE). Поддерживает оба
    способа, которыми Word вставляет поле: простое (w:fldSimple/@w:instr)
    и составное (w:fldChar + w:instrText, из нескольких run).
    """
    try:
        instr_texts = paragraph._p.xpath(".//w:instrText/text()")
        fld_simple_instrs = paragraph._p.xpath(".//w:fldSimple/@w:instr")
        combined = " ".join(instr_texts) + " ".join(fld_simple_instrs)
        return "PAGE" in combined.upper()
    except Exception:
        return False


def iter_header_footer_paragraphs(doc: Document, vertical: str):
    """
    Возвращает [(section_index, paragraph), ...] для колонтитула запрошенного
    вида ('top' -> header, 'bottom' -> footer) по всем секциям документа —
    включая "свой первый" колонтитул секции (different_first_page_header_footer),
    т.к. на титульных страницах чаще всего используется именно он.
    """
    result = []
    for s_idx, section in enumerate(doc.sections):
        containers = [section.header if vertical == "top" else section.footer]
        if section.different_first_page_header_footer:
            containers.append(section.first_page_header if vertical == "top" else section.first_page_footer)
        for container in containers:
            if container is None:
                continue
            for p in container.paragraphs:
                result.append((s_idx, p))
    return result


def excerpt_of(text: str, max_len: int = 70) -> str:
    """Короткая "выжимка" текста абзаца для отчёта — чтобы искать место в Word через Ctrl+F."""
    t = re.sub(r"\s+", " ", text.strip())
    return t if len(t) <= max_len else t[:max_len].rstrip() + "…"


def _resolve_pf(paragraph: Paragraph, attr: str):
    """
    Значение свойства paragraph_format (line_spacing/first_line_indent/
    alignment/space_after/left_indent и т.п.) с учётом наследования от стиля —
    так же, как это делает сам Word, если оно не переопределено явно на самом
    абзаце. Без этого абзацы, оформленные через настройку стиля (а не прямым
    форматированием), ошибочно показывались бы как "не задано"/0, хотя
    фактически применяется значение стиля. Используется ТОЛЬКО для чтения
    (проверок); apply_fixes всегда пишет напрямую в абзац — прямое
    форматирование в Word приоритетнее стиля, это осознанный выбор.
    """
    value = getattr(paragraph.paragraph_format, attr)
    if value is not None:
        return value
    style = paragraph.style
    depth = 0
    while style is not None and depth < 10:
        style_pf = getattr(style, "paragraph_format", None)
        if style_pf is not None:
            value = getattr(style_pf, attr)
            if value is not None:
                return value
        style = style.base_style
        depth += 1
    return None


def _paragraph_font_info(paragraph: Paragraph):
    """
    Возвращает (font_name, font_size_pt) для параграфа по первому содержательному
    run; если у run не задан явный шрифт/размер, берётся значение из стиля
    (с учётом наследования).
    """
    font_name = None
    font_size = None
    for run in paragraph.runs:
        if run.text.strip() == "":
            continue
        font_name = run.font.name
        font_size = run.font.size.pt if run.font.size else None
        break

    style = paragraph.style
    depth = 0
    while style is not None and depth < 10 and (font_name is None or font_size is None):
        if font_name is None and style.font.name:
            font_name = style.font.name
        if font_size is None and style.font.size:
            font_size = style.font.size.pt
        style = style.base_style
        depth += 1
    return font_name, font_size


def _sections_to_check(doc: Document, title_end: int):
    """
    Секции, поля которых проверяются/правятся. Если титульный лист выделен в
    отдельную секцию (в его абзацах есть разрыв раздела), её пропускаем —
    у титульного листа своё оформление.
    """
    skip = 0
    if title_end:
        for p in doc.paragraphs[:title_end]:
            if p._p.xpath("./w:pPr/w:sectPr"):
                skip += 1
    sections = list(doc.sections)
    if skip >= len(sections):
        skip = 0
    return sections[skip:], skip


# ---------------------------------------------------------------------------
# Формальные проверки
# ---------------------------------------------------------------------------

def check_formal_rules(doc: Document, profile: Profile) -> List[FormalIssue]:
    """Основная функция формального нормоконтроля. Возвращает список несоответствий."""
    issues: List[FormalIssue] = []
    ctx = build_context(doc, getattr(profile, "extended_rules", None), bool(profile.heading_style))

    # --- Поля страницы (титульный лист, если он отдельной секцией, пропускаем) ---
    sections, skipped = _sections_to_check(doc, ctx.title_end)
    many = len(sections) > 1
    for offset, section in enumerate(sections, start=skipped + 1):
        suffix = f" (секция {offset})" if many else ""
        margin_checks = [
            ("margin_left_cm", section.left_margin, "левое поле"),
            ("margin_right_cm", section.right_margin, "правое поле"),
            ("margin_top_cm", section.top_margin, "верхнее поле"),
            ("margin_bottom_cm", section.bottom_margin, "нижнее поле"),
        ]
        for attr, value_emu, label in margin_checks:
            expected_cm = getattr(profile, attr)
            current_cm = round(value_emu.cm, 2) if value_emu is not None else None
            if current_cm is None or abs(current_cm - expected_cm) > 0.05:
                issues.append(FormalIssue(
                    paragraph=0,
                    type="margins",
                    current=(f"{label}: {current_cm} см" if current_cm is not None else f"{label}: не задано") + suffix,
                    expected=f"{label}: {expected_cm} см",
                ))

    # --- Абзацы ---
    # current_section — ближайший предшествующий заголовок, чтобы в отчёте было
    # видно не только номер абзаца, но и "в каком разделе искать" (Word умеет
    # нумеровать абзацы, но искать по номеру абзаца в самом Word неудобно —
    # excerpt/section дают текст, который проще найти через Ctrl+F).
    current_section: Optional[str] = None
    for idx, paragraph in enumerate(doc.paragraphs):
        kind = classify_paragraph(idx, paragraph, ctx)
        if kind in ("structural_heading", "chapter_heading", "section_heading") and paragraph.text.strip():
            current_section = excerpt_of(paragraph.text)
        if kind in ("title_page", "special_page", "toc", "code", "empty", "unclassified_heading"):
            # Титульный лист, оглавление и листинги кода оформляются по своим
            # правилам и не проверяются как обычный текст (код — см. structural_rules)
            continue

        num = idx + 1
        excerpt = excerpt_of(paragraph.text)
        font_name, font_size = _paragraph_font_info(paragraph)
        pf = paragraph.paragraph_format
        # Значения с учётом наследования от стиля (см. docstring _resolve_pf) —
        # используются для ЧТЕНИЯ/проверки; apply_fixes по-прежнему пишет
        # напрямую в pf (прямое форматирование).
        r_alignment = _resolve_pf(paragraph, "alignment")
        r_first_line_indent = _resolve_pf(paragraph, "first_line_indent")
        r_left_indent = _resolve_pf(paragraph, "left_indent")
        r_line_spacing = _resolve_pf(paragraph, "line_spacing")
        r_space_after = _resolve_pf(paragraph, "space_after")

        if kind in SPECIAL_KINDS:
            t_font, t_size, t_align, t_indent = _heading_target(profile, ctx, kind)
            label = "caption" if kind in CAPTION_KINDS else "heading"

            if font_name and font_name != t_font:
                issues.append(FormalIssue(
                paragraph=num, excerpt=excerpt, section=current_section, type=f"{label}_font", current=str(font_name), expected=t_font))
            if font_size and abs(font_size - t_size) > 0.1:
                issues.append(FormalIssue(
                paragraph=num, excerpt=excerpt, section=current_section, type=f"{label}_size", current=str(font_size), expected=str(t_size)))

            expected_align = ALIGNMENT_MAP.get(t_align)
            if expected_align is not None and r_alignment != expected_align:
                issues.append(FormalIssue(
                paragraph=num, excerpt=excerpt, section=current_section, type=f"{label}_alignment",
                    current=ALIGNMENT_MAP_REVERSE.get(r_alignment, "не задано"),
                    expected=t_align,
                ))

            if t_indent is not None:
                cur = round(r_first_line_indent.cm, 2) if r_first_line_indent is not None else 0.0
                if abs(cur - t_indent) > 0.05:
                    issues.append(FormalIssue(
                paragraph=num, excerpt=excerpt, section=current_section, type=f"{label}_first_line_indent",
                        current=f"{cur} см", expected=f"{t_indent} см",
                    ))
                # Левый отступ у заголовка/подписи быть не должен — именно он даёт
                # «большой отступ», складываясь с отступом первой строки
                if r_left_indent is not None and abs(r_left_indent.cm) > 0.05:
                    issues.append(FormalIssue(
                paragraph=num, excerpt=excerpt, section=current_section, type=f"{label}_left_indent",
                        current=f"{round(r_left_indent.cm, 2)} см", expected="0 см",
                    ))
            continue

        # --- Общие правила для основного текста ---
        if font_name and font_name != profile.font_name:
            issues.append(FormalIssue(
                paragraph=num, excerpt=excerpt, section=current_section, type="font_name", current=font_name, expected=profile.font_name))

        if font_size and abs(font_size - profile.font_size) > 0.1:
            issues.append(FormalIssue(
                paragraph=num, excerpt=excerpt, section=current_section, type="font_size", current=str(font_size), expected=str(profile.font_size)))

        # Межстрочный интервал (line_spacing) — множитель
        current_spacing = r_line_spacing
        if current_spacing is not None:
            if hasattr(current_spacing, "pt"):
                # Задан точным/минимальным значением в пунктах, а не множителем
                issues.append(FormalIssue(
                paragraph=num, excerpt=excerpt, section=current_section, type="line_spacing",
                    current=f"{round(current_spacing.pt, 1)} пт", expected=str(profile.line_spacing),
                ))
            elif abs(current_spacing - profile.line_spacing) > 0.05:
                issues.append(FormalIssue(
                paragraph=num, excerpt=excerpt, section=current_section, type="line_spacing",
                    current=str(round(current_spacing, 2)), expected=str(profile.line_spacing),
                ))
        elif profile.line_spacing:
            issues.append(FormalIssue(
                paragraph=num, excerpt=excerpt, section=current_section, type="line_spacing", current="не задано", expected=str(profile.line_spacing)))

        # Отступ первой строки
        current_indent_cm = round(r_first_line_indent.cm, 2) if r_first_line_indent is not None else 0.0
        if abs(current_indent_cm - profile.first_line_indent_cm) > 0.05:
            issues.append(FormalIssue(
                paragraph=num, excerpt=excerpt, section=current_section, type="first_line_indent",
                current=f"{current_indent_cm} см", expected=f"{profile.first_line_indent_cm} см",
            ))

        # Левый отступ: у основного текста только абзацный отступ первой строки
        if r_left_indent is not None and abs(r_left_indent.cm) > 0.05:
            issues.append(FormalIssue(
                paragraph=num, excerpt=excerpt, section=current_section, type="left_indent",
                current=f"{round(r_left_indent.cm, 2)} см", expected="0 см",
            ))

        # Выравнивание
        expected_align = ALIGNMENT_MAP.get(profile.alignment)
        if r_alignment != expected_align:
            issues.append(FormalIssue(
                paragraph=num, excerpt=excerpt, section=current_section, type="alignment",
                current=ALIGNMENT_MAP_REVERSE.get(r_alignment, "не задано"), expected=profile.alignment,
            ))

        # Интервал после абзаца
        space_after = r_space_after.pt if r_space_after is not None else 0.0
        if abs(space_after - profile.space_after_pt) > 0.1:
            issues.append(FormalIssue(
                paragraph=num, excerpt=excerpt, section=current_section, type="space_after",
                current=f"{space_after} пт", expected=f"{profile.space_after_pt} пт",
            ))

    return issues


# ---------------------------------------------------------------------------
# Автоисправление
# ---------------------------------------------------------------------------

def _replace_tab_after_number(paragraph: Paragraph) -> None:
    """
    «1.1<Tab>Название» -> «1.1 Название». В образцах СТО (п. 6.4.5) после номера
    стоит обычный пробел; табуляция даёт широкий зазор, особенно вместе с
    абзацным отступом. Затрагивается только табуляция в самом начале заголовка
    (в пределах номера) и только в run, где она находится.
    """
    if not re.match(r"^\s*\d+(?:\.\d+)*\.?\t", paragraph.text):
        return
    for run in paragraph.runs:
        if "\t" in run.text:
            run.text = run.text.replace("\t", " ", 1)
            return


def apply_fixes(doc: Document, profile: Profile) -> Document:
    """
    Применяет требования профиля к документу "на месте".

    НЕ трогает: титульный лист, строки автооглавления. Листинги кода
    приводятся только к шрифту/размеру из code_listings (если он задан в
    профиле), а не к правилам основного текста.
    Заголовки форматируются по своему виду (структурный / глава / подраздел),
    у них явно сбрасывается левый отступ — иначе отступ, унаследованный от
    стиля Heading N или автонумерации, даёт «большой сдвиг».
    """
    ctx = build_context(doc, getattr(profile, "extended_rules", None), bool(profile.heading_style))

    sections, _ = _sections_to_check(doc, ctx.title_end)
    for section in sections:
        section.left_margin = Cm(profile.margin_left_cm)
        section.right_margin = Cm(profile.margin_right_cm)
        section.top_margin = Cm(profile.margin_top_cm)
        section.bottom_margin = Cm(profile.margin_bottom_cm)

    code_cfg = ctx.extended.get("code_listings") or {}
    structural_cfg = ctx.extended.get("headings", {}).get("structural", {})

    for idx, paragraph in enumerate(doc.paragraphs):
        kind = classify_paragraph(idx, paragraph, ctx)
        if kind in ("title_page", "special_page", "toc", "empty", "unclassified_heading"):
            continue

        pf = paragraph.paragraph_format

        if kind == "code":
            if code_cfg.get("font_name") or code_cfg.get("font_size"):
                for run in paragraph.runs:
                    if code_cfg.get("font_name"):
                        run.font.name = code_cfg["font_name"]
                    if code_cfg.get("font_size"):
                        run.font.size = Pt(code_cfg["font_size"])
            continue

        if kind in SPECIAL_KINDS:
            t_font, t_size, t_align, t_indent = _heading_target(profile, ctx, kind)
            for run in paragraph.runs:
                run.font.name = t_font
                run.font.size = Pt(t_size)
            pf.alignment = ALIGNMENT_MAP.get(t_align, WD_ALIGN_PARAGRAPH.LEFT)
            if t_indent is not None:
                pf.first_line_indent = Cm(t_indent)
                pf.left_indent = Cm(0)
            elif t_align == "center":
                pf.first_line_indent = Cm(0)
                pf.left_indent = Cm(0)
            if kind in CAPTION_KINDS:
                pf.line_spacing = profile.line_spacing
            if kind == "structural_heading" and structural_cfg.get("space_after_pt") is not None:
                pf.space_after = Pt(structural_cfg["space_after_pt"])
            if kind in ("chapter_heading", "section_heading"):
                _replace_tab_after_number(paragraph)
            continue

        for run in paragraph.runs:
            run.font.name = profile.font_name
            run.font.size = Pt(profile.font_size)

        pf.line_spacing = profile.line_spacing
        pf.first_line_indent = Cm(profile.first_line_indent_cm)
        # Левый отступ сбрасываем: иначе он (от стиля списка, нумерации или
        # старого оформления) складывается с абзацным отступом первой строки
        pf.left_indent = Cm(0)
        pf.alignment = ALIGNMENT_MAP.get(profile.alignment, WD_ALIGN_PARAGRAPH.JUSTIFY)
        pf.space_after = Pt(profile.space_after_pt)

    return doc


def extract_full_text(doc: Document, max_chars: int = 12000) -> str:
    """Извлекает текст документа для передачи в LLM (с ограничением длины)."""
    parts = []
    total = 0
    for paragraph in doc.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        parts.append(text)
        total += len(text)
        if total >= max_chars:
            break
    return "\n".join(parts)
