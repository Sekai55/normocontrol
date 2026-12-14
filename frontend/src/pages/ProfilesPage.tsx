import { useEffect, useState } from "react";
import {
  Profile,
  ProfileInput,
  createProfile,
  deleteProfile,
  duplicateProfile,
  getProfiles,
  updateProfile,
} from "../api/client";
import ProfileForm from "../components/ProfileForm";
import Notification, { NotificationType } from "../components/Notification";

export default function ProfilesPage() {
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [editing, setEditing] = useState<Profile | null | "new">(null);
  const [notification, setNotification] = useState<{ message: string; type: NotificationType } | null>(null);

  const notify = (message: string, type: NotificationType) => setNotification({ message, type });

  const load = () => {
    getProfiles()
      .then(setProfiles)
      .catch(() => notify("Не удалось загрузить профили", "error"));
  };

  useEffect(load, []);

  const handleSubmit = async (data: ProfileInput) => {
    try {
      if (editing === "new") {
        await createProfile(data);
        notify("Профиль создан", "success");
      } else if (editing) {
        await updateProfile(editing.id, data);
        notify("Профиль обновлён", "success");
      }
      setEditing(null);
      load();
    } catch (err: any) {
      notify(err?.response?.data?.detail || "Ошибка при сохранении профиля", "error");
    }
  };

  const handleDelete = async (profile: Profile) => {
    if (!confirm(`Удалить профиль "${profile.name}"?`)) return;
    try {
      await deleteProfile(profile.id);
      notify("Профиль удалён", "success");
      load();
    } catch (err: any) {
      notify(err?.response?.data?.detail || "Ошибка при удалении профиля", "error");
    }
  };

  const handleDuplicate = async (profile: Profile) => {
    try {
      await duplicateProfile(profile.id);
      notify("Профиль продублирован", "success");
      load();
    } catch (err: any) {
      notify(err?.response?.data?.detail || "Ошибка при дублировании профиля", "error");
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

      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-bold text-gray-800">Профили нормоконтроля</h1>
        {editing === null && (
          <button
            onClick={() => setEditing("new")}
            className="px-4 py-2 rounded-md text-sm bg-brand-600 text-white hover:bg-brand-700"
          >
            + Новый профиль
          </button>
        )}
      </div>

      {editing !== null ? (
        <ProfileForm
          initial={editing === "new" ? null : editing}
          onSubmit={handleSubmit}
          onCancel={() => setEditing(null)}
        />
      ) : (
        <div className="space-y-3">
          {profiles.map((p) => (
            <div
              key={p.id}
              className="bg-white rounded-lg border border-gray-200 p-4 flex items-center justify-between"
            >
              <div>
                <div className="font-semibold text-gray-800">
                  {p.name}
                  {p.is_builtin && (
                    <span className="ml-2 text-xs bg-gray-100 text-gray-500 px-2 py-0.5 rounded-full">
                      предустановленный
                    </span>
                  )}
                  {p.has_extended_rules && (
                    <span
                      className="ml-2 text-xs bg-brand-50 text-brand-700 px-2 py-0.5 rounded-full"
                      title="У профиля есть расширенные структурные правила (титульный лист, разделы, список источников, приложения и т.д.)"
                    >
                      расширенный профиль
                    </span>
                  )}
                </div>
                <div className="text-sm text-gray-500">{p.description}</div>
                <div className="text-xs text-gray-400 mt-1">
                  {p.font_name}, {p.font_size}пт · интервал {p.line_spacing} · поля{" "}
                  {p.margin_left_cm}/{p.margin_right_cm}/{p.margin_top_cm}/{p.margin_bottom_cm} см
                </div>
              </div>
              <div className="flex gap-2">
                <button
                  onClick={() => setEditing(p)}
                  className="px-3 py-1.5 rounded-md text-sm text-gray-600 hover:bg-gray-100"
                >
                  Изменить
                </button>
                <button
                  onClick={() => handleDuplicate(p)}
                  className="px-3 py-1.5 rounded-md text-sm text-gray-600 hover:bg-gray-100"
                >
                  Дублировать
                </button>
                <button
                  onClick={() => handleDelete(p)}
                  className="px-3 py-1.5 rounded-md text-sm text-red-600 hover:bg-red-50"
                >
                  Удалить
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
