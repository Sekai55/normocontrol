import { useState, FormEvent } from "react";
import { Profile, ProfileInput } from "../api/client";

interface Props {
  initial?: Profile | null;
  onSubmit: (data: ProfileInput) => void;
  onCancel: () => void;
}

const DEFAULTS: ProfileInput = {
  name: "",
  description: "",
  font_name: "Times New Roman",
  font_size: 14,
  line_spacing: 1.5,
  first_line_indent_cm: 1.25,
  alignment: "justify",
  space_after_pt: 0,
  margin_left_cm: 3.0,
  margin_right_cm: 1.5,
  margin_top_cm: 2.0,
  margin_bottom_cm: 2.0,
  heading_style: "",
  heading_font: "",
  heading_size: undefined,
  heading_alignment: "",
};

function NumberField({
  label,
  value,
  onChange,
  step = 0.1,
}: {
  label: string;
  value: number;
  onChange: (v: number) => void;
  step?: number;
}) {
  return (
    <label className="block text-sm">
      <span className="text-gray-600">{label}</span>
      <input
        type="number"
        step={step}
        value={value}
        onChange={(e) => onChange(parseFloat(e.target.value))}
        className="mt-1 w-full rounded-md border border-gray-300 px-2 py-1.5 focus:border-brand-500 focus:ring-brand-500"
      />
    </label>
  );
}

export default function ProfileForm({ initial, onSubmit, onCancel }: Props) {
  const [form, setForm] = useState<ProfileInput>(
    initial
      ? {
          name: initial.name,
          description: initial.description,
          font_name: initial.font_name,
          font_size: initial.font_size,
          line_spacing: initial.line_spacing,
          first_line_indent_cm: initial.first_line_indent_cm,
          alignment: initial.alignment,
          space_after_pt: initial.space_after_pt,
          margin_left_cm: initial.margin_left_cm,
          margin_right_cm: initial.margin_right_cm,
          margin_top_cm: initial.margin_top_cm,
          margin_bottom_cm: initial.margin_bottom_cm,
          heading_style: initial.heading_style || "",
          heading_font: initial.heading_font || "",
          heading_size: initial.heading_size ?? undefined,
          heading_alignment: initial.heading_alignment || "",
        }
      : DEFAULTS
  );

  const set = <K extends keyof ProfileInput>(key: K, value: ProfileInput[K]) =>
    setForm((f) => ({ ...f, [key]: value }));

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    onSubmit(form);
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-6 bg-white rounded-lg border border-gray-200 p-5">
      <div className="grid grid-cols-2 gap-4">
        <label className="block text-sm col-span-2">
          <span className="text-gray-600">Название профиля</span>
          <input
            required
            value={form.name}
            onChange={(e) => set("name", e.target.value)}
            className="mt-1 w-full rounded-md border border-gray-300 px-2 py-1.5"
          />
        </label>
        <label className="block text-sm col-span-2">
          <span className="text-gray-600">Описание</span>
          <textarea
            value={form.description}
            onChange={(e) => set("description", e.target.value)}
            className="mt-1 w-full rounded-md border border-gray-300 px-2 py-1.5"
            rows={2}
          />
        </label>
      </div>

      <fieldset className="border border-gray-200 rounded-md p-4">
        <legend className="text-sm font-semibold px-1 text-gray-700">Шрифт</legend>
        <div className="grid grid-cols-2 gap-4">
          <label className="block text-sm">
            <span className="text-gray-600">Название шрифта</span>
            <input
              value={form.font_name}
              onChange={(e) => set("font_name", e.target.value)}
              className="mt-1 w-full rounded-md border border-gray-300 px-2 py-1.5"
            />
          </label>
          <NumberField label="Размер (пт)" value={form.font_size} onChange={(v) => set("font_size", v)} />
        </div>
      </fieldset>

      <fieldset className="border border-gray-200 rounded-md p-4">
        <legend className="text-sm font-semibold px-1 text-gray-700">Абзац</legend>
        <div className="grid grid-cols-2 gap-4">
          <NumberField
            label="Межстрочный интервал"
            value={form.line_spacing}
            onChange={(v) => set("line_spacing", v)}
          />
          <NumberField
            label="Отступ первой строки (см)"
            value={form.first_line_indent_cm}
            onChange={(v) => set("first_line_indent_cm", v)}
          />
          <label className="block text-sm">
            <span className="text-gray-600">Выравнивание</span>
            <select
              value={form.alignment}
              onChange={(e) => set("alignment", e.target.value as ProfileInput["alignment"])}
              className="mt-1 w-full rounded-md border border-gray-300 px-2 py-1.5"
            >
              <option value="left">По левому краю</option>
              <option value="center">По центру</option>
              <option value="right">По правому краю</option>
              <option value="justify">По ширине</option>
            </select>
          </label>
          <NumberField
            label="Интервал после абзаца (пт)"
            value={form.space_after_pt}
            onChange={(v) => set("space_after_pt", v)}
          />
        </div>
      </fieldset>

      <fieldset className="border border-gray-200 rounded-md p-4">
        <legend className="text-sm font-semibold px-1 text-gray-700">Поля страницы (см)</legend>
        <div className="grid grid-cols-4 gap-4">
          <NumberField label="Левое" value={form.margin_left_cm} onChange={(v) => set("margin_left_cm", v)} />
          <NumberField label="Правое" value={form.margin_right_cm} onChange={(v) => set("margin_right_cm", v)} />
          <NumberField label="Верхнее" value={form.margin_top_cm} onChange={(v) => set("margin_top_cm", v)} />
          <NumberField label="Нижнее" value={form.margin_bottom_cm} onChange={(v) => set("margin_bottom_cm", v)} />
        </div>
      </fieldset>

      <fieldset className="border border-gray-200 rounded-md p-4">
        <legend className="text-sm font-semibold px-1 text-gray-700">
          Заголовки <span className="font-normal text-gray-400">(необязательно)</span>
        </legend>
        <div className="grid grid-cols-2 gap-4">
          <label className="block text-sm">
            <span className="text-gray-600">Стиль (напр. "Heading 1")</span>
            <input
              value={form.heading_style || ""}
              onChange={(e) => set("heading_style", e.target.value)}
              className="mt-1 w-full rounded-md border border-gray-300 px-2 py-1.5"
            />
          </label>
          <label className="block text-sm">
            <span className="text-gray-600">Шрифт заголовка</span>
            <input
              value={form.heading_font || ""}
              onChange={(e) => set("heading_font", e.target.value)}
              className="mt-1 w-full rounded-md border border-gray-300 px-2 py-1.5"
            />
          </label>
          <NumberField
            label="Размер заголовка (пт)"
            value={form.heading_size || 0}
            onChange={(v) => set("heading_size", v)}
          />
          <label className="block text-sm">
            <span className="text-gray-600">Выравнивание заголовка</span>
            <select
              value={form.heading_alignment || ""}
              onChange={(e) => set("heading_alignment", e.target.value)}
              className="mt-1 w-full rounded-md border border-gray-300 px-2 py-1.5"
            >
              <option value="">— не задано —</option>
              <option value="left">По левому краю</option>
              <option value="center">По центру</option>
              <option value="right">По правому краю</option>
              <option value="justify">По ширине</option>
            </select>
          </label>
        </div>
      </fieldset>

      <div className="flex justify-end gap-3">
        <button
          type="button"
          onClick={onCancel}
          className="px-4 py-2 rounded-md text-sm text-gray-600 hover:bg-gray-100"
        >
          Отмена
        </button>
        <button
          type="submit"
          className="px-4 py-2 rounded-md text-sm bg-brand-600 text-white hover:bg-brand-700"
        >
          Сохранить
        </button>
      </div>
    </form>
  );
}
