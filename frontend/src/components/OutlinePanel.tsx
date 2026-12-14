import type { AnalyzeResult, DocumentInfo, OutlineItem } from "../api/client";

interface Props {
  info: DocumentInfo | null;
  loading: boolean;
  error?: string | null;
  /** Результат проверки — по нему считаются замечания в каждом разделе (может быть null до проверки). */
  result: AnalyzeResult | null;
  selected: OutlineItem | null;
  onSelect: (item: OutlineItem | null) => void;
}

// Оформление пунктов схемы по виду: цвет «маркера» и шрифт названия
const KIND_STYLE: Record<OutlineItem["kind"], { dot: string; text: string }> = {
  title_page: { dot: "bg-gray-300", text: "text-gray-500 italic" },
  structural: { dot: "bg-gray-700", text: "font-semibold text-gray-800" },
  references: { dot: "bg-emerald-600", text: "font-semibold text-gray-800" },
  appendix: { dot: "bg-amber-500", text: "font-semibold text-gray-800" },
  chapter: { dot: "bg-brand-600", text: "font-semibold text-brand-700" },
  section: { dot: "bg-brand-500", text: "text-gray-700" },
  output: { dot: "bg-sky-400", text: "text-gray-600 italic" },
  unclassified: { dot: "bg-gray-300 ring-1 ring-gray-400", text: "text-gray-400 italic" },
};

/** Сколько замечаний попадает в диапазон абзацев [start, end]. */
export function countIssuesInRange(result: AnalyzeResult | null, start: number, end: number): number {
  if (!result) return 0;
  const inRange = (p?: number | null) => p != null && p >= start && p <= end;
  let n = result.formal_issues.filter((i) => inRange(i.paragraph)).length;
  n += result.structural_issues.filter((i) => inRange(i.paragraph)).length;
  n += (result.references?.entries ?? [])
    .filter((e) => inRange(e.paragraph))
    .reduce((sum, e) => sum + e.issues.length, 0);
  return n;
}

export default function OutlinePanel({ info, loading, error, result, selected, onSelect }: Props) {
  const outline = info?.outline ?? [];
  const total = result
    ? result.formal_issues.length +
      result.structural_issues.length +
      (result.references?.entries ?? []).reduce((s, e) => s + e.issues.length, 0) +
      (result.references?.list_issues.length ?? 0)
    : 0;

  return (
    <div>
      <div>
        {loading && <p className="px-1 py-2 text-sm text-gray-500">Строим схему документа…</p>}
        {error && !loading && <p className="px-1 py-2 text-sm text-red-600">{error}</p>}
        {!loading && !error && !info && (
          <p className="px-1 py-2 text-sm text-gray-500">Выберите файл — здесь появится схема глав и разделов.</p>
        )}
        {!loading && info && outline.length === 0 && (
          <p className="px-1 py-2 text-sm text-gray-500">
            Заголовки не найдены. Схема строится по стилям «Заголовок/Heading», номерам вида «1 Название»
            и названиям структурных элементов (ВВЕДЕНИЕ, ЗАКЛЮЧЕНИЕ…).
          </p>
        )}

        {outline.length > 0 && (
          <>
            {result && (
              <button
                type="button"
                onClick={() => onSelect(null)}
                className={`mb-1 flex w-full items-center justify-between rounded px-2 py-1 text-left text-sm ${
                  selected === null ? "bg-brand-50 text-brand-700 font-medium" : "text-gray-600 hover:bg-gray-50"
                }`}
              >
                <span>Весь документ</span>
                <span className={`text-xs ${total ? "text-red-600" : "text-green-700"}`}>
                  {total ? `${total} замеч.` : "✓"}
                </span>
              </button>
            )}

            <ul>
              {outline.map((item) => {
                const style = KIND_STYLE[item.kind] ?? KIND_STYLE.section;
                const isSelected = selected?.paragraph === item.paragraph && selected?.title === item.title;
                const count = countIssuesInRange(result, item.paragraph, item.end_paragraph);
                return (
                  <li key={`${item.paragraph}-${item.title}`}>
                    <button
                      type="button"
                      onClick={() => onSelect(isSelected ? null : item)}
                      title={[item.kind_label, `абзацы ${item.paragraph}–${item.end_paragraph}`, item.note]
                        .filter(Boolean)
                        .join(" · ")}
                      style={{ paddingLeft: `${0.5 + (item.level - 1) * 0.9}rem` }}
                      className={`flex w-full items-start gap-2 rounded py-1 pr-2 text-left text-sm leading-snug ${
                        isSelected ? "bg-brand-50" : "hover:bg-gray-50"
                      }`}
                    >
                      <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${style.dot}`} />
                      <span className="min-w-0 flex-1">
                        <span className={`block break-words ${style.text}`}>{item.title}</span>
                        {item.note && <span className="block text-[11px] text-gray-400">{item.note}</span>}
                      </span>
                      {result && item.kind !== "title_page" && (
                        <span
                          className={`ml-1 mt-0.5 shrink-0 rounded-full px-1.5 text-[11px] font-semibold ${
                            count ? "bg-red-100 text-red-700" : "bg-green-50 text-green-700"
                          }`}
                        >
                          {count || "✓"}
                        </span>
                      )}
                    </button>
                  </li>
                );
              })}
            </ul>
            <p className="mt-2 px-1 text-[11px] leading-tight text-gray-400">
              {result
                ? "Нажмите на раздел, чтобы показать замечания только к нему."
                : "После проверки здесь появится число замечаний в каждом разделе."}
            </p>
          </>
        )}
      </div>
    </div>
  );
}
