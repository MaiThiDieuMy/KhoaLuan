import "../styles/admin-workspace.css";
import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { Activity, BookOpenText, ChevronDown, CloudSun, ExternalLink, FlaskConical, LayoutDashboard, ListTodo, LogOut, Menu, Monitor, PackageCheck, TriangleAlert, UsersRound, X } from "lucide-react";
import { Brand } from "./brand";
import { api } from "../services/api";

const primaryLinks = [
  { to: "/admin", label: "Tổng quan", icon: LayoutDashboard },
  { to: "/admin/customer-view", label: "Trang người dùng", icon: Monitor },
  { to: "/admin/users", label: "Người dùng", icon: UsersRound },
  { to: "/admin/customer-experience", label: "Sự cố người dùng", icon: TriangleAlert },
  { to: "/admin/monitoring", label: "Giám sát", icon: Activity },
] as const;
const operationLinks = [
  { to: "/admin/operations", label: "Tác vụ", icon: ListTodo },
  { to: "/admin/weather", label: "Dữ liệu thời tiết", icon: CloudSun },
  { to: "/admin/rag", label: "Kho tri thức", icon: BookOpenText },
  { to: "/admin/rag-v2", label: "RAG V2", icon: BookOpenText },
  { to: "/admin/model", label: "Model và huấn luyện", icon: PackageCheck },
  { to: "/admin/chat-test", label: "Kiểm thử hỏi đáp", icon: FlaskConical },
] as const;

function AdminNavigation({ onNavigate }: { onNavigate?: () => void }) {
  const location = useLocation();
  const isOperationRoute = operationLinks.some(({ to }) => location.pathname === to);
  const [operationsOpen, setOperationsOpen] = useState(isOperationRoute);
  useEffect(() => { setOperationsOpen(isOperationRoute); }, [location.pathname, isOperationRoute]);
  return <nav className="admin-rail-nav" aria-label="Điều hướng quản trị">
    <div className="admin-rail-primary">
      {primaryLinks.map(({ to, label, icon: Icon }) => <NavLink
        key={to}
        to={to}
        end={to === "/admin"}
        onClick={onNavigate}
        className={({ isActive }) => `admin-rail-link${isActive ? " is-active" : ""}`}
      ><Icon size={17} strokeWidth={1.8} aria-hidden="true" /><span>{label}</span></NavLink>)}
    </div>
    <div className="admin-rail-operations">
      <button type="button" className={`admin-rail-link admin-rail-toggle${isOperationRoute ? " is-current-group" : ""}`} aria-expanded={operationsOpen} onClick={() => setOperationsOpen((open) => !open)}><ListTodo size={17} strokeWidth={1.8} aria-hidden="true" /><span>Vận hành</span><ChevronDown size={15} className={`admin-rail-chevron${operationsOpen ? " is-open" : ""}`} aria-hidden="true" /></button>
      {operationsOpen && <div className="admin-rail-submenu">
        {operationLinks.map(({ to, label }) => <NavLink key={to} to={to} onClick={onNavigate} className={({ isActive }) => `admin-rail-sublink${isActive ? " is-active" : ""}`}>{label}</NavLink>)}
      </div>}
    </div>
  </nav>;
}

export function Layout() {
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [menuOpen, setMenuOpen] = useState(false);
  const [locationPickerRequest, setLocationPickerRequest] = useState(0);
  const menuToggleRef = useRef<HTMLButtonElement>(null);
  const menuCloseRef = useRef<HTMLButtonElement>(null);
  const isGardenWeather = location.pathname === "/weather";
  const isGardenWorkspace = isGardenWeather || location.pathname === "/chat" || location.pathname === "/conversations";
  const user = useQuery({ queryKey: ["user-me"], queryFn: api.userMe, enabled: isGardenWorkspace, retry: false });
  const closeMenu = () => { setMenuOpen(false); requestAnimationFrame(() => menuToggleRef.current?.focus()); };
  useEffect(() => { setMenuOpen(false); }, [location.pathname]);
  useEffect(() => {
    if (!menuOpen) return;
    menuCloseRef.current?.focus();
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const closeOnEscape = (event: KeyboardEvent) => { if (event.key === "Escape") closeMenu(); };
    window.addEventListener("keydown", closeOnEscape);
    return () => { document.body.style.overflow = previousOverflow; window.removeEventListener("keydown", closeOnEscape); };
  }, [menuOpen]);
  const userLogout = async () => {
    try { await api.userLogout(); } finally {
      queryClient.removeQueries({ queryKey: ["user-me"] });
      navigate("/login", { replace: true });
    }
  };
  const adminLogout = async () => {
    try { await api.adminLogout(); } finally {
      queryClient.removeQueries({ queryKey: ["admin-me"] });
      navigate("/admin/login", { replace: true });
    }
  };

  if (isGardenWorkspace) {
    return <div className="app-shell">
      <header className="product-topbar">
        <div className="product-topbar-inner">
          <Brand to="/weather" />
          <nav className="product-nav" aria-label="Điều hướng khu vườn">
            <NavLink to="/weather" className={({ isActive }) => isActive ? "product-nav-active" : undefined}>Tổng quan</NavLink>
            {isGardenWeather && <button type="button" onClick={() => setLocationPickerRequest((request) => request + 1)}>Vị trí</button>}
            <a href="/weather#du-bao">Dự báo</a>
            <NavLink to="/chat" className={({ isActive }) => isActive ? "product-nav-active" : undefined}>Hỏi đáp</NavLink>
            <NavLink to="/conversations" className={({ isActive }) => isActive ? "product-nav-active" : undefined}>Lịch sử</NavLink>
          </nav>
          <div className="product-account"><span>{user.data?.full_name ?? "Khu vườn của bạn"}</span><button type="button" onClick={() => void userLogout()}><LogOut size={15} />Đăng xuất</button></div>
        </div>
      </header>
      <main className="app-page"><Outlet context={{ locationPickerRequest }} /></main>
    </div>;
  }

  return <div className="app-shell">
    <header className="product-topbar">
      <div className="product-topbar-inner admin-topbar-inner">
        <div className="admin-topbar-brand"><button ref={menuToggleRef} type="button" className="admin-menu-toggle" aria-label={menuOpen ? "Đóng menu quản trị" : "Mở menu quản trị"} aria-expanded={menuOpen} aria-controls="admin-mobile-navigation" onClick={() => setMenuOpen((open) => !open)}>{menuOpen ? <X size={20} /> : <Menu size={20} />}</button><Brand to="/admin" /><span className="admin-topbar-context">Quản trị</span></div>
        <div className="product-account admin-account">
          <a href="/weather" target="_blank" rel="noopener noreferrer" className="admin-open-garden" aria-label="Mở khu vườn trong tab mới"><span className="sm:hidden">Khu vườn</span><span className="hidden sm:inline">Mở khu vườn</span><ExternalLink size={14} aria-hidden="true" /></a>
          <button type="button" aria-label="Đăng xuất quản trị" onClick={() => void adminLogout()}><LogOut size={15} /><span className="hidden sm:inline">Đăng xuất</span></button>
        </div>
      </div>
    </header>
    <div className="admin-workspace">
      <aside className="admin-rail"><div className="admin-rail-panel"><AdminNavigation /></div></aside>
      <main className="admin-main"><Outlet /></main>
    </div>
    {menuOpen && <div className="admin-mobile-layer" id="admin-mobile-navigation"><button type="button" className="admin-mobile-scrim" aria-label="Đóng menu quản trị" onClick={closeMenu} /><aside className="admin-mobile-rail"><div className="admin-mobile-rail-header"><span>Điều hướng</span><button ref={menuCloseRef} type="button" aria-label="Đóng menu quản trị" onClick={closeMenu}><X size={19} /></button></div><AdminNavigation onNavigate={() => setMenuOpen(false)} /></aside></div>}
  </div>;
}
