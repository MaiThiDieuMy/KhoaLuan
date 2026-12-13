import { lazy, Suspense } from "react";
import { useQuery } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";

import { Layout } from "./components/layout";
import { MotionProvider, RouteEntrance } from "./components/motion";
import { api } from "./services/api";
import { FarmProvider } from "./hooks/farm-context";


const AdminPage = lazy(() => import("./pages/admin-page").then((module) => ({ default: module.AdminPage })));
const AdminLoginPage = lazy(() => import("./pages/admin-login-page").then((module) => ({ default: module.AdminLoginPage })));
const CustomerAuthPage = lazy(() => import("./pages/customer-auth-page").then((module) => ({ default: module.CustomerAuthPage })));
const LandingPage = lazy(() => import("./pages/landing-page").then((module) => ({ default: module.LandingPage })));
const WeatherPage = lazy(() => import("./pages/weather-page").then((module) => ({ default: module.WeatherPage })));
const ChatPage = lazy(() => import("./pages/chat-page").then((module) => ({ default: module.ChatPage })));
const SurfaceShadowPage = lazy(() => import("./pages/surface-shadow-page").then(module=>({default:module.SurfaceShadowPage})));
const CurrentWeatherPage = lazy(() => import("./pages/current-weather-page").then(module=>({default:module.CurrentWeatherPage})));
const ConversationsPage = lazy(() => import("./pages/conversations-page").then((module) => ({ default: module.ConversationsPage })));


function PageFallback() {
  return <div role="status" aria-live="polite" className="motion-loading p-6 text-sm text-slate-600">Đang tải trang…</div>;
}


function UserGate() {
  const profile = useQuery({ queryKey: ["user-me"], queryFn: api.userMe, retry: false });
  if (profile.isLoading) return <PageFallback />;
  if (!profile.data) return <Navigate to="/login" replace />;
  return <Outlet />;
}


function AdminGate() {
  const session = useQuery({ queryKey: ["admin-me"], queryFn: api.adminMe, retry: false });
  if (session.isLoading) return <PageFallback />;
  if (!session.data) return <Navigate to="/admin/login" replace />;
  return <Outlet />;
}

function DefaultWeatherPage() {
  const location = useLocation();
  const source = useQuery({ queryKey: ["forecast-source"], queryFn: api.forecastSource, retry: false });
  if (new URLSearchParams(location.search).get("source") === "external") return <WeatherPage />;
  if (source.isLoading) return <PageFallback />;
  if (source.error) return <p role="alert" className="p-6">Chưa xác định được nguồn forecast. Không tự chuyển sang nguồn khác.</p>;
  if (source.data?.default_mode === "ai_era5") return <SurfaceShadowPage embedded />;
  return source.data?.default_mode === "ai_experimental" ? <CurrentWeatherPage /> : <WeatherPage />;
}


function ApplicationRoutes() {
  const location = useLocation();
  return <MotionProvider><Suspense fallback={<PageFallback />}><RouteEntrance key={location.pathname}><Routes>
    <Route path="/" element={<LandingPage />} />
    <Route path="/login" element={<CustomerAuthPage />} />
    <Route path="/admin/login" element={<AdminLoginPage />} />
    <Route element={<UserGate />}><Route element={<Layout />}><Route path="/weather" element={<DefaultWeatherPage />} /><Route path="/chat" element={<ChatPage />} /><Route path="/conversations" element={<ConversationsPage />} /></Route></Route>
    <Route element={<AdminGate />}><Route element={<Layout />}><Route path="/admin" element={<AdminPage />} /><Route path="/admin/customer-view" element={<WeatherPage mode="admin" />} /><Route path="/admin/:section" element={<AdminPage />} /></Route></Route>
    <Route element={<UserGate />}><Route path="/weather/ai" element={<SurfaceShadowPage />} /></Route>
    <Route path="/documents" element={<Navigate to="/weather" replace />} />
    <Route path="*" element={<Navigate to="/" replace />} />
  </Routes></RouteEntrance></Suspense></MotionProvider>;
}

export function App() {
  return <BrowserRouter><FarmProvider><ApplicationRoutes /></FarmProvider></BrowserRouter>;
}
