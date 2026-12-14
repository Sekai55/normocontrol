"""
Сведения о документе для боковых панелей интерфейса:

1. СХЕМА ДОКУМЕНТА (outline) — дерево заголовков: структурные элементы
   (ВВЕДЕНИЕ, ЗАКЛЮЧЕНИЕ...), главы, подразделы, выводы по главам, приложения,
   титульный лист. Для каждого пункта указан диапазон абзацев — по нему
   интерфейс считает замечания в разделе и умеет фильтровать отчёт.
   Особые зоны (титульный лист, бланки ЗАДАНИЯ/РЕФЕРАТА, список источников)
   помечены пояснением — видно, как система их воспринимает.

2. ПОДРОБНАЯ СПРАВКА (groups) — свойства файла, объём, таблицы/рисунки/формулы,
   поля и ориентация страниц, колонтитулы, используемые шрифты, а также
   «рискованные» признаки: непринятые исправления рецензирования, комментарии.

Схема строится тем же классификатором абзацев (docx_utils.classify_paragraph),
что и проверки, поэтому отражает именно то, что система «видит» в документе.
Профиль не обязателен: без расширенного профиля используются правила по умолчанию
(DEFAULT_OUTLINE_RULES), чтобы схему можно было показать сразу после выбора файла.
"""
import re
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from io import BytesIO
from typing import Dict, List, Optional, Tuple

from docx import Document

from app import docx_utils
from app.docx_utils import (
    APPENDIX_LABEL_RE,
    SPECIAL_PAGE_TITLES,
    _named_heading_level,
    _resolve_pf,
    _sections_to_check,
    _style_font_name,
    build_context,
    classify_paragraph,
    excerpt_of,
    iter_header_footer_paragraphs,
    norm_title,
    paragraph_has_page_field,
    structural_title_of,
)
from app.schemas import DocumentInfo, InfoGroup, InfoRow, OutlineItem

# Правила, при которых классификатор распознаёт все виды абзацев (титульный лист,
# бланки, список источников, подписи...), даже если у профиля нет расширенных правил.
DEFAULT_OUTLINE_RULES = {
    "headings": {"structural": {}, "chapter": {}, "section": {}},
    "title_page": {"template": "auto"},
    "references": {},
}

TOC_ALIASES = {"СОДЕРЖАНИЕ", "ОГЛАВЛЕНИЕ", "ОГЛАВЛЕНИЕ (СОДЕРЖАНИЕ)"}
KIND_LABELS = {
    "title_page": "титульный лист",
    "structural": "структурный элемент",
    "references": "список источников",
    "appendix": "приложение",
    "chapter": "глава",
    "section": "подраздел",
    "output": "вывод по главе",
    "unclassified": "уровень не определён",
}
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MONO_FONTS = docx_utils.MONOSPACE_FONTS


def _n(value: int) -> str:
    """Число с пробелом-разделителем тысяч: 12345 -> «12 345»."""
    return f"{value:,}".replace(",", "\u00a0")


def _size(num_bytes: int) -> str:
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.0f}\u00a0КБ"
    return f"{num_bytes / 1024 / 1024:.1f}\u00a0МБ"


def _dt(value) -> str:
    return value.strftime("%d.%m.%Y %H:%M") if value else "—"


# ---------------------------------------------------------------------------
# Чтение служебных частей .docx, которых нет в python-docx
# ---------------------------------------------------------------------------

def _read_app_properties(zf: zipfile.ZipFile) -> Dict[str, str]:
    """docProps/app.xml: сколько страниц/слов насчитал Word при последнем сохранении."""
    try:
        root = ET.fromstring(zf.read("docProps/app.xml"))
    except Exception:
        return {}
    return {el.tag.split("}")[-1]: (el.text or "").strip() for el in root}


def _count_notes(zf: zipfile.ZipFile, part: str, tag: str) -> int:
    """Количество сносок/комментариев (без служебных разделителей)."""
    try:
        root = ET.fromstring(zf.read(part))
    except Exception:
        return 0
    skip = {"separator", "continuationSeparator", "continuationNotice"}
    return sum(1 for el in root.iter(f"{_W}{tag}") if el.get(f"{_W}type") not in skip)


def _doc_default_font(doc) -> Tuple[Optional[str], Optional[float]]:
    """Шрифт/размер из w:docDefaults — применяются, если не заданы ни в run, ни в стиле."""
    try:
        names = doc.styles.element.xpath("w:docDefaults/w:rPrDefault/w:rPr/w:rFonts/@w:ascii")
        sizes = doc.styles.element.xpath("w:docDefaults/w:rPrDefault/w:rPr/w:sz/@w:val")
        return (names[0] if names else None, int(sizes[0]) / 2 if sizes else None)
    except Exception:
        return None, None


def _style_font_size(paragraph) -> Optional[float]:
    style = paragraph.style
    depth = 0
    while style is not None and depth < 10:
        if style.font is not None and style.font.size:
            return style.font.size.pt
        style = style.base_style
        depth += 1
    return None


# ---------------------------------------------------------------------------
# Схема документа
# ---------------------------------------------------------------------------

def _build_outline(doc, kinds: List[str], ctx) -> List[OutlineItem]:
    paras = doc.paragraphs
    total = len(paras)
    items: List[OutlineItem] = []

    if ctx.title_end > 0:
        items.append(OutlineItem(
            title="Титульный лист", level=1, kind="title_page", kind_label=KIND_LABELS["title_page"],
            paragraph=1, end_paragraph=ctx.title_end,
            note="особое оформление — не проверяется",
        ))

    for i, p in enumerate(paras):
        k = kinds[i]
        text = re.sub(r"\s+", " ", p.text.strip())
        if not text:
            continue
        level, kind, note = 1, None, None

        if k == "structural_heading":
            t = structural_title_of(p)
            if t and APPENDIX_LABEL_RE.match(t):
                kind = "appendix"
                # название приложения обычно стоит отдельной строкой ниже («Приложение А» / «Название»)
                for j in range(i + 1, min(i + 4, total)):
                    nxt = re.sub(r"\s+", " ", paras[j].text.strip())
                    if nxt:
                        if kinds[j] in ("body", "unclassified_heading") and len(nxt) <= 120:
                            text = f"{text} — {nxt}"
                        break
            elif i == ctx.reference_start:
                kind = "references"
                note = f"источников: {len(ctx.reference_indices)}"
            else:
                kind = "structural"
                if t in SPECIAL_PAGE_TITLES:
                    note = ("бланк — содержимое не проверяется" if t in {"ЗАДАНИЕ", "РЕФЕРАТ"}
                            else "содержимое не проверяется")
        elif k == "chapter_heading":
            kind = "chapter"
        elif k == "section_heading":
            kind = "section"
            m = re.match(r"^(\d+(?:\.\d+)*)", text)
            depth = (m.group(1).count(".") + 1) if m else (_named_heading_level(p) or 2)
            level = max(2, min(depth, 4))
        elif k == "chapter_output_heading":
            kind, level = "output", 2
        elif k == "unclassified_heading":
            kind, level = "unclassified", 2
            note = "похоже на заголовок, но уровень не определить — не проверяется"
        else:
            continue

        items.append(OutlineItem(
            title=excerpt_of(text, 110), level=level, kind=kind, kind_label=KIND_LABELS[kind],
            paragraph=i + 1, end_paragraph=total, note=note,
        ))

    # конец раздела — абзац перед следующим пунктом схемы
    for idx, item in enumerate(items):
        if idx + 1 < len(items):
            item.end_paragraph = max(item.paragraph, items[idx + 1].paragraph - 1)
    return items


# ---------------------------------------------------------------------------
# Подробная справка
# ---------------------------------------------------------------------------

def _fonts_usage(doc, kinds: List[str]) -> Tuple[Counter, Counter]:
    """Распределение шрифтов и размеров по числу знаков (титульный лист и оглавление не считаются)."""
    def_name, def_size = _doc_default_font(doc)
    names, sizes = Counter(), Counter()
    for i, p in enumerate(doc.paragraphs):
        if kinds[i] in ("title_page", "toc", "empty"):
            continue
        st_name, st_size = _style_font_name(p), _style_font_size(p)
        for r in p.runs:
            n = len(r.text.strip())
            if not n:
                continue
            name = r.font.name or st_name or def_name or "не задан"
            size = r.font.size.pt if r.font.size else (st_size or def_size)
            names[name] += n
            sizes[f"{size:g} пт" if size else "не задан"] += n
    return names, sizes


def _top(counter: Counter, limit: int = 4) -> str:
    total = sum(counter.values()) or 1
    return "; ".join(f"{k} — {v * 100 / total:.0f}%" for k, v in counter.most_common(limit)) or "—"


def _required_sections(ext: dict, outline: List[OutlineItem]) -> List[InfoRow]:
    rows: List[InfoRow] = []
    elements = (ext.get("structure") or {}).get("elements") or []
    found: Dict[str, OutlineItem] = {}
    for it in outline:
        if it.kind in ("structural", "references", "appendix"):
            found.setdefault(norm_title(it.title.split(" — ")[0]), it)
    for el in elements:
        title = el.get("title")
        if el.get("flexible_title") or not title:
            chapters = [it for it in outline if it.kind == "chapter"]
            rows.append(InfoRow(
                label="Главы основной части", value=f"найдено: {len(chapters)}" if chapters else "не найдены",
                status="ok" if chapters else "bad",
                hint="названия глав выбирает автор (п. 6.4.5 СТО)"))
            continue
        key = norm_title(title)
        accepted = TOC_ALIASES if key in TOC_ALIASES else {key}
        hit = next((found[a] for a in accepted if a in found), None)
        if key == "ПРИЛОЖЕНИЯ":   # «ПРИЛОЖЕНИЯ» — общий заголовок; допустимы отдельные «Приложение А...»
            hit = hit or next((it for it in outline if it.kind == "appendix"), None)
        rows.append(InfoRow(label=title.capitalize() if title.isupper() else title,
                            value=f"найден (абз. {hit.paragraph})" if hit else "не найден",
                            status="ok" if hit else "bad"))
    return rows


def build_document_info(file_bytes: bytes, file_name: str, doc, profile=None) -> DocumentInfo:
    ext = (getattr(profile, "extended_rules", None) or None) if profile is not None else None
    ctx = build_context(doc, ext or DEFAULT_OUTLINE_RULES)
    paras = doc.paragraphs
    kinds = [classify_paragraph(i, p, ctx) for i, p in enumerate(paras)]
    outline = _build_outline(doc, kinds, ctx)

    try:
        zf = zipfile.ZipFile(BytesIO(file_bytes))
    except Exception:
        zf = None
    app = _read_app_properties(zf) if zf else {}
    footnotes = _count_notes(zf, "word/footnotes.xml", "footnote") if zf else 0
    endnotes = _count_notes(zf, "word/endnotes.xml", "endnote") if zf else 0
    comments = _count_notes(zf, "word/comments.xml", "comment") if zf else 0

    body = doc.element.body
    revisions = len(body.xpath(".//w:ins | .//w:del"))
    images = len(body.xpath(".//w:drawing")) + len(body.xpath(".//w:pict"))
    formulas = len(body.xpath(".//m:oMath"))
    hyperlinks = len(body.xpath(".//w:hyperlink"))
    toc_field = bool(body.xpath('.//w:instrText[contains(., "TOC")]') or body.xpath('.//w:fldSimple[contains(@w:instr, "TOC")]'))

    # --- объём ---
    texts = [p.text for p in paras if p.text.strip()]
    all_text = "\n".join(texts)
    words = len(re.findall(r"\w+", all_text))
    chars = sum(len(t) for t in texts)
    chars_ns = sum(len(re.sub(r"\s", "", t)) for t in texts)

    intro = next((it for it in outline if it.kind == "structural" and norm_title(it.title) == "ВВЕДЕНИЕ"), None)
    concl = next((it for it in outline if it.kind == "structural" and norm_title(it.title) == "ЗАКЛЮЧЕНИЕ"), None)
    main_row = None
    if intro and concl and concl.paragraph > intro.paragraph:
        seg = [paras[i].text for i in range(intro.paragraph - 1, concl.paragraph) if paras[i].text.strip()]
        seg_words = len(re.findall(r"\w+", " ".join(seg)))
        seg_chars = sum(len(t) for t in seg)
        main_row = InfoRow(label="От ВВЕДЕНИЯ до ЗАКЛЮЧЕНИЯ",
                           value=f"слов — {_n(seg_words)}, знаков — {_n(seg_chars)}")

    n_table_caps = sum(1 for i, p in enumerate(paras) if kinds[i] == "caption_table" and p.text.strip().lower().startswith("таблица"))
    n_figure_caps = sum(1 for k in kinds if k == "caption_figure")
    n_listing_caps = sum(1 for k in kinds if k == "caption_listing")
    n_code = sum(1 for k in kinds if k == "code")
    n_chapters = sum(1 for it in outline if it.kind == "chapter")
    n_sections = sum(1 for it in outline if it.kind == "section")
    n_appendix = sum(1 for it in outline if it.kind == "appendix")
    n_refs = len(ctx.reference_indices) if ctx.reference_start is not None else None

    # --- страница и разметка ---
    sections = list(doc.sections)
    body_sections, _ = _sections_to_check(doc, ctx.title_end)
    s0 = (body_sections or sections)[0]
    w_cm, h_cm = round(s0.page_width.cm, 1), round(s0.page_height.cm, 1)
    a4 = abs(min(w_cm, h_cm) - 21.0) < 0.3 and abs(max(w_cm, h_cm) - 29.7) < 0.3
    orients = {("альбомная" if s.page_width > s.page_height else "книжная") for s in sections}
    margins = {(round(s.left_margin.cm, 2), round(s.right_margin.cm, 2), round(s.top_margin.cm, 2), round(s.bottom_margin.cm, 2))
               for s in (body_sections or sections)}
    m = next(iter(margins))
    margin_value = f"л {m[0]} · п {m[1]} · в {m[2]} · н {m[3]} см" + (" (в секциях различаются)" if len(margins) > 1 else "")

    def pn_where(vertical: str) -> Optional[str]:
        for _, p in iter_header_footer_paragraphs(doc, vertical):
            if paragraph_has_page_field(p):
                al = docx_utils.ALIGNMENT_MAP_REVERSE.get(_resolve_pf(p, "alignment"))
                return {"left": "слева", "center": "по центру", "right": "справа"}.get(al, "")
        return None
    pn_top, pn_bottom = pn_where("top"), pn_where("bottom")
    if pn_top is not None:
        pn_value, pn_status = f"в верхнем колонтитуле {pn_top}".strip(), "ok"
    elif pn_bottom is not None:
        pn_value, pn_status = f"в нижнем колонтитуле {pn_bottom}".strip(), "ok"
    else:
        pn_value, pn_status = "поле номера страницы не найдено", "warn"

    # --- шрифты ---
    names, sizes = _fonts_usage(doc, kinds)
    mono_chars = sum(v for k, v in names.items() if k.lower() in MONO_FONTS)

    groups: List[InfoGroup] = []
    groups.append(InfoGroup(title="Файл", rows=[
        InfoRow(label="Имя файла", value=file_name),
        InfoRow(label="Размер", value=_size(len(file_bytes))),
        InfoRow(label="Страниц (по данным Word)", value=app.get("Pages") or "—",
                hint="Word записывает число страниц при последнем сохранении; в других редакторах поля может не быть"),
        InfoRow(label="Программа", value=app.get("Application") or "—"),
    ]))
    cp = doc.core_properties
    groups.append(InfoGroup(title="Свойства документа", rows=[
        InfoRow(label="Название", value=cp.title or "—"),
        InfoRow(label="Автор", value=cp.author or "—"),
        InfoRow(label="Последним сохранил", value=cp.last_modified_by or "—"),
        InfoRow(label="Создан", value=_dt(cp.created)),
        InfoRow(label="Изменён", value=_dt(cp.modified)),
        InfoRow(label="Организация", value=app.get("Company") or "—"),
    ]))

    content_rows = [
        InfoRow(label="Абзацев с текстом", value=_n(len(texts))),
        InfoRow(label="Слов", value=_n(words)),
        InfoRow(label="Знаков с пробелами", value=_n(chars)),
        InfoRow(label="Знаков без пробелов", value=_n(chars_ns)),
    ]
    if main_row:
        content_rows.append(main_row)
    content_rows += [
        InfoRow(label="Глав / подразделов", value=f"{n_chapters} / {n_sections}"),
        InfoRow(label="Приложений", value=str(n_appendix)),
    ]
    if n_refs is not None:
        content_rows.append(InfoRow(label="Источников в списке", value=str(n_refs)))
    content_rows += [
        InfoRow(label="Таблиц (подписей)", value=f"{len(doc.tables)} ({n_table_caps})",
                hint="в скобках — число подписей «Таблица N – …»"),
        InfoRow(label="Изображений и объектов (подписей)", value=f"{images} ({n_figure_caps})",
                hint="в скобках — число подписей «Рисунок N – …»"),
        InfoRow(label="Формул", value=str(formulas)),
        InfoRow(label="Листингов (подписей / строк кода)", value=f"{n_listing_caps} / {n_code}"),
        InfoRow(label="Сносок (подстрочных / концевых)", value=f"{footnotes} / {endnotes}"),
        InfoRow(label="Гиперссылок", value=str(hyperlinks)),
    ]
    groups.append(InfoGroup(title="Объём и содержание", rows=content_rows))

    groups.append(InfoGroup(title="Страница и разметка", rows=[
        InfoRow(label="Формат страницы", value=f"{'A4' if a4 else 'нестандартный'} ({w_cm} × {h_cm} см)",
                status="ok" if a4 else "warn"),
        InfoRow(label="Ориентация", value=", ".join(sorted(orients)),
                status="warn" if len(orients) > 1 else None,
                hint="в документе есть и книжные, и альбомные секции" if len(orients) > 1 else None),
        InfoRow(label="Поля основного текста", value=margin_value),
        InfoRow(label="Секций", value=str(len(sections))),
        InfoRow(label="Номер страницы", value=pn_value, status=pn_status),
        InfoRow(label="Оглавление как поле Word", value="есть" if toc_field else "нет (набрано вручную или отсутствует)",
                status="ok" if toc_field else None),
    ]))

    groups.append(InfoGroup(title="Шрифты (по числу знаков)", rows=[
        InfoRow(label="Гарнитуры", value=_top(names)),
        InfoRow(label="Размеры", value=_top(sizes)),
        InfoRow(label="Моноширинные (код)", value=f"{mono_chars * 100 / (sum(names.values()) or 1):.1f}%" if mono_chars else "нет"),
    ]))

    risk_rows = [
        InfoRow(label="Непринятые исправления", value=str(revisions),
                status="warn" if revisions else "ok",
                hint="режим рецензирования: перед сдачей исправления нужно принять или отклонить" if revisions else None),
        InfoRow(label="Комментарии", value=str(comments), status="warn" if comments else "ok",
                hint="перед сдачей комментарии рецензента обычно удаляют" if comments else None),
    ]
    groups.append(InfoGroup(title="Перед сдачей", rows=risk_rows))

    if ext and (ext.get("structure") or {}).get("elements"):
        groups.append(InfoGroup(title=f"Обязательные разделы ({(profile.name if profile else '')})".strip(),
                                rows=_required_sections(ext, outline)))

    return DocumentInfo(file_name=file_name, paragraph_count=len(paras), outline=outline, groups=groups)
