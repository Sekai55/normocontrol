import axios from "axios";

// В production (Docker) nginx фронтенда проксирует /api на backend.
// В dev-режиме (npm run dev) Vite делает то же самое через vite.config.ts.
const api = axios.create({ baseURL: "/api" });

export interface Profile {
  id: number;
  name: string;
  description: string;
  font_name: string;
  font_size: number;
  line_spacing: number;
  first_line_indent_cm: number;
  alignment: "left" | "center" | "right" | "justify";
  space_after_pt: number;
  margin_left_cm: number;
  margin_right_cm: number;
  margin_top_cm: number;
  margin_bottom_cm: number;
  heading_style?: string | null;
  heading_font?: string | null;
  heading_size?: number | null;
  heading_alignment?: string | null;
  is_builtin: boolean;
  // true, если у профиля есть расширенный набор правил (титульный лист,
  // структура работы, список источников, приложения и т.д.) — сам JSON
  // отдаётся отдельно через getExtendedRules(id)
  has_extended_rules: boolean;
}

export type ProfileInput = Omit<Profile, "id" | "is_builtin" | "has_extended_rules">;

export interface FormalIssue {
  paragraph: number;
  type: string;
  current: string;
  expected: string;
  excerpt?: string | null;
  section?: string | null;
}

export interface SemanticIssue {
  paragraph?: number | null;
  type: string;
  severity: "high" | "medium" | "low";
  message: string;
  suggestion?: string | null;
}

export interface StructuralIssue {
  paragraph?: number | null;
  type: string;
  message: string;
  expected?: string | null;
  severity: "error" | "warning" | "info";
  excerpt?: string | null;
  section?: string | null;
}

export interface ReferenceIssue {
  entry?: number | null;
  paragraph?: number | null;
  type: string;
  message: string;
  expected?: string | null;
  severity: "error" | "warning" | "info";
}

export interface ReferenceEntry {
  number: number;
  paragraph: number;
  excerpt: string;
  kind: string;
  kind_label: string;
  issues: ReferenceIssue[];
}

export interface ReferencesReport {
  found: boolean;
  total: number;
  entries: ReferenceEntry[];
  list_issues: ReferenceIssue[];
}

export interface AnalyzeResult {
  formal_issues: FormalIssue[];
  structural_issues: StructuralIssue[];
  references?: ReferencesReport | null;
  semantic_issues: SemanticIssue[];
  warnings: string[];
}

export interface ExtendedRules {
  profile_id: number;
  extended_rules: Record<string, unknown> | null;
}

export interface OutlineItem {
  title: string;
  level: number;
  kind: "title_page" | "structural" | "references" | "appendix" | "chapter" | "section" | "output" | "unclassified";
  kind_label: string;
  paragraph: number;
  end_paragraph: number;
  note?: string | null;
}

export interface InfoRow {
  label: string;
  value: string;
  status?: "ok" | "warn" | "bad" | null;
  hint?: string | null;
}

export interface InfoGroup {
  title: string;
  rows: InfoRow[];
}

export interface DocumentInfo {
  file_name: string;
  paragraph_count: number;
  outline: OutlineItem[];
  groups: InfoGroup[];
}

export interface LLMStatus {
  enabled: boolean;
  provider: string;
  model: string;
  available: boolean;
  detail?: string | null;
}

export interface LLMSettings {
  enabled: boolean;
  base_url: string;
  api_key: string;
  model_name: string;
  provider_label?: string;
}

export interface LLMTestResult {
  success: boolean;
  message: string;
}

// --- Профили ---
export const getProfiles = () => api.get<Profile[]>("/profiles").then((r) => r.data);
export const createProfile = (data: ProfileInput) => api.post<Profile>("/profiles", data).then((r) => r.data);
export const updateProfile = (id: number, data: ProfileInput) =>
  api.put<Profile>(`/profiles/${id}`, data).then((r) => r.data);
export const deleteProfile = (id: number) => api.delete(`/profiles/${id}`);
export const duplicateProfile = (id: number) =>
  api.post<Profile>(`/profiles/${id}/duplicate`).then((r) => r.data);
export const getExtendedRules = (id: number) =>
  api.get<ExtendedRules>(`/profiles/${id}/extended`).then((r) => r.data);

// --- Анализ и исправление ---
export const analyzeDocument = (file: File, profileId: number, rulesOnly = false) => {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("profile_id", String(profileId));
  const url = rulesOnly ? "/analyze/rules-only" : "/analyze";
  return api.post<AnalyzeResult>(url, formData).then((r) => r.data);
};

// Схема и подробная справка о документе — для боковых панелей; вызывается сразу после выбора файла
export const getDocumentInfo = (file: File, profileId?: number | null) => {
  const formData = new FormData();
  formData.append("file", file);
  if (profileId != null) formData.append("profile_id", String(profileId));
  return api.post<DocumentInfo>("/document/info", formData).then((r) => r.data);
};

export const fixDocument = async (file: File, profileId: number): Promise<Blob> => {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("profile_id", String(profileId));
  try {
    const response = await api.post("/fix", formData, { responseType: "blob" });
    return response.data;
  } catch (err: any) {
    // При responseType: "blob" axios не парсит JSON-ответ с ошибкой (детали
    // FastAPI HTTPException) — он приходит как Blob, и err.response.data.detail
    // всегда undefined. Распаковываем его вручную, чтобы реальная причина
    // ошибки доходила до пользователя, а не общая фраза "что-то пошло не так".
    const data = err?.response?.data;
    if (data instanceof Blob && data.type.includes("json")) {
      try {
        const text = await data.text();
        const parsed = JSON.parse(text);
        throw new Error(parsed.detail || "Ошибка при исправлении документа");
      } catch {
        // не удалось распарсить — пробрасываем исходную ошибку ниже
      }
    }
    throw err;
  }
};

// --- ИИ-анализ ---
export const getLlmStatus = () => api.get<LLMStatus>("/llm/status").then((r) => r.data);
export const getLlmSettings = () => api.get<LLMSettings>("/llm/settings").then((r) => r.data);
export const updateLlmSettings = (data: LLMSettings) =>
  api.put<LLMSettings>("/llm/settings", data).then((r) => r.data);
export const testLlmConnection = () => api.post<LLMTestResult>("/llm/test").then((r) => r.data);

export default api;
