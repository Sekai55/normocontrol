import { NavLink } from "react-router-dom";

const linkClass = ({ isActive }: { isActive: boolean }) =>
  `px-3 py-2 rounded-md text-sm font-medium transition ${
    isActive ? "bg-brand-600 text-white" : "text-gray-600 hover:bg-gray-100"
  }`;

export default function Navbar() {
  return (
    <nav className="bg-white border-b border-gray-200 shadow-sm">
      <div className="max-w-6xl mx-auto px-4 flex items-center justify-between h-14">
        <div className="font-semibold text-gray-800">📄 Нормоконтроль Word</div>
        <div className="flex gap-2">
          <NavLink to="/" end className={linkClass}>
            Анализ
          </NavLink>
          <NavLink to="/profiles" className={linkClass}>
            Профили
          </NavLink>
          <NavLink to="/settings" className={linkClass}>
            Настройки ИИ
          </NavLink>
        </div>
      </div>
    </nav>
  );
}
