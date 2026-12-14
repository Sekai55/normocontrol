import { useEffect } from "react";

export type NotificationType = "success" | "error" | "info";

interface Props {
  message: string;
  type: NotificationType;
  onClose: () => void;
}

const STYLES: Record<NotificationType, string> = {
  success: "bg-green-50 border-green-400 text-green-800",
  error: "bg-red-50 border-red-400 text-red-800",
  info: "bg-blue-50 border-blue-400 text-blue-800",
};

export default function Notification({ message, type, onClose }: Props) {
  useEffect(() => {
    const timer = setTimeout(onClose, 5000);
    return () => clearTimeout(timer);
  }, [onClose]);

  return (
    <div
      className={`fixed top-4 right-4 z-50 max-w-sm rounded-lg border px-4 py-3 shadow-md ${STYLES[type]}`}
      role="alert"
    >
      <div className="flex items-start justify-between gap-3">
        <p className="text-sm">{message}</p>
        <button onClick={onClose} className="text-lg leading-none opacity-60 hover:opacity-100">
          &times;
        </button>
      </div>
    </div>
  );
}
