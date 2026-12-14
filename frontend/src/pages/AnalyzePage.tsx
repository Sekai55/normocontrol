import { useCallback, useEffect, useRef, useState } from "react";
import {
  AnalyzeResult,
  DocumentInfo,
  OutlineItem,
  Profile,
  analyzeDocument,
  fixDocument,
  getDocumentInfo,
  getProfiles,
} from "../api/client";
import ReportTable from "../components/ReportTable";
import InfoDrawer, { DrawerHandle } from "../components/InfoDrawer";
import Notification, { NotificationType } from "../components/Notification";

export default function AnalyzePage() {
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [profileId, setProfileId] = useState<number | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<AnalyzeResult | null>(null);
  const [loading, setLoading] = useState<"analyze" | "fix" | null>(null);
  const [notification, setNotification] = useState<{ message: string; type: NotificationType } | null>(null);

  // Боковые панели: схема документа и справка о нём (загружаются сразу после выбора файла)
  const [info, setInfo] = useState<DocumentInfo | null>(null);
  const [infoLoading, setInfoLoading] = useState(false);
  const [infoError, setInfoError] = useState<string | null>(null);
  const [selected, setSelected] = useState<OutlineItem | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const closeDrawer = useCallback(() => setDrawerOpen(false), []);
  const infoRequest = useRef(0); // чтобы устаревший ответ не затёр свежий при быстрой смене файла/профиля

  useEffect(() => {
    getProfiles()
      .then((data) => {
        setProfiles(data);
        if (data.length > 0) setProfileId(data[0].id);
      })
      .catch(() => notify("Не удалось загрузить список профилей", "error"));
  }, []);

  const notify = (message: string, type: NotificationType) => setNotification({ message, type });

  // Схема и справка обновляются при смене файла или профиля (профиль влияет на список обязательных разделов)
  useEffect(() => {
    if (!file) {
      setInfo(null);
      setInfoError(null);
      return;
    }
    const requestId = ++infoRequest.current;
    setInfoLoading(true);
    setInfoError(null);
    getDocumentInfo(file, profileId)
      .then((data) => {
        if (requestId === infoRequest.current) setInfo(data);
      })
      .catch((err: any) => {
        if (requestId !== infoRequest.current) return;
        setInfo(null);
        setInfoError(err?.response?.data?.detail || "Не удалось прочитать документ");
      })
      .finally(() => {
        if (requestId === infoRequest.current) setInfoLoading(false);
      });
  }, [file, profileId]);

  // На узком экране панель закрывает весь экран — после выбора раздела закрываем её,
  // чтобы сразу увидеть отфильтрованный отчёт (на широком экране она остаётся открытой).
  const handleSelectSection = (item: OutlineItem | null) => {
    setSelected(item);
    if (item && window.matchMedia("(max-width: 639px)").matches) setDrawerOpen(false);
  };

  const handleFileChange = (next: File | null) => {
    setFile(next);
    setResult(null);     // отчёт относится к прежнему файлу
    setSelected(null);
  };

  const handleAnalyze = async () => {
    if (!file || !profileId) {
      notify("Выберите файл и профиль", "error");
      return;
    }
    setLoading("analyze");
    setResult(null);
    setSelected(null);
    try {
      const data = await analyzeDocument(file, profileId);
      setResult(data);
      notify("Проверка завершена", "success");
    } catch (err: any) {
      notify(err?.response?.data?.detail || "Ошибка при анализе документа", "error");
    } finally {
      setLoading(null);
    }
  };

  const handleFix = async () => {
    if (!file || !profileId) {
      notify("Выберите файл и профиль", "error");
      return;
    }
    setLoading("fix");
    try {
      const blob = await fixDocument(file, profileId);
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = file.name.replace(/\.docx$/i, "_fixed.docx");
      a.click();
      window.URL.revokeObjectURL(url);
      notify("Документ исправлен и скачан", "success");
    } catch (err: any) {
      // fixDocument() при ошибке либо кидает обычный Error с уже распакованным
      // текстом (см. client.ts), либо (если распаковать не удалось) исходную
      // ошибку axios — поддерживаем оба варианта.
      const message = err?.response?.data?.detail || err?.message || "Ошибка при исправлении документа";
      notify(message, "error");
    } finally {
      setLoading(null);
    }
  };

  return (
    <div className="max-w-4xl mx-auto px-4 py-8">
      {notification && (
        <Notification
          message={notification.message}
          type={notification.type}
          onClose={() => setNotification(null)}
        />
      )}

      <h1 className="text-2xl font-bold text-gray-800 mb-6">Проверка документа</h1>

      <div className="bg-white rounded-lg border border-gray-200 p-5 space-y-4 mb-6">
        <div className="grid sm:grid-cols-2 gap-4">
          <label className="block text-sm">
            <span className="text-gray-600">Файл документа (.docx)</span>
            <input
              type="file"
              accept=".docx"
              onChange={(e) => handleFileChange(e.target.files?.[0] || null)}
              className="mt-1 w-full text-sm"
            />
          </label>

          <label className="block text-sm">
            <span className="text-gray-600">Профиль нормоконтроля</span>
            <select
              value={profileId ?? ""}
              onChange={(e) => setProfileId(Number(e.target.value))}
              className="mt-1 w-full rounded-md border border-gray-300 px-2 py-1.5"
            >
              {profiles.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="flex gap-3">
          <button
            onClick={handleAnalyze}
            disabled={loading !== null}
            className="px-4 py-2 rounded-md text-sm bg-brand-600 text-white hover:bg-brand-700 disabled:opacity-50"
          >
            {loading === "analyze" ? "Проверяем..." : "Проверить"}
          </button>
          <button
            onClick={handleFix}
            disabled={loading !== null}
            className="px-4 py-2 rounded-md text-sm bg-gray-700 text-white hover:bg-gray-800 disabled:opacity-50"
          >
            {loading === "fix" ? "Исправляем..." : "Исправить"}
          </button>
        </div>
      </div>

      {result ? (
        <ReportTable
          result={result}
          range={selected ? { start: selected.paragraph, end: selected.end_paragraph, title: selected.title } : null}
          onClearRange={() => setSelected(null)}
        />
      ) : (
        <div className="rounded-lg border border-dashed border-gray-300 bg-white p-8 text-center text-sm text-gray-500">
          {file
            ? "Нажмите «Проверить» — отчёт появится здесь. Структура и сведения о документе — в панели справа."
            : "Выберите файл документа и профиль нормоконтроля."}
        </div>
      )}

      <DrawerHandle onClick={() => setDrawerOpen(true)} filterActive={selected !== null} />
      <InfoDrawer
        open={drawerOpen}
        onClose={closeDrawer}
        info={info}
        loading={infoLoading}
        error={infoError}
        result={result}
        selected={selected}
        onSelect={handleSelectSection}
      />
    </div>
  );
}
