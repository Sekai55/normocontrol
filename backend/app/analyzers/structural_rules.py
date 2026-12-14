"""
Структурный анализатор.

Проверяет ту часть расширенного профиля (см. Profile.extended_rules), которую
реально можно проверить по содержимому .docx через python-docx: наличие
обязательных разделов, оформление заголовков (регистр, точка, подчёркивание,
выравнивание), тип кавычек, базовые требования к списку источников, буквенную
нумерацию приложений, оформление листингов кода.

Титульный лист, автооглавление и листинги кода в проверках текста (кавычки,
регистр и т.п.) НЕ участвуют: у титульного листа свой образец оформления, а
в коде допустимы прямые кавычки и любой регистр.

Сознательно НЕ проверяется (требует рендеринга документа или внешних данных):
- фактический номер страницы у раздела;
- итоговый объём работы в страницах (volume.min_pages/max_pages);
- соответствие темы приказу ректора (assignment.topic_must_match_order);
- содержимое самого титульного листа (title_page.template).
Эти пункты профиля используются только как справочная информация для человека
(отдаются как есть через GET /api/profiles/{id}/extended).
"""
import re
from typing import List, Optional

from docx import Document
from docx.text.paragraph import Paragraph

from app.schemas import StructuralIssue
from app.docx_utils import (
    ALIGNMENT_MAP,
    ALIGNMENT_MAP_REVERSE,
    CHAPTER_RE,
    SECTION_RE,
    DocContext,
    _is_heading,
    build_context,
    classify_paragraph,
    is_toc_paragraph,
    norm_title,
    _resolve_pf,
    numbered_heading_kind,
    structural_title_of,
    excerpt_of,
    iter_header_footer_paragraphs,
    paragraph_has_page_field,
)

# Буквы, которые ГОСТ запрещает использовать для нумерации приложений
FORBIDDEN_APPENDIX_LETTERS = {"Ё", "З", "Й", "О", "Ч", "Ь", "Ы", "Ъ"}
RUSSIAN_UPPER = [c for c in "АБВГДЕЖЗИКЛМНОПРСТУФХЦШЩЭЮЯ" if c not in FORBIDDEN_APPENDIX_LETTERS]

APPENDIX_HEADING_RE = re.compile(r"^ПРИЛОЖЕНИЕ\s+([А-ЯЁ])\b", re.IGNORECASE)

# Для КР это «СОДЕРЖАНИЕ», для ВКР — «ОГЛАВЛЕНИЕ»; п. 6.1.9 допускает оба варианта
TOC_ALIASES = {"СОДЕРЖАНИЕ", "ОГЛАВЛЕНИЕ", "ОГЛАВЛЕНИЕ (СОДЕРЖАНИЕ)"}

# Виды абзацев, которые не участвуют в проверках текста
SKIPPED_KINDS = ("title_page", "special_page", "toc", "code", "empty", "unclassified_heading")


def _find_paragraph_index_by_title(doc: Document, title: str) -> Optional[int]:
    """Ищет параграф-заголовок, совпадающий (без учёта регистра и точки в конце) с title."""
    target = norm_title(title)
    accepted = TOC_ALIASES if target in TOC_ALIASES else {target}
    for idx, p in enumerate(doc.paragraphs):
        if is_toc_paragraph(p):
            continue
        if norm_title(p.text) in accepted:
            return idx
    return None


def _case_ok(mode: Optional[str], text: str) -> bool:
    """mode: 'uppercase' — все буквы прописные; 'capitalize' — первая буква прописная; иначе — не проверяем."""
    if mode == "uppercase":
        return text == text.upper()
    if mode == "capitalize":
        return text[:1] == text[:1].upper()
    return True


def _check_heading_style(paragraph: Paragraph, rules: dict, idx: int, section_label: str) -> List[StructuralIssue]:
    issues: List[StructuralIssue] = []
    text = paragraph.text.strip()

    if not _case_ok(rules.get("case"), text):
        issues.append(StructuralIssue(
            paragraph=idx + 1, excerpt=excerpt_of(text), type="heading_case",
            message=f'Заголовок "{section_label}" должен быть набран прописными буквами',
            expected=text.upper(), severity="error",
        ))

    if rules.get("dot_at_end") is False and text.endswith("."):
        issues.append(StructuralIssue(
            paragraph=idx + 1, excerpt=excerpt_of(text), type="heading_dot",
            message=f'В конце заголовка "{section_label}" не должно быть точки',
            expected=text.rstrip("."), severity="error",
        ))

    if rules.get("underline") is False and any(run.underline for run in paragraph.runs):
        issues.append(StructuralIssue(
            paragraph=idx + 1, excerpt=excerpt_of(text), type="heading_underline",
            message=f'Заголовок "{section_label}" не должен быть подчёркнут',
            severity="warning",
        ))

    expected_alignment = rules.get("alignment")
    if expected_alignment:
        expected_enum = ALIGNMENT_MAP.get(expected_alignment)
        current_enum = _resolve_pf(paragraph, "alignment")
        if expected_enum is not None and current_enum != expected_enum:
            issues.append(StructuralIssue(
                paragraph=idx + 1, excerpt=excerpt_of(text), type="heading_alignment",
                message=(
                    f'Заголовок "{section_label}" должен быть выровнен '
                    f'{"по центру" if expected_alignment == "center" else expected_alignment}'
                ),
                expected=ALIGNMENT_MAP_REVERSE.get(expected_enum, expected_alignment),
                severity="error",
            ))

    return issues


def _check_structure_sections(doc: Document, extended: dict) -> List[StructuralIssue]:
    issues: List[StructuralIssue] = []
    structure = extended.get("structure", {}).get("elements", [])
    heading_rules = extended.get("headings", {}).get("structural", {})

    for element in structure:
        title = element.get("title")
        if not title or element.get("flexible_title"):
            # Раздел без фиксированного названия (например, "main" — главы
            # основной части, которые автор называет содержательно, см.
            # п. 6.4.5 СТО) проверяется отдельно, см. _check_main_chapters.
            continue
        idx = _find_paragraph_index_by_title(doc, title)
        if idx is None:
            issues.append(StructuralIssue(
                type="missing_section",
                message=f'Не найден обязательный раздел "{title}"',
                severity="error",
            ))
            continue
        issues.extend(_check_heading_style(doc.paragraphs[idx], heading_rules, idx, title))

    return issues


def _check_main_chapters(doc: Document, extended: dict, ctx: DocContext) -> List[StructuralIssue]:
    """
    Проверяет главы основной части там, где у раздела нет фиксированного
    названия (flexible_title). Ищем пронумерованные заголовки «1 Название» /
    «1.1 Название» и проверяем их по правилам headings.chapter / headings.section.

    Режим регистра задаётся в профиле (headings.chapter.case):
      uppercase  — прописными (ВКР, прил. Д СТО);
      capitalize — только первая буква прописная (КР, прил. Г СТО);
      любое другое значение — регистр не проверяется.
    """
    issues: List[StructuralIssue] = []
    structure = extended.get("structure", {}).get("elements", [])
    if not any(e.get("id") == "main" and e.get("flexible_title") for e in structure):
        return issues

    chapter_rules = extended.get("headings", {}).get("chapter", {})
    section_rules = extended.get("headings", {}).get("section", {})

    found_chapters = 0
    for idx, p in enumerate(doc.paragraphs):
        kind = classify_paragraph(idx, p, ctx)
        if kind not in ("chapter_heading", "section_heading"):
            continue
        text = p.text.strip()
        rules = chapter_rules if kind == "chapter_heading" else section_rules
        label = "главы" if kind == "chapter_heading" else "подраздела"

        # Текст заголовка без номера (при автонумерации Word номера в тексте нет)
        m = SECTION_RE.match(text) or CHAPTER_RE.match(text)
        heading_text = re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", text) if m else text

        if kind == "chapter_heading":
            found_chapters += 1

        mode = rules.get("case")
        if not _case_ok(mode, heading_text):
            if mode == "uppercase":
                issues.append(StructuralIssue(
                    paragraph=idx + 1, excerpt=excerpt_of(text), type=f"{kind.split('_')[0]}_case",
                    message=f'Заголовок {label} "{text}" должен быть набран прописными буквами',
                    expected=text.upper(), severity="error",
                ))
            else:
                issues.append(StructuralIssue(
                    paragraph=idx + 1, excerpt=excerpt_of(text), type=f"{kind.split('_')[0]}_case",
                    message=f'Заголовок {label} "{text}" должен начинаться с прописной буквы',
                    severity="warning",
                ))

        if rules.get("dot_at_end") is False and text.endswith("."):
            issues.append(StructuralIssue(
                paragraph=idx + 1, excerpt=excerpt_of(text), type=f"{kind.split('_')[0]}_dot",
                message=f'В конце заголовка {label} "{text}" не должно быть точки',
                severity="error",
            ))

        if rules.get("underline") is False and any(r.underline for r in p.runs):
            issues.append(StructuralIssue(
                paragraph=idx + 1, excerpt=excerpt_of(text), type=f"{kind.split('_')[0]}_underline",
                message=f'Заголовок {label} "{text}" не должен быть подчёркнут',
                severity="warning",
            ))

    if found_chapters == 0:
        issues.append(StructuralIssue(
            type="missing_main_chapters",
            message=(
                'Не найдено ни одной пронумерованной главы основной части. '
                'Заголовок главы распознаётся по виду «1 Название» (короткая строка '
                'без точки в конце) либо по стилю заголовка / полужирному начертанию. '
                'Раздел «ОСНОВНАЯ ЧАСТЬ» отдельным заголовком не предусмотрен '
                '(п. 6.4.5, 6.1.9 СТО)'
            ),
            severity="warning",
        ))

    return issues


def _check_code_listings(doc: Document, extended: dict, ctx: DocContext) -> List[StructuralIssue]:
    """
    Проверяет оформление листингов программного кода, если в профиле задан
    раздел code_listings (требование не из СТО 7.3-2.5.02-2023, а дополнительное
    указание пользователя: Courier New, 12 пт).

    Замечания выдаются не чаще одного на абзац по каждому параметру, чтобы
    листинг на сотни строк не превращался в сотни одинаковых ошибок.
    """
    issues: List[StructuralIssue] = []
    listings_cfg = extended.get("code_listings")
    if not listings_cfg:
        return issues

    expected_font = listings_cfg.get("font_name")
    expected_size = listings_cfg.get("font_size")

    for idx, p in enumerate(doc.paragraphs):
        if classify_paragraph(idx, p, ctx) != "code":
            continue

        font_reported = size_reported = False
        for run in p.runs:
            if not run.text.strip():
                continue
            if not font_reported and expected_font and run.font.name and run.font.name != expected_font:
                font_reported = True
                issues.append(StructuralIssue(
                    paragraph=idx + 1, excerpt=excerpt_of(p.text), type="code_font",
                    message=f'Листинг кода набран шрифтом "{run.font.name}", ожидается "{expected_font}"',
                    expected=expected_font, severity="error",
                ))
            actual_size = run.font.size.pt if run.font.size else None
            if not size_reported and expected_size and actual_size and abs(actual_size - expected_size) > 0.1:
                size_reported = True
                issues.append(StructuralIssue(
                    paragraph=idx + 1, excerpt=excerpt_of(p.text), type="code_font_size",
                    message=f'Размер шрифта листинга — {actual_size} пт, ожидается {expected_size} пт',
                    expected=str(expected_size), severity="error",
                ))

    return issues


def _check_quote_marks(doc: Document, extended: dict, ctx: DocContext) -> List[StructuralIssue]:
    issues: List[StructuralIssue] = []
    if extended.get("special_rules", {}).get("quote_marks") != "«»":
        return issues

    straight_quote_count = 0
    for idx, p in enumerate(doc.paragraphs):
        if classify_paragraph(idx, p, ctx) in SKIPPED_KINDS:
            continue  # титульный лист, оглавление и код (там прямые кавычки допустимы)
        straight_quote_count += p.text.count('"')

    if straight_quote_count > 0:
        issues.append(StructuralIssue(
            type="quote_marks",
            message=(
                f'В тексте встречаются прямые кавычки " вместо кавычек-ёлочек «» '
                f'(найдено вхождений: {straight_quote_count})'
            ),
            expected="«»",
            severity="warning",
        ))
    return issues


def _check_appendix_lettering(doc: Document, extended: dict) -> List[StructuralIssue]:
    issues: List[StructuralIssue] = []
    if extended.get("appendices", {}).get("lettering") != "russian_uppercase":
        return issues

    found_letters: List[str] = []
    for idx, p in enumerate(doc.paragraphs):
        match = APPENDIX_HEADING_RE.match(norm_title(p.text))
        if match:
            letter = match.group(1).upper()
            found_letters.append(letter)
            if letter in FORBIDDEN_APPENDIX_LETTERS:
                issues.append(StructuralIssue(
                    paragraph=idx + 1, excerpt=excerpt_of(p.text), type="appendix_letter_forbidden",
                    message=f'Буква "{letter}" не может использоваться для обозначения приложения (ГОСТ)',
                    severity="error",
                ))

    expected_sequence = RUSSIAN_UPPER[:len(found_letters)]
    if found_letters and found_letters != expected_sequence:
        issues.append(StructuralIssue(
            type="appendix_letter_order",
            message="Приложения должны быть обозначены буквами по порядку (А, Б, В...), пропуская запрещённые",
            expected=", ".join(expected_sequence), severity="warning",
        ))

    return issues


def _check_page_numbering(doc: Document, extended: dict) -> List[StructuralIssue]:
    """
    Проверяет номер страницы в колонтитуле по pagination.position
    ("top-right" и т.п.), pagination.font_name/font_size (п. 6.5 СТО).

    Что проверяется: есть ли вообще поле номера страницы в нужном виде
    колонтитула (header при "top-*", footer при "bottom-*"), совпадает ли
    горизонтальное выравнивание абзаца с полем и шрифт/размер поля.

    Сознательно НЕ проверяется: фактический номер, с которого начинается
    печать (pagination.start_from_page), и скрытие номера на первых страницах
    (hide_on_first_pages) — Word поддерживает это разными способами (разбивка
    на секции, "Особый колонтитул для первой страницы", ручной сброс нумерации
    через w:pgNumType), надёжно отличить "скрыто по правилам" от "забыли
    поставить" без ложных срабатываний по одному .docx не получится.
    """
    issues: List[StructuralIssue] = []
    pagination = extended.get("pagination")
    if not pagination or not pagination.get("enabled"):
        return issues

    position = pagination.get("position", "")
    vertical, _, horizontal = position.partition("-")
    if vertical not in ("top", "bottom"):
        return issues

    container_label = "верхнем колонтитуле" if vertical == "top" else "нижнем колонтитуле"
    ALIGN_RU = {"left": "левому краю", "center": "центру", "right": "правому краю"}
    expected_font = pagination.get("font_name")
    expected_size = pagination.get("font_size")

    candidates = iter_header_footer_paragraphs(doc, vertical)
    field_paragraphs = [p for _, p in candidates if paragraph_has_page_field(p)]

    if not field_paragraphs:
        issues.append(StructuralIssue(
            type="missing_page_number",
            message=(
                f'В {container_label} не найдено поле номера страницы (Вставка → '
                f'Номер страницы в Word, а не набранная вручную цифра — руками '
                f'проставленные номера "съедут" при любой правке текста)'
            ),
            severity="warning",
        ))
        return issues

    # Достаточно проверить один экземпляр (обычно все секции используют один
    # и тот же колонтитул через "Как в предыдущем разделе")
    p = field_paragraphs[0]
    if horizontal:
        expected_enum = ALIGNMENT_MAP.get(horizontal)
        current_enum = _resolve_pf(p, "alignment")
        if expected_enum is not None and current_enum != expected_enum:
            issues.append(StructuralIssue(
                type="page_number_alignment",
                message=f'Номер страницы должен быть выровнен по {ALIGN_RU.get(horizontal, horizontal)}',
                expected=ALIGNMENT_MAP_REVERSE.get(expected_enum, horizontal),
                excerpt=excerpt_of(p.text) or "[номер страницы]",
                severity="warning",
            ))

    for run in p.runs:
        if expected_font and run.font.name and run.font.name != expected_font:
            issues.append(StructuralIssue(
                type="page_number_font",
                message=f'Шрифт номера страницы — "{run.font.name}", ожидается "{expected_font}"',
                expected=expected_font, severity="warning",
            ))
            break
    for run in p.runs:
        actual_size = run.font.size.pt if run.font.size else None
        if expected_size and actual_size and abs(actual_size - expected_size) > 0.1:
            issues.append(StructuralIssue(
                type="page_number_size",
                message=f'Размер шрифта номера страницы — {actual_size} пт, ожидается {expected_size} пт',
                expected=str(expected_size), severity="warning",
            ))
            break

    return issues


def _check_required_flags(doc: Document, extended: dict) -> List[StructuralIssue]:
    """Проверяет special_rules.*_required через наличие соответствующего заголовка."""
    issues: List[StructuralIssue] = []
    special = extended.get("special_rules", {})

    for flag, expected_title in (("assignment_required", "ЗАДАНИЕ"), ("abstract_required", "РЕФЕРАТ")):
        if special.get(flag) and _find_paragraph_index_by_title(doc, expected_title) is None:
            issues.append(StructuralIssue(
                type="missing_section",
                message=f'Согласно профилю обязателен раздел "{expected_title}", но он не найден в документе',
                severity="error",
            ))

    return issues


class StructuralRulesAnalyzer:
    """Оркестрирует все структурные проверки расширенного профиля."""

    name = "structural_rules"

    def analyze(self, doc: Document, extended_rules: dict) -> List[StructuralIssue]:
        if not extended_rules:
            return []
        ctx = build_context(doc, extended_rules)
        issues: List[StructuralIssue] = []
        issues.extend(_check_structure_sections(doc, extended_rules))
        issues.extend(_check_main_chapters(doc, extended_rules, ctx))
        issues.extend(_check_required_flags(doc, extended_rules))
        issues.extend(_check_quote_marks(doc, extended_rules, ctx))
        issues.extend(_check_appendix_lettering(doc, extended_rules))
        issues.extend(_check_code_listings(doc, extended_rules, ctx))
        issues.extend(_check_page_numbering(doc, extended_rules))
        return issues
