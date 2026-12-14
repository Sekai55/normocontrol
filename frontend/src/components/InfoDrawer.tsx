import { useEffect, useState } from "react";
import type { AnalyzeResult, DocumentInfo, OutlineItem } from "../api/client";
import OutlinePanel from "./OutlinePanel";
import DocumentInfoPanel from "./DocumentInfoPanel";

interface Props {
  open: boolean;
  onClose: () => void;
  info: DocumentInfo | null;
  loading: boolean;
  error?: string | null;
  result: AnalyzeResult | null;
  selected: OutlineItem | null;
  onSelect: (item: OutlineItem | null) => void;
}

type Tab = "outline" | "info";

/**
 * Выдвижная панель справа: «Структура» (схема глав) и «Сведения» (подробная информация
 * о документе). По умолчанию закрыта, чтобы не загромождать страницу; не затемняет
 * экран на широких дисплеях — отчёт слева остаётся доступным, пока работаешь со схемой.
 */
export default function InfoDrawer({ open, onClose, info, loading, error, result, selected, onSelect }: Props) {
  const [tab, setTab] = useState<Tab>("outline");

  // Закрытие по Esc — только пока панель открыта
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const tabClass = (t: Tab) =>
    `flex-1 border-b-2 px-3 py-2 text-sm font-medium transition ${
      tab === t ? "border-brand-600 text-brand-700" : "border-transparent text-gray-500 hover:text-gray-700"
    }`;

  return (
    <>
      {/* Затемнение — только на узких экранах, где панель занимает всю ширину */}
      {open && <div className="fixed inset-0 z-30 bg-black/30 sm:hidden" onClick={onClose} aria-hidden="true" />}

      <aside
        role="dialog"
        aria-label="Структура и сведения о документе"
        aria-hidden={!open}
        // visibility анимируется вместе со сдвигом: закрытая панель не попадает в Tab-навигацию
        className={`fixed right-0 top-0 z-40 flex h-full w-full flex-col bg-white shadow-2xl transition-[transform,visibility] duration-300 sm:w-[24rem] ${
          open ? "visible translate-x-0" : "invisible translate-x-full"
        }`}
      >
        <header className="flex items-start justify-between gap-3 border-b border-gray-200 px-4 py-3">
          <div className="min-w-0">
            <h2 className="text-base font-semibold text-gray-800">Документ</h2>
            <p className="truncate text-xs text-gray-500" title={info?.file_name}>
              {info?.file_name ?? "файл не выбран"}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-xl leading-none text-gray-400 hover:bg-gray-100 hover:text-gray-700"
            aria-label="Закрыть панель"
          >
            &times;
          </button>
        </header>

        <nav className="flex border-b border-gray-200" role="tablist">
          <button type="button" role="tab" aria-selected={tab === "outline"} className={tabClass("outline")} onClick={() => setTab("outline")}>
            Структура{info && info.outline.length > 0 && <span className="ml-1 text-xs text-gray-400">({info.outline.length})</span>}
          </button>
          <button type="button" role="tab" aria-selected={tab === "info"} className={tabClass("info")} onClick={() => setTab("info")}>
            Сведения
          </button>
        </nav>

        {selected && (
          <div className="flex items-center justify-between gap-2 border-b border-brand-100 bg-brand-50 px-4 py-1.5 text-xs text-brand-700">
            <span className="truncate" title={selected.title}>Фильтр отчёта: «{selected.title}»</span>
            <button type="button" onClick={() => onSelect(null)} className="shrink-0 font-medium underline hover:no-underline">
              сбросить
            </button>
          </div>
        )}

        <div className="min-h-0 flex-1 overflow-y-auto px-3 py-3">
          {tab === "outline" ? (
            <OutlinePanel info={info} loading={loading} error={error} result={result} selected={selected} onSelect={onSelect} />
          ) : (
            <DocumentInfoPanel info={info} loading={loading} error={error} />
          )}
        </div>
      </aside>
    </>
  );
}

/** «Язычок» у правого края экрана, открывающий панель. Точка — активен фильтр отчёта по разделу. */
export function DrawerHandle({ onClick, filterActive }: { onClick: () => void; filterActive: boolean }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label="Открыть структуру и сведения о документе"
      className="fixed right-0 top-1/2 z-30 -translate-y-1/2 rounded-l-lg bg-brand-600 px-2 py-4 text-xs font-medium tracking-wide text-white shadow-lg transition hover:bg-brand-700 hover:pr-3 [writing-mode:vertical-rl]"
    >
      Структура и сведения
      {filterActive && <span className="ml-2 inline-block h-2 w-2 rounded-full bg-amber-300" title="Включён фильтр по разделу" />}
    </button>
  );
}
