"""
Проверка списка использованных источников (отдельный раздел отчёта).

Основание: СТО 7.3-2.5.02-2023, раздел 7 (п. 7.1–7.7) и приложение Л «Пример
оформления списка использованных источников»; ГОСТ Р 7.0.100-2018.

КАЖДАЯ запись списка проверяется отдельно, результат возвращается для всех
записей — в том числе без замечаний (ReferenceEntry.issues == []), чтобы по
отчёту было видно, что источник проверен.

Что проверяется для каждой записи
---------------------------------
- нумерация (п. 7.1.2): арабская цифра и точка, порядок 1, 2, 3...;
- заголовок описания «Фамилия, И. О.» (п. 7.3), число авторов: 4 автора —
  описание с заглавия, 5 и более — первые три и «[и др.]» (п. 7.3.4–7.3.5);
- условные разделительные знаки (п. 7.2.5–7.2.6): « . – » между областями,
  пробелы до и после « : », « / », « // », « ; »; точка в конце описания;
- наличие года издания и области выходных данных «Город : Издательство, Год»;
- места издания не сокращаются: «Москва», а не «М.» (п. 7.2.9);
- объём «N с.» у книг, страницы «С. N–M» у статей;
- ISBN / ISSN: формат и контрольная цифра;
- электронные ресурсы (п. 7.6): метка «URL :» и «(дата обращения : ДД.ММ.ГГГГ)»;
- парность скобок и кавычек, «ёлочки» вместо прямых кавычек, лишние пробелы.

Что проверяется для списка в целом
----------------------------------
- минимальное количество источников (references.min_count);
- алфавитный порядок «слово за словом», кириллица — до латиницы (п. 7.1.3);
- повторяющиеся записи; смешение ручной и автоматической нумерации.

Чего НЕ проверяется (требует знания самих изданий): правильность выходных
данных по существу (издательство, город, число страниц), существование URL.

Принцип: лучше пропустить спорное, чем выдать ложное замечание, поэтому
для неоднозначных случаев используется severity="info"/"warning", а не "error".
"""
import datetime
import re
from typing import Dict, List, Optional, Set, Tuple

from docx import Document

from app import docx_utils
from app.docx_utils import _has_numbering, excerpt_of
from app.schemas import ReferenceEntry, ReferenceIssue, ReferencesReport

# ---------------------------------------------------------------------------
# Регулярные выражения
# ---------------------------------------------------------------------------

SURNAME = r"[А-ЯЁA-Z][а-яёa-z]+(?:[-'’][А-ЯЁA-Z]?[а-яёa-z]+)*"
INITIALS = r"[А-ЯЁA-Z]\.(?:\s?[А-ЯЁA-Z]\.)?"

URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
NUM_PREFIX_RE = re.compile(r"^(\d+)\s*([.)]?)\s+")

HEADER_OK_RE = re.compile(rf"^{SURNAME},\s{INITIALS}(?=\s|$)")
HEADER_NO_COMMA_RE = re.compile(rf"^{SURNAME}\s{INITIALS}(?=\s)")
HEADER_INITIALS_FIRST_RE = re.compile(rf"^{INITIALS}\s{SURNAME}(?=[\s,.])")
AUTHOR_RE = re.compile(rf"{INITIALS}\s{SURNAME}")

YEAR_RE = re.compile(r"(?<!\d)(?:1[5-9]|20)\d\d(?!\d)")
# «Город : Издательство, Год» или «Город, Год»
PUB_RE = re.compile(
    r"[–—\-]\s+[А-ЯЁA-Z\[][^–:;/]{1,45}?(?:\s:\s[^–]+?)?,\s*(?:1[5-9]|20)\d\d"
)
# то же, но с неверными пробелами вокруг двоеточия после места издания
PUB_COLON_BAD_RE = re.compile(
    r"[–—\-]\s+(?!URL)[А-ЯЁA-Z\[][^–:;/]{1,40}?(?:(?<=\S):\s|\s:(?=\S))[^–]+?,\s*(?:1[5-9]|20)\d\d"
)
EXTENT_RE = re.compile(
    r"\d\]?\s*(?:[сc]\.|pp?\.|S\.|т\.|к\.|л\.|атл\.)|CD-?ROM|DVD|электрон|глобус|модель|папк|\bдиск",
    re.IGNORECASE,
)
PAGES_BOOK_RE = re.compile(r"\d\]?\s*(?:[сc]|pp?|S)\.")
PAGES_ARTICLE_RE = re.compile(r"[СC]\.\s*\d")

PLACE_ABBREV_RE = re.compile(r"–\s+(М|СПб|Спб|СПБ|Л|Мн|Н\.\s?Новгород)\.\s*(?=[:,–])")

LAW_RE = re.compile(
    r"^(Российская Федерация|РФ\b|Федеральн\w+ закон|Конституция|\w+ кодекс|Постановление|Приказ|Указ|Распоряжение)",
    re.IGNORECASE,
)
STD_RE = re.compile(r"^(ГОСТ|ОСТ|СТО|СП|СНиП|СанПиН|РД|ТУ|ISO|IEC)\b")
PATENT_RE = re.compile(r"^(Авторское свидетельство|Патент|Заявка|Пат\.)", re.IGNORECASE)
DATE_ANY_RE = re.compile(r"(?<!\d)\d{2}\.\d{2}\.(?:\d{4}|\d{2})(?!\d)")   # в патентах год бывает двузначным: «30.03.83»

KIND_LABELS = {
    "book": "книга / издание",
    "article": "статья / составная часть",
    "electronic": "электронный ресурс",
    "standard": "стандарт",
    "law": "нормативный акт",
    "patent": "патентный документ",
}


# ---------------------------------------------------------------------------
# Вспомогательные функции
# ---------------------------------------------------------------------------

def _isbn_valid(digits: str) -> bool:
    if len(digits) == 13 and digits.isdigit():
        return sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(digits)) % 10 == 0
    if len(digits) == 10 and digits[:9].isdigit() and (digits[9].isdigit() or digits[9] == "X"):
        vals = [int(d) for d in digits[:9]] + [10 if digits[9] == "X" else int(digits[9])]
        return sum((10 - i) * v for i, v in enumerate(vals)) % 11 == 0
    return False


def _issn_valid(issn: str) -> bool:
    digits = issn.replace("-", "").upper()
    if len(digits) != 8 or not digits[:7].isdigit():
        return False
    total = sum(int(d) * (8 - i) for i, d in enumerate(digits[:7]))
    check = (11 - total % 11) % 11
    return digits[7] == ("X" if check == 10 else str(check))


def _sort_key(body: str) -> Tuple[int, Tuple[str, ...]]:
    """
    Ключ алфавитной сортировки «слово за словом» (п. 7.1.3): регистр, «ё»=«е» и
    знаки препинания не учитываются; кириллица идёт до латиницы.
    """
    s = body.casefold().replace("ё", "е")
    words = tuple(re.findall(r"[^\W_]+", s))[:10]
    first = words[0][0] if words else ""
    if first.isdigit():
        group = -1
    elif "а" <= first <= "я":
        group = 0
    elif "a" <= first <= "z":
        group = 1
    else:
        group = 2
    return group, words


def _misplaced(keys: list) -> Tuple[List[int], Set[int]]:
    """Минимальный набор записей, нарушающих порядок (по наибольшей неубывающей подпоследовательности)."""
    n = len(keys)
    if n < 2:
        return [], set(range(n))
    best = [1] * n
    prev = [-1] * n
    for i in range(n):
        for j in range(i):
            if keys[j] <= keys[i] and best[j] + 1 > best[i]:
                best[i] = best[j] + 1
                prev[i] = j
    end = max(range(n), key=lambda i: best[i])
    kept: Set[int] = set()
    while end != -1:
        kept.add(end)
        end = prev[end]
    return [i for i in range(n) if i not in kept], kept


class _Collector:
    """Накапливает замечания к одной записи."""

    def __init__(self, entry: Optional[int], paragraph: Optional[int]):
        self.entry = entry
        self.paragraph = paragraph
        self.items: List[ReferenceIssue] = []

    def add(self, type_: str, message: str, severity: str = "warning", expected: Optional[str] = None):
        self.items.append(ReferenceIssue(
            entry=self.entry, paragraph=self.paragraph, type=type_,
            message=message, severity=severity, expected=expected,
        ))


# ---------------------------------------------------------------------------
# Проверка одной записи
# ---------------------------------------------------------------------------

def check_entry(raw: str, autonumbered: bool, expected_number: int,
                today: Optional[datetime.date] = None,
                col: Optional[_Collector] = None) -> Tuple[str, List[ReferenceIssue]]:
    """
    Проверяет одну запись списка. Возвращает (вид источника, список замечаний).
    raw — текст абзаца как есть; autonumbered — номер проставляет автонумерация Word.
    """
    today = today or datetime.date.today()
    col = col or _Collector(expected_number, None)
    add = col.add

    # --- пробелы в начале записи / двойные пробелы ---
    if raw[:1].isspace():
        add("ref_spaces", "в начале записи стоят пробелы или табуляция — абзацный отступ "
            "задают форматированием абзаца, а не пробелами")
    stripped = raw.strip()
    if re.search(r"\S {2,}\S", stripped):
        add("ref_spaces", "в записи есть двойные (лишние) пробелы")

    text = re.sub(r"\s+", " ", stripped)

    # --- номер ---
    m = NUM_PREFIX_RE.match(text)
    if m:
        number = int(m.group(1))
        body = text[m.end():]
        if autonumbered:
            add("ref_number_format", "номер набран вручную поверх автоматической нумерации Word — "
                "он будет продублирован («1. 1. Иванов...»)")
        elif m.group(2) != ".":
            add("ref_number_format", f"после номера ставится точка: «{number}. » (п. 7.1.2)", expected=f"{number}.")
        if number != expected_number:
            add("ref_number_sequence", f"номер {number}, по порядку должен быть {expected_number} "
                "(сквозная нумерация без пропусков, п. 7.1.2)", expected=str(expected_number))
    else:
        body = text
        if not autonumbered:
            add("ref_no_number", "у записи нет порядкового номера — в списке применяется общая нумерация "
                "арабскими цифрами с точкой (п. 7.1.2)", severity="error", expected=f"{expected_number}.")

    if len(body) < 25:
        add("ref_too_short", "слишком короткое описание — возможно, это не запись списка, а лишний абзац", "info")
        return "book", col.items

    if body[:1].islower():
        add("ref_header_format", "запись начинается со строчной буквы")

    # --- подготовка текста для анализа ---
    clean = URL_RE.sub("<URL>", body)
    is_url = bool(URL_RE.search(body)) or bool(re.search(r"\bURL\b", body))
    is_article = " // " in clean
    is_std = bool(STD_RE.match(body))
    is_law = bool(LAW_RE.match(body))
    is_patent = bool(PATENT_RE.match(body))
    if is_patent:
        kind = "patent"
    elif is_std:
        kind = "standard"
    elif is_law:
        kind = "law"
    elif is_url:
        kind = "electronic"
    elif is_article:
        kind = "article"
    else:
        kind = "book"

    # --- заголовок описания (автор) ---
    header_present = False
    if HEADER_OK_RE.match(body):
        header_present = True
    elif HEADER_NO_COMMA_RE.match(body):
        header_present = True
        add("ref_header_format", "после фамилии автора в заголовке описания нужна запятая: «Фамилия, И. О.» "
            "(п. 7.3, приложение Л)", expected="Фамилия, И. О.")
    elif HEADER_INITIALS_FIRST_RE.match(body):
        header_present = True
        add("ref_header_format", "в заголовке описания фамилия ставится первой: «Иванов, И. И.», "
            "а не «И. И. Иванов»", expected="Фамилия, И. О.")

    if re.search(r"(?<![А-ЯЁA-Z])[А-ЯЁA-Z]\.[А-ЯЁA-Z]\.|(?<![А-ЯЁA-Z])[А-ЯЁA-Z]\.[А-ЯЁ][а-яё]{2,}", clean):
        add("ref_initials", "инициалы отделяются пробелами: «И. О. Иванов», а не «И.О.Иванов»")

    # --- авторы в области ответственности ---
    seg = None
    if " / " in clean:
        seg = re.split(r"\s;\s|\.\s+–\s|\s//\s", clean.split(" / ", 1)[1], maxsplit=1)[0]
    if seg and not (is_std or is_law or is_patent) and re.match(rf"{INITIALS}\s{SURNAME}", seg):
        n_auth = len(AUTHOR_RE.findall(seg))
        has_et_al = bool(re.search(r"\[и др\.\]", seg))
        if n_auth >= 5:
            add("ref_authors", f"указано {n_auth} авторов — при пяти и более приводят первых трёх и «[и др.]» "
                "(п. 7.3.5)", severity="error")
        elif n_auth == 4 and header_present:
            add("ref_authors", "при четырёх авторах описание начинается с заглавия, а не с фамилии первого "
                "автора (п. 7.3.4)")
        elif has_et_al and n_auth > 3:
            add("ref_authors", "перед «[и др.]» перечисляют только первых трёх авторов (п. 7.3.5)")
        elif (not header_present and not has_et_al and 1 <= n_auth <= 3 and kind in ("book", "article")
              and not re.search(r"ред\.|сост\.|под\s|отв\.|коллектив|авт\.", clean)):
            add("ref_header_format", f"при {n_auth} авторах описание начинается с фамилии первого автора "
                "(«Иванов, И. И. Название...», п. 7.3.1–7.3.3)", "info")
    if re.search(r"(?<!\[)\bи\s+др\.(?!\])", clean) or re.search(r"\[и др\]", clean):
        add("ref_et_al", "сокращение пишут в квадратных скобках: «[и др.]» (п. 7.3.5)", expected="[и др.]")

    if header_present and kind in ("book", "article", "electronic") and " / " not in clean:
        add("ref_responsibility", "не найдена область сведений об ответственности: «/ И. О. Фамилия» "
            "после заглавия (п. 7.2.8, приложение Л)")

    # --- разделители областей ---
    if re.search(r"(?<=\s)-(?=\s)", clean):
        add("ref_dash", "области описания разделяют знаком « – » (короткое тире с пробелами), а не дефисом "
            "(п. 7.2.6)", expected="–")
    if re.search(r"(?<=\s)[—‒−](?=\s)", clean):
        add("ref_dash", "вместо длинного тире «—» используется короткое « – » (п. 7.2.6)", expected="–")
    if re.search(r"–\s*\.\s*–|–\s+–", clean):
        add("ref_empty_area", "между разделителями « – » пустая область описания — заполните или удалите")
    if (not is_std and not is_law and len(body) > 60 and " – " not in clean
            and not re.search(r"(?<=\s)[-—‒−](?=\s)", clean)):
        add("ref_dash", "области описания должны разделяться « . – » (точка и тире, п. 7.2.6)")
    elif re.search(r"(?<=[\d\)\]])\s–\s", clean):
        add("ref_dash", "перед разделителем областей « – » обычно стоит точка («. – », п. 7.2.6) — проверьте",
            "info")

    # --- пробелы вокруг предписанных знаков ---
    if re.search(r"(?<!\s)//|//(?!\s)", clean):
        add("ref_punct", "знак «//» отделяется пробелами с обеих сторон (п. 7.2.6)", expected=" // ")
    for mm in re.finditer(r"(?<![/<])/(?![/>])", clean):
        left, right = clean[mm.start() - 1:mm.start()], clean[mm.end():mm.end() + 1]
        one_sided = (left == " ") != (right == " ")
        glued_names = left.isalpha() and right.isupper()
        if (one_sided or glued_names) and not (left.isdigit() and right.isdigit()):
            add("ref_punct", "знак «/» отделяется пробелами с обеих сторон: «Название / И. О. Фамилия» (п. 7.2.6)",
                expected=" / ")
            break
    if re.search(r"(?<=\S);", clean):
        add("ref_punct", "перед точкой с запятой нужен пробел: « ; » (п. 7.2.6)", expected=" ; ")
    if re.search(r"(?<=\S)=|=(?=\S)", clean):
        add("ref_punct", "знак «=» (параллельное заглавие) отделяется пробелами с обеих сторон", expected=" = ")
    if PUB_COLON_BAD_RE.search(clean):
        add("ref_punct", "в области выходных данных двоеточие отделяется пробелами с обеих сторон: "
            "«Москва : Юрайт» (п. 7.2.6)", expected="Город : Издательство, Год")
    if re.search(r"\S ,", clean):
        add("ref_spaces", "перед запятой пробел не ставится")
    if re.search(r"(?<=[\wА-Яа-яёЁ\)\]»]) \.(?=\s|$)", clean):
        add("ref_spaces", "перед точкой пробел не ставится")
    if re.search(r",(?=[A-Za-zА-Яа-яЁё«\[])", clean):
        add("ref_spaces", "после запятой нужен пробел")
    if re.search(r"(?<=[а-яё]{2})\.(?=[А-ЯЁ][а-яё])", clean):
        add("ref_spaces", "после точки нужен пробел")

    # --- скобки и кавычки ---
    if (clean.count("(") != clean.count(")") or clean.count("[") != clean.count("]")
            or clean.count("«") != clean.count("»")):
        add("ref_brackets", "не закрыта (или лишняя) скобка либо кавычка: проверьте «( )», «[ ]», «« »»")
    if '"' in clean:
        add("ref_brackets", 'вместо прямых кавычек " используются кавычки-«ёлочки»', expected="«»")

    # --- год и выходные данные ---
    tmp = re.sub(r"(?:ISBN|ISSN|ISMN)[^–;(]*", " ", clean)
    tmp = re.sub(r"\(\s*дата[^)]*\)", " ", tmp, flags=re.IGNORECASE)
    tmp = re.sub(r"№\s*[\d/\-]+", " ", tmp)
    years = [int(y) for y in YEAR_RE.findall(tmp)]
    has_year = bool(years) or bool(DATE_ANY_RE.search(tmp))
    if not has_year and not is_url:
        add("ref_year", "не указан год издания", severity="error")
    elif years and max(years) > today.year:
        add("ref_year", f"год издания {max(years)} позже текущего")

    has_isbn = "ISBN" in clean
    pub_ok = bool(PUB_RE.search(clean))
    if (not is_url and not is_article and not is_patent and years and (has_isbn or PAGES_BOOK_RE.search(clean))
            and not pub_ok and not PUB_COLON_BAD_RE.search(clean)):
        add("ref_publication", "не найдена область выходных данных вида «Город : Издательство, Год» (п. 7.2.6)",
            expected="Город : Издательство, Год")
    if PLACE_ABBREV_RE.search(clean):
        add("ref_place", "место издания не сокращают: «Москва», «Санкт-Петербург», а не «М.», «СПб.» (п. 7.2.9)")

    # --- объём / страницы ---
    if not is_url and has_year:
        if is_article:
            if not PAGES_ARTICLE_RE.search(clean):
                add("ref_pages", "у статьи не указаны страницы: «– С. 134–138» (п. 7.7)")
        elif not EXTENT_RE.search(clean) and kind in ("book", "standard", "law", "patent"):
            add("ref_pages", "не указан объём издания: «– 215 с.» (п. 7.2.8, приложение Л)")
    if re.search(r"\d[сc]\.(?!\w)", clean):
        add("ref_pages", "между числом и «с.» нужен пробел: «215 с.»")

    # --- ISBN / ISSN ---
    if "ISBN" in clean:
        found = False
        for mm in re.finditer(r"ISBN(\s*)([0-9][0-9Xx\-\s]{7,22}[0-9Xx])", clean):
            found = True
            if mm.group(1) == "":
                add("ref_isbn", "после «ISBN» нужен пробел: «ISBN 978-5-...»")
            num = mm.group(2)
            if re.search(r"\s", num.strip()):
                add("ref_isbn", f"лишний пробел внутри номера ISBN: «{num.strip()}»")
            digits = re.sub(r"[\s\-]", "", num).upper()
            if len(digits) not in (10, 13):
                add("ref_isbn", f"в ISBN {len(digits)} цифр — должно быть 10 или 13")
            elif not _isbn_valid(digits):
                add("ref_isbn", f"контрольная цифра ISBN «{num.strip()}» не сходится — проверьте номер по изданию",
                    "info")
        if not found:
            add("ref_isbn", "после «ISBN» не найден номер")
    if "ISSN" in clean:
        mm = re.search(r"ISSN\s*(\d{4}-\d{3}[\dXx])", clean)
        if not mm:
            add("ref_isbn", "ISSN должен иметь вид «ISSN 1234-5678»")
        elif not _issn_valid(mm.group(1)):
            add("ref_isbn", f"контрольная цифра ISSN «{mm.group(1)}» не сходится — проверьте номер", "info")

    # --- электронный ресурс (п. 7.6) ---
    if URL_RE.search(body):
        mm = re.search(r"\bURL(\s*):(\s*)(?=(?:https?://|www\.))", body)
        if not mm:
            if not re.search(r"\bURL\b", body):
                add("ref_url", "перед электронным адресом нужна метка «URL : » (п. 7.6)", expected="URL : http://...")
        else:
            if mm.group(1) != " ":
                add("ref_url", "метка пишется «URL : » — пробел до и после двоеточия (п. 7.2.6)", expected="URL : ")
            elif mm.group(2) != " ":
                add("ref_url", "после «URL :» нужен пробел перед адресом", expected="URL : ")
    if is_url:
        d = re.search(r"\(\s*дата\s+обращения\s*(:?)\s*([^)]*)\)", body, re.IGNORECASE)
        if not d:
            if not re.search(r"Дата\s+публикации", body, re.IGNORECASE):
                add("ref_access_date", "для электронного ресурса обязательна «(дата обращения : ДД.ММ.ГГГГ)» (п. 7.6)",
                    severity="error", expected="(дата обращения : 14.04.2018)")
        else:
            inner = d.group(2).strip()
            dm = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})\.?", inner)
            if not dm:
                add("ref_access_date", f"дата обращения «{inner}» не соответствует формату ДД.ММ.ГГГГ",
                    severity="error", expected="ДД.ММ.ГГГГ")
            else:
                try:
                    dt = datetime.date(int(dm.group(3)), int(dm.group(2)), int(dm.group(1)))
                    if dt > today:
                        add("ref_access_date", f"дата обращения {inner} позже сегодняшнего дня", severity="error")
                except ValueError:
                    add("ref_access_date", f"дата обращения «{inner}» — такой даты не существует", severity="error")
            if not re.search(r"дата\s+обращения\s:\s\d", body, re.IGNORECASE):
                add("ref_access_date",
                    "в «(дата обращения : ...)» двоеточие отделяется пробелами с обеих сторон (п. 7.6)",
                    expected="(дата обращения : 14.04.2018)")

    # --- точка в конце ---
    if not body.rstrip().endswith("."):
        add("ref_end_period", "в конце библиографического описания ставится точка (п. 7.2.6)", expected=".")

    return kind, col.items


# ---------------------------------------------------------------------------
# Анализатор списка в целом
# ---------------------------------------------------------------------------

class ReferencesChecker:
    name = "references_checker"

    def analyze(self, doc: Document, extended: dict) -> Optional[ReferencesReport]:
        refs_cfg = (extended or {}).get("references")
        if not refs_cfg:
            return None

        ctx = docx_utils.build_context(doc, extended)
        if ctx.reference_start is None:
            return ReferencesReport(found=False)

        paras = doc.paragraphs
        indices = sorted(ctx.reference_indices)
        today = datetime.date.today()

        entries: List[ReferenceEntry] = []
        list_issues: List[ReferenceIssue] = []
        bodies: List[str] = []
        autonum_flags: List[bool] = []
        groups: List[int] = []
        group_id = 0
        prev_idx: Optional[int] = None

        for pos, idx in enumerate(indices, start=1):
            p = paras[idx]
            # новая группа, если между записями есть подзаголовок («Нормативные акты» и т.п.)
            if prev_idx is not None and any(paras[k].text.strip() for k in range(prev_idx + 1, idx)):
                group_id += 1
            prev_idx = idx
            groups.append(group_id)

            autonum = _has_numbering(p)
            autonum_flags.append(autonum)
            col = _Collector(pos, idx + 1)
            kind, issues = check_entry(p.text, autonum, pos, today, col)

            text = re.sub(r"\s+", " ", p.text.strip())
            m = NUM_PREFIX_RE.match(text)
            body = text[m.end():] if m else text
            bodies.append(body)

            entries.append(ReferenceEntry(
                number=pos, paragraph=idx + 1, excerpt=excerpt_of(body, 90),
                kind=kind, kind_label=KIND_LABELS.get(kind, kind), issues=issues,
            ))

        total = len(entries)

        # --- список в целом ---
        if total == 0:
            list_issues.append(ReferenceIssue(
                type="ref_count", severity="error",
                message="после заголовка списка не найдено ни одной записи"))
            return ReferencesReport(found=True, total=0, entries=[], list_issues=list_issues)

        min_count = refs_cfg.get("min_count") or 0
        if min_count and total < min_count:
            list_issues.append(ReferenceIssue(
                type="ref_count", severity="error", expected=str(min_count),
                message=f"в списке {total} источников, требуется не менее {min_count} (прил. А СТО, «35/20» для ВКБР)"))
        min_recent = refs_cfg.get("min_count_last_years") or 0
        if min_recent:
            recent = 0
            for b in bodies:
                scrub = re.sub(r"ISBN[^–;(]*|\(\s*дата[^)]*\)", " ", URL_RE.sub(" ", b))
                ys = [int(y) for y in YEAR_RE.findall(scrub)]
                if ys and max(ys) >= today.year - 5:
                    recent += 1
            if recent < min_recent:
                list_issues.append(ReferenceIssue(
                    type="ref_count", severity="info",
                    message=(f"источников последних 5 лет (с {today.year - 5} г.): {recent}. В СТО требование «35/20» "
                             f"не расшифровано — если вторая цифра означает свежие источники, нужно не менее {min_recent}")))

        if any(autonum_flags) and not all(autonum_flags):
            list_issues.append(ReferenceIssue(
                type="ref_number_format", severity="warning",
                message="часть записей пронумерована автоматически, часть — вручную: используйте один способ"))

        # --- дубликаты ---
        seen: Dict[str, int] = {}
        for e, b in zip(entries, bodies):
            key = re.sub(r"[\W_]+", "", b.casefold())
            if key in seen:
                e.issues.append(ReferenceIssue(
                    entry=e.number, paragraph=e.paragraph, type="ref_duplicate", severity="warning",
                    message=f"источник повторяет запись №{seen[key]}"))
            else:
                seen[key] = e.number

        # --- алфавитный порядок (п. 7.1.3) ---
        if (refs_cfg.get("ordering") or "alphabetical") == "alphabetical":
            by_group: Dict[int, List[int]] = {}
            for i, g in enumerate(groups):
                by_group.setdefault(g, []).append(i)
            for members in by_group.values():
                keys = [_sort_key(bodies[i]) for i in members]
                bad, kept = _misplaced(keys)
                kept_sorted = sorted(kept, key=lambda k: keys[k])
                for local in bad:
                    i = members[local]
                    preds = [k for k in kept_sorted if keys[k] <= keys[local]]
                    if preds:
                        hint = f"по алфавиту она должна стоять после №{entries[members[preds[-1]]].number}"
                    else:
                        hint = "по алфавиту она должна стоять в начале списка"
                    cyr_after_lat = keys[local][0] == 0 and any(keys[k][0] == 1 for k in kept if k < local)
                    extra = (" Источники на иностранных языках размещают после всех русскоязычных (п. 7.1.3)."
                             if cyr_after_lat else
                             " Если нормативные акты или иностранные источники вынесены отдельной группой — "
                             "отделите её подзаголовком.")
                    entries[i].issues.append(ReferenceIssue(
                        entry=entries[i].number, paragraph=entries[i].paragraph, type="ref_order",
                        severity="warning",
                        message=f"нарушен алфавитный порядок: {hint}.{extra}"))

        return ReferencesReport(found=True, total=total, entries=entries, list_issues=list_issues)
