import { useState } from "react";
import type { ReactNode } from "react";
import { AnalyzeResult, ReferencesReport } from "../api/client";

/** Диапазон абзацев выбранного в схеме раздела: показываются только замечания внутри него. */
export interface SectionRange {
  start: number;
  end: number;
  title: string;
}

interface Props {
  result: AnalyzeResult;
  range?: SectionRange | null;
  onClearRange?: () => void;
}

const SEVERITY_STYLES: Record<string, string> = {
  high: "bg-red-100 text-red-700",
  medium: "bg-yellow-100 text-yellow-700",
  low: "bg-blue-100 text-blue-700",
  error: "bg-red-100 text-red-700",
  warning: "bg-yellow-100 text-yellow-700",
  info: "bg-blue-100 text-blue-700",
};

// Важность — общий словарь для structural (error/warning/info) и semantic (high/medium/low)
const SEVERITY_LABELS: Record<string, string> = {
  error: "ошибка",
  warning: "предупреждение",
  info: "информация",
  high: "высокая важность",
  medium: "средняя важность",
  low: "низкая важность",
};

// Тип замечания -> подпись на русском. Ключ — значение поля "type" из API
// (оно остаётся техническим идентификатором для логики/тестов, перевод — только для отображения).
const ISSUE_TYPE_LABELS: Record<string, string> = {
  // Формальные — шрифт, абзац, поля
  margins: "поля страницы",
  font_name: "название шрифта",
  font_size: "размер шрифта",
  line_spacing: "межстрочный интервал",
  first_line_indent: "отступ первой строки",
  left_indent: "левый отступ",
  alignment: "выравнивание",
  space_after: "интервал после абзаца",
  // Заголовки
  heading_font: "шрифт заголовка",
  heading_size: "размер шрифта заголовка",
  heading_alignment: "выравнивание заголовка",
  heading_first_line_indent: "отступ заголовка",
  heading_left_indent: "левый отступ заголовка",
  heading_case: "регистр заголовка",
  heading_dot: "точка в заголовке",
  heading_underline: "подчёркивание заголовка",
  // Подписи таблиц/рисунков/листингов
  caption_font: "шрифт подписи",
  caption_size: "размер шрифта подписи",
  caption_alignment: "выравнивание подписи",
  caption_first_line_indent: "отступ подписи",
  caption_left_indent: "левый отступ подписи",
  // Главы и подразделы
  chapter_case: "регистр названия главы",
  chapter_dot: "точка в названии главы",
  chapter_underline: "подчёркивание названия главы",
  section_case: "регистр названия подраздела",
  section_dot: "точка в названии подраздела",
  section_underline: "подчёркивание названия подраздела",
  missing_main_chapters: "не найдены главы основной части",
  // Разделы документа
  missing_section: "отсутствует обязательный раздел",
  // Код
  code_font: "шрифт листинга кода",
  code_font_size: "размер шрифта листинга кода",
  // Прочее структурное
  quote_marks: "кавычки",
  references_count: "количество источников",
  references_order: "порядок источников",
  appendix_letter_forbidden: "запрещённая буква приложения",
  appendix_letter_order: "порядок букв приложений",
  // Список использованных источников
  ref_no_number: "нет номера источника",
  ref_number_format: "формат номера",
  ref_number_sequence: "порядок нумерации",
  ref_header_format: "заголовок описания (автор)",
  ref_initials: "инициалы",
  ref_authors: "количество авторов",
  ref_et_al: "оформление «[и др.]»",
  ref_responsibility: "область ответственности",
  ref_dash: "разделитель областей « – »",
  ref_empty_area: "пустая область описания",
  ref_punct: "знаки препинания",
  ref_spaces: "пробелы",
  ref_brackets: "скобки и кавычки",
  ref_year: "год издания",
  ref_publication: "выходные данные",
  ref_place: "сокращение места издания",
  ref_pages: "объём / страницы",
  ref_isbn: "ISBN / ISSN",
  ref_url: "метка URL",
  ref_access_date: "дата обращения",
  ref_end_period: "точка в конце описания",
  ref_too_short: "слишком короткая запись",
  ref_duplicate: "повтор источника",
  ref_order: "алфавитный порядок",
  ref_count: "количество источников",
  // Колонтитулы
  missing_page_number: "номер страницы отсутствует",
  page_number_alignment: "выравнивание номера страницы",
  page_number_font: "шрифт номера страницы",
  page_number_size: "размер шрифта номера страницы",
};

function typeLabel(type: string): string {
  return ISSUE_TYPE_LABELS[type] || type;
}

function severityLabel(severity: string): string {
  return SEVERITY_LABELS[severity] || severity;
}

/** Сворачиваемая секция отчёта — на нативных <details>/<summary>, без лишнего состояния. */
function CollapsibleSection({
  title,
  count,
  children,
  defaultOpen = true,
}: {
  title: string;
  count: number;
  children: ReactNode;
  defaultOpen?: boolean;
}) {
  return (
    <details className="group" open={defaultOpen}>
      <summary className="cursor-pointer list-none flex items-center gap-2 text-lg font-semibold text-gray-800 mb-2">
        <span className="text-gray-400 transition-transform group-open:rotate-90 inline-block">▶</span>
        {title} <span className="text-sm font-normal text-gray-500">({count})</span>
      </summary>
      {children}
    </details>
  );
}

/** Раздел «Список источников»: результат проверки КАЖДОГО источника. */
function ReferencesSection({ report }: { report: ReferencesReport }) {
  const [onlyProblems, setOnlyProblems] = useState(false);
  const withIssues = report.entries.filter((e) => e.issues.length > 0).length;
  const errors = report.entries.reduce(
    (n, e) => n + e.issues.filter((i) => i.severity === "error").length, 0
  );
  const shown = onlyProblems ? report.entries.filter((e) => e.issues.length > 0) : report.entries;

  return (
    <CollapsibleSection title="Список источников" count={report.total}>
      <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-gray-600">
        <span>
          Проверено источников: <b>{report.total}</b>, с замечаниями: <b className={withIssues ? "text-red-600" : "text-green-700"}>{withIssues}</b>
          {errors > 0 && <> (ошибок: {errors})</>}
        </span>
        <label className="flex items-center gap-1.5 cursor-pointer select-none">
          <input type="checkbox" checked={onlyProblems} onChange={(e) => setOnlyProblems(e.target.checked)} />
          показывать только с замечаниями
        </label>
      </div>

      {report.list_issues.length > 0 && (
        <ul className="mb-3 space-y-2">
          {report.list_issues.map((issue, i) => (
            <li key={i} className="rounded-lg border border-gray-200 bg-white p-3">
              <div className="flex items-center gap-2 mb-1">
                <span className={`text-xs font-semibold px-2 py-0.5 rounded-full ${SEVERITY_STYLES[issue.severity]}`}>
                  {severityLabel(issue.severity)}
                </span>
                <span className="text-xs text-gray-500">весь список · {typeLabel(issue.type)}</span>
              </div>
              <p className="text-sm text-gray-800">{issue.message}</p>
            </li>
          ))}
        </ul>
      )}

      {shown.length === 0 ? (
        <p className="text-sm text-gray-500">Замечаний к источникам нет 🎉</p>
      ) : (
        <ul className="space-y-1.5">
          {shown.map((entry) => (
            <li
              key={entry.number}
              className={`rounded-lg border bg-white p-3 ${entry.issues.length ? "border-gray-200" : "border-green-200"}`}
            >
              <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                <span className="text-sm font-semibold text-gray-800">№ {entry.number}</span>
                <span className="text-xs text-gray-400">{entry.kind_label} · абзац {entry.paragraph}</span>
                {entry.issues.length === 0 && (
                  <span className="text-xs font-semibold px-2 py-0.5 rounded-full bg-green-100 text-green-700">✓ замечаний нет</span>
                )}
              </div>
              <p className="text-xs text-gray-600 italic mt-0.5">«{entry.excerpt}»</p>
              {entry.issues.length > 0 && (
                <ul className="mt-2 space-y-1.5">
                  {entry.issues.map((issue, j) => (
                    <li key={j} className="flex flex-wrap items-start gap-2">
                      <span className={`shrink-0 text-xs font-semibold px-2 py-0.5 rounded-full ${SEVERITY_STYLES[issue.severity]}`}>
                        {severityLabel(issue.severity)}
                      </span>
                      <span className="text-xs text-gray-500 shrink-0">{typeLabel(issue.type)}:</span>
                      <span className="text-sm text-gray-800">
                        {issue.message}
                        {issue.expected && <span className="text-green-700"> Ожидается: {issue.expected}</span>}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </li>
          ))}
        </ul>
      )}
    </CollapsibleSection>
  );
}

export default function ReportTable({ result, range = null, onClearRange }: Props) {
  const { warnings } = result;

  // Фильтр по разделу: замечания без привязки к абзацу (поля страницы, общие по списку, ИИ без номера)
  // относятся ко всему документу и при выборе раздела скрываются.
  const inRange = (p?: number | null) => !range || (p != null && p >= range.start && p <= range.end);
  const formal_issues = result.formal_issues.filter((i) => inRange(i.paragraph));
  const structural_issues = result.structural_issues.filter((i) => inRange(i.paragraph));
  const semantic_issues = result.semantic_issues.filter((i) => inRange(i.paragraph));
  const references: ReferencesReport | null | undefined = result.references
    ? {
        ...result.references,
        entries: result.references.entries.filter((e) => inRange(e.paragraph)),
        list_issues: range ? [] : result.references.list_issues,
        total: range ? result.references.entries.filter((e) => inRange(e.paragraph)).length : result.references.total,
      }
    : result.references;

  return (
    <div className="space-y-8">
      {range && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-brand-100 bg-brand-50 px-3 py-2 text-sm text-brand-700">
          <span>
            Показаны замечания только к разделу «{range.title}» (абзацы {range.start}–{range.end}).
            Замечания ко всему документу (поля, общее число источников) скрыты.
          </span>
          {onClearRange && (
            <button type="button" onClick={onClearRange} className="font-medium underline hover:no-underline">
              Показать все
            </button>
          )}
        </div>
      )}

      {warnings.length > 0 && (
        <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-800">
          {warnings.map((w, i) => (
            <div key={i}>⚠️ {w}</div>
          ))}
        </div>
      )}

      <CollapsibleSection title="Формальные ошибки" count={formal_issues.length}>
        {formal_issues.length === 0 ? (
          <p className="text-sm text-gray-500">Формальных ошибок не найдено 🎉</p>
        ) : (
          <div className="overflow-x-auto rounded-lg border border-gray-200">
            <table className="min-w-full text-sm">
              <thead className="bg-gray-100 text-gray-600">
                <tr>
                  <th className="px-3 py-2 text-left">Абзац</th>
                  <th className="px-3 py-2 text-left">Где искать (Ctrl+F в Word)</th>
                  <th className="px-3 py-2 text-left">Тип</th>
                  <th className="px-3 py-2 text-left">Текущее значение</th>
                  <th className="px-3 py-2 text-left">Ожидается</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100 bg-white">
                {formal_issues.map((issue, i) => (
                  <tr key={i}>
                    <td className="px-3 py-2 align-top">{issue.paragraph || "—"}</td>
                    <td className="px-3 py-2 align-top max-w-xs">
                      {issue.section && (
                        <div className="text-xs text-gray-400 mb-0.5">в разделе «{issue.section}»</div>
                      )}
                      {issue.excerpt && (
                        <div className="text-xs text-gray-600 italic">«{issue.excerpt}»</div>
                      )}
                    </td>
                    <td className="px-3 py-2 align-top text-xs text-gray-600">{typeLabel(issue.type)}</td>
                    <td className="px-3 py-2 align-top text-red-600">{issue.current}</td>
                    <td className="px-3 py-2 align-top text-green-700">{issue.expected}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </CollapsibleSection>

      {structural_issues.length > 0 && (
        <CollapsibleSection title="Структурные требования" count={structural_issues.length}>
          <ul className="space-y-2">
            {structural_issues.map((issue, i) => (
              <li key={i} className="rounded-lg border border-gray-200 bg-white p-3">
                <div className="flex items-center gap-2 mb-1">
                  <span
                    className={`text-xs font-semibold px-2 py-0.5 rounded-full ${SEVERITY_STYLES[issue.severity]}`}
                  >
                    {severityLabel(issue.severity)}
                  </span>
                  {issue.paragraph && (
                    <span className="text-xs text-gray-500">абзац {issue.paragraph}</span>
                  )}
                  <span className="text-xs text-gray-400">{typeLabel(issue.type)}</span>
                </div>
                <p className="text-sm text-gray-800">{issue.message}</p>
                {(issue.section || issue.excerpt) && (
                  <p className="text-xs text-gray-500 mt-1">
                    {issue.section && <>в разделе «{issue.section}»{issue.excerpt && ", "}</>}
                    {issue.excerpt && <span className="italic">«{issue.excerpt}»</span>}
                  </p>
                )}
                {issue.expected && (
                  <p className="text-sm text-green-700 mt-1">Ожидается: {issue.expected}</p>
                )}
              </li>
            ))}
          </ul>
        </CollapsibleSection>
      )}

      {references && references.found && (!range || references.entries.length > 0) && <ReferencesSection report={references} />}

      <CollapsibleSection title="Семантические замечания" count={semantic_issues.length}>
        {semantic_issues.length === 0 ? (
          <p className="text-sm text-gray-500">
            Замечаний нет (или ИИ-анализ выключен в настройках).
          </p>
        ) : (
          <ul className="space-y-2">
            {semantic_issues.map((issue, i) => (
              <li key={i} className="rounded-lg border border-gray-200 bg-white p-3">
                <div className="flex items-center gap-2 mb-1">
                  <span
                    className={`text-xs font-semibold px-2 py-0.5 rounded-full ${SEVERITY_STYLES[issue.severity]}`}
                  >
                    {severityLabel(issue.severity)}
                  </span>
                  {issue.paragraph && (
                    <span className="text-xs text-gray-500">абзац {issue.paragraph}</span>
                  )}
                </div>
                <p className="text-sm text-gray-800">{issue.message}</p>
                {issue.suggestion && (
                  <p className="text-sm text-gray-500 mt-1">💡 {issue.suggestion}</p>
                )}
              </li>
            ))}
          </ul>
        )}
      </CollapsibleSection>
    </div>
  );
}
