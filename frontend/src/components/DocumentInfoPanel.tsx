import type { DocumentInfo, InfoRow } from "../api/client";

interface Props {
  info: DocumentInfo | null;
  loading: boolean;
  error?: string | null;
}

const STATUS_STYLE: Record<NonNullable<InfoRow["status"]>, { mark: string; value: string }> = {
  ok: { mark: "✓", value: "text-green-700" },
  warn: { mark: "⚠", value: "text-amber-700" },
  bad: { mark: "✗", value: "text-red-600" },
};

function Row({ row }: { row: InfoRow }) {
  const st = row.status ? STATUS_STYLE[row.status] : null;
  return (
    <div className="flex items-baseline justify-between gap-3 py-0.5" title={row.hint ?? undefined}>
      <dt className="text-xs text-gray-500 leading-snug">
        {row.label}
        {row.hint && <span className="ml-1 cursor-help text-gray-300">ⓘ</span>}
      </dt>
      <dd className={`text-right text-xs font-medium leading-snug break-words max-w-[60%] ${st ? st.value : "text-gray-800"}`}>
        {st && <span className="mr-1">{st.mark}</span>}
        {row.value}
      </dd>
    </div>
  );
}

export default function DocumentInfoPanel({ info, loading, error }: Props) {
  return (
    <div>
      <div className="px-1 py-1">
        {loading && <p className="py-2 text-sm text-gray-500">Читаем документ…</p>}
        {error && !loading && <p className="py-2 text-sm text-red-600">{error}</p>}
        {!loading && !error && !info && (
          <p className="py-2 text-sm text-gray-500">Выберите файл — здесь появятся его свойства, объём, шрифты и поля.</p>
        )}

        {!loading && info && (
          <div className="space-y-4">
            {info.groups.map((group) => (
              <section key={group.title}>
                <h4 className="mb-0.5 text-[11px] font-semibold uppercase tracking-wide text-gray-400">{group.title}</h4>
                <dl className="divide-y divide-gray-50">
                  {group.rows.map((row) => (
                    <Row key={row.label} row={row} />
                  ))}
                </dl>
              </section>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
