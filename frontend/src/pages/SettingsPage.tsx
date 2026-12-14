import { useEffect, useState } from "react";
import { LLMSettings, getLlmSettings, testLlmConnection, updateLlmSettings } from "../api/client";
import Notification, { NotificationType } from "../components/Notification";

const PROVIDER_PRESETS: { label: string; base_url: string; model: string }[] = [
  { label: "Ollama (локально)", base_url: "http://localhost:11434/v1", model: "qwen2.5:7b" },
  { label: "GroqCloud", base_url: "https://api.groq.com/openai/v1", model: "llama-3.1-70b-versatile" },
  { label: "OpenRouter", base_url: "https://openrouter.ai/api/v1", model: "meta-llama/llama-3.1-8b-instruct:free" },
  { label: "GigaChat (Сбер)", base_url: "https://api.giga.chat/v1", model: "GigaChat" },
];

export default function SettingsPage() {
  const [settings, setSettings] = useState<LLMSettings | null>(null);
  const [testing, setTesting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [notification, setNotification] = useState<{ message: string; type: NotificationType } | null>(null);

  const notify = (message: string, type: NotificationType) => setNotification({ message, type });

  useEffect(() => {
    getLlmSettings()
      .then(setSettings)
      .catch(() => notify("Не удалось загрузить настройки ИИ", "error"));
  }, []);

  if (!settings) {
    return <div className="max-w-2xl mx-auto px-4 py-8 text-gray-500">Загрузка...</div>;
  }

  const set = <K extends keyof LLMSettings>(key: K, value: LLMSettings[K]) =>
    setSettings((s) => (s ? { ...s, [key]: value } : s));

  const handleSave = async () => {
    setSaving(true);
    try {
      const updated = await updateLlmSettings(settings);
      setSettings(updated);
      notify("Настройки ИИ сохранены", "success");
    } catch (err: any) {
      notify(err?.response?.data?.detail || "Ошибка при сохранении настроек", "error");
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async () => {
    setTesting(true);
    try {
      const result = await testLlmConnection();
      notify(result.message, result.success ? "success" : "error");
    } catch (err: any) {
      notify(err?.response?.data?.detail || "Ошибка при проверке соединения", "error");
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="max-w-2xl mx-auto px-4 py-8">
      {notification && (
        <Notification
          message={notification.message}
          type={notification.type}
          onClose={() => setNotification(null)}
        />
      )}

      <h1 className="text-2xl font-bold text-gray-800 mb-2">Настройки ИИ-анализа</h1>
      <p className="text-sm text-gray-500 mb-6">
        Приложение полностью работает без ИИ. Включите эту опцию только если хотите
        дополнительно получать смысловые/стилистические замечания от внешней LLM.
      </p>

      <div className="bg-white rounded-lg border border-gray-200 p-5 space-y-5">
        <label className="flex items-center gap-3">
          <input
            type="checkbox"
            checked={settings.enabled}
            onChange={(e) => set("enabled", e.target.checked)}
            className="h-4 w-4"
          />
          <span className="text-sm font-medium text-gray-700">Использовать ИИ-анализ</span>
        </label>

        <div>
          <span className="text-xs text-gray-500">Быстрый выбор провайдера:</span>
          <div className="flex flex-wrap gap-2 mt-1">
            {PROVIDER_PRESETS.map((preset) => (
              <button
                key={preset.label}
                type="button"
                onClick={() => {
                  set("base_url", preset.base_url);
                  set("model_name", preset.model);
                  set("provider_label", preset.label);
                }}
                className="text-xs px-2.5 py-1 rounded-full border border-gray-300 text-gray-600 hover:bg-gray-100"
              >
                {preset.label}
              </button>
            ))}
          </div>
        </div>

        <label className="block text-sm">
          <span className="text-gray-600">Base URL</span>
          <input
            value={settings.base_url}
            onChange={(e) => set("base_url", e.target.value)}
            className="mt-1 w-full rounded-md border border-gray-300 px-2 py-1.5 font-mono text-xs"
          />
        </label>

        <label className="block text-sm">
          <span className="text-gray-600">API Key</span>
          <input
            type="password"
            value={settings.api_key}
            onChange={(e) => set("api_key", e.target.value)}
            className="mt-1 w-full rounded-md border border-gray-300 px-2 py-1.5 font-mono text-xs"
          />
        </label>

        <label className="block text-sm">
          <span className="text-gray-600">Модель</span>
          <input
            value={settings.model_name}
            onChange={(e) => set("model_name", e.target.value)}
            className="mt-1 w-full rounded-md border border-gray-300 px-2 py-1.5 font-mono text-xs"
          />
        </label>

        <div className="flex gap-3 pt-2">
          <button
            onClick={handleSave}
            disabled={saving}
            className="px-4 py-2 rounded-md text-sm bg-brand-600 text-white hover:bg-brand-700 disabled:opacity-50"
          >
            {saving ? "Сохранение..." : "Сохранить"}
          </button>
          <button
            onClick={handleTest}
            disabled={testing}
            className="px-4 py-2 rounded-md text-sm bg-gray-700 text-white hover:bg-gray-800 disabled:opacity-50"
          >
            {testing ? "Проверка..." : "Проверить соединение"}
          </button>
        </div>
      </div>
    </div>
  );
}
