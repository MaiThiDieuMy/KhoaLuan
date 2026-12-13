import { useQuery } from "@tanstack/react-query";
import { Activity, ArrowUpRight, CircleAlert, CloudSun, ExternalLink, RefreshCw, Users } from "lucide-react";
import { Link } from "react-router-dom";

import { api } from "../services/api";
import type { AdminDashboard } from "../types";
import { ErrorPanel, formatAdminDate, LoadingPanel, PageHeader } from "./admin-ui";
import { Button } from "./ui/button";

const coreServices = ["frontend", "backend", "postgres", "prometheus", "loki"];
const serviceNames: Record<string, string> = {
  frontend: "Trang web", backend: "API", postgres: "Cơ sở dữ liệu", prometheus: "Chỉ số", loki: "Nhật ký",
};

function number(value: number | null | undefined, digits = 0) {
  return value == null || !Number.isFinite(value) ? "Chưa có dữ liệu" : value.toLocaleString("vi-VN", { maximumFractionDigits: digits });
}

function systemState(data: AdminDashboard) {
  const unavailable = data.services.filter((service) => coreServices.includes(service.id) && service.status === "unavailable");
  if (unavailable.length || data.alerts.length) return { label: "Cần kiểm tra hệ thống", tone: "border-amber-400 bg-amber-50 text-amber-950", detail: `${unavailable.length} dịch vụ cốt lõi chưa sẵn sàng · ${data.alerts.length} cảnh báo đang phát` };
  if (data.prometheus.status !== "connected") return { label: "Chưa đủ tín hiệu giám sát", tone: "border-slate-300 bg-slate-50 text-slate-800", detail: "Không đọc được chỉ số từ Prometheus. Kiểm tra mục Giám sát." };
  return { label: "Các dịch vụ cốt lõi đang phản hồi", tone: "border-emerald-400 bg-[#eef7eb] text-emerald-950", detail: "Theo dữ liệu kiểm tra mới nhất của backend." };
}

export function AdminHome() {
  const dashboard = useQuery({ queryKey: ["admin-dashboard", "1h"], queryFn: () => api.adminDashboard("1h"), refetchInterval: 30_000, refetchIntervalInBackground: false, staleTime: 8_000 });
  const customer = useQuery({ queryKey: ["admin-customer-experience", undefined], queryFn: () => api.customerExperience(), refetchInterval: 60_000, refetchIntervalInBackground: false, staleTime: 15_000 });
  const data = dashboard.data;
  const state = data ? systemState(data) : null;
  const failures = customer.data?.recent_traces.filter((trace) => trace.status === "failed").slice(0, 4) ?? [];

  return <div className="space-y-6 pb-8">
    <PageHeader title="Tổng quan vận hành" description="Theo dõi sản phẩm, dịch vụ và sự cố cần xử lý." actions={<Button variant="outline" onClick={()=>{void dashboard.refetch();void customer.refetch();}} disabled={dashboard.isFetching}><RefreshCw size={16}/>Cập nhật</Button>}/>

    {dashboard.isLoading ? <LoadingPanel /> : !data ? <ErrorPanel error={dashboard.error} retry={() => void dashboard.refetch()} /> : <>
      <section className={`rounded-2xl border-l-4 p-5 ${state!.tone}`} aria-label="Tình trạng hệ thống">
        <div className="flex flex-wrap items-center justify-between gap-3"><div><h2 className="text-lg font-bold">{state!.label}</h2><p className="mt-1 text-sm">{state!.detail}</p></div><Link to="/admin/monitoring" className="inline-flex items-center gap-1 text-sm font-semibold underline underline-offset-4">Xem giám sát<ArrowUpRight size={16} /></Link></div>
        <p className="mt-3 text-xs opacity-75">Kiểm tra lúc {formatAdminDate(data.generated_at)}</p>
      </section>

      <section aria-label="Chỉ số một giờ qua" className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <div className="farm-card"><p className="text-sm text-[#607369]">Yêu cầu API · 1 giờ</p><strong className="mt-2 block text-2xl text-[#173f31]">{number(data.summary.requests)}</strong></div>
        <div className="farm-card"><p className="text-sm text-[#607369]">Lỗi máy chủ · 1 giờ</p><strong className={`mt-2 block text-2xl ${data.summary.errors_5xx ? "text-rose-800" : "text-[#173f31]"}`}>{number(data.summary.errors_5xx)}</strong></div>
        <div className="farm-card"><p className="text-sm text-[#607369]">Độ trễ p95</p><strong className="mt-2 block text-2xl text-[#173f31]">{data.summary.p95_seconds == null ? "Chưa có dữ liệu" : `${number(data.summary.p95_seconds, 2)} giây`}</strong></div>
        <div className="farm-card"><p className="text-sm text-[#607369]">Cảnh báo đang phát</p><strong className={`mt-2 block text-2xl ${data.alerts.length ? "text-amber-800" : "text-[#173f31]"}`}>{data.prometheus.status === "connected" ? number(data.alerts.length) : "Chưa có dữ liệu"}</strong></div>
      </section>

      <div className="grid gap-4 lg:grid-cols-[1.15fr_.85fr]">
        <section className="farm-card"><div className="flex items-center gap-2 text-emerald-800"><CloudSun size={20} /><span className="text-sm font-semibold">Sản phẩm người dùng</span></div><h2 className="farm-title mt-2">Khu vườn mà người trồng nhìn thấy</h2><p className="mt-2 max-w-xl text-sm leading-6 text-[#607369]">Mở đúng trang dự báo và trợ lý. Khi cần xem vấn đề của một tài khoản, đi từ danh sách người dùng đến trace của họ.</p>
          <div className="mt-5 flex flex-wrap gap-2"><a href="/weather" target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-800 px-4 py-2.5 text-sm font-semibold text-white hover:bg-emerald-900">Mở khu vườn<ExternalLink size={15} /></a><Link to="/admin/users" className="inline-flex items-center gap-1.5 rounded-xl border border-[#cfdfcb] px-4 py-2.5 text-sm font-semibold text-[#285640] hover:bg-[#f2f8ef]"><Users size={16} />Quản lý người dùng</Link><Link to="/admin/customer-experience" className="inline-flex items-center gap-1.5 rounded-xl border border-[#cfdfcb] px-4 py-2.5 text-sm font-semibold text-[#285640] hover:bg-[#f2f8ef]"><CircleAlert size={16} />Kiểm tra sự cố</Link></div>
          <p className="mt-4 text-xs leading-5 text-[#718178]">Trang khu vườn dùng phiên người trồng riêng; phiên admin không tự đăng nhập thay họ.</p>
        </section>

        <section className="farm-card"><div className="flex items-center gap-2 text-emerald-800"><Activity size={20} /><span className="text-sm font-semibold">Dịch vụ cốt lõi</span></div><h2 className="farm-title mt-2">Trạng thái hiện tại</h2><ul className="mt-4 divide-y divide-[#e6eee3]">{coreServices.map((id) => { const service = data.services.find((item) => item.id === id); const okay = service && ["ready", "reachable", "healthy"].includes(service.status); return <li key={id} className="flex items-center justify-between gap-3 py-2.5 text-sm"><span>{serviceNames[id]}</span><span className={`inline-flex items-center gap-1.5 font-semibold ${okay ? "text-emerald-800" : "text-amber-800"}`}><span className={`size-2 rounded-full ${okay ? "bg-emerald-600" : "bg-amber-500"}`} />{okay ? "Đang chạy" : service ? "Cần kiểm tra" : "Chưa ghi nhận"}</span></li>; })}</ul><Link to="/admin/monitoring" className="mt-3 inline-flex items-center gap-1 text-sm font-semibold text-emerald-800 underline underline-offset-4">Mở số liệu và nhật ký<ArrowUpRight size={15} /></Link></section>
      </div>

      <section className="farm-card"><div className="flex flex-wrap items-center justify-between gap-2"><div><h2 className="farm-title">Hỏi đáp lỗi gần đây</h2><p className="mt-1 text-sm text-[#607369]">Trace của người trồng trong 24 giờ; câu hỏi không hiện tại đây.</p></div><Link to="/admin/customer-experience" className="text-sm font-semibold text-emerald-800 underline underline-offset-4">Xem tất cả</Link></div>{customer.isLoading ? <div className="mt-4"><LoadingPanel rows={2} /></div> : customer.error ? <p className="mt-4 text-sm text-amber-800">Chưa đọc được trace người dùng.</p> : failures.length === 0 ? <p className="mt-4 rounded-xl bg-[#f2f8ef] p-4 text-sm text-[#4f6958]">Chưa ghi nhận trace hỏi đáp lỗi trong 24 giờ qua.</p> : <ul className="mt-4 divide-y divide-[#e6eee3]">{failures.map((trace) => <li key={trace.trace_id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm"><div><p className="font-semibold text-[#173f31]">{trace.user_email}</p><p className="mt-0.5 text-xs text-[#6b7d70]">{formatAdminDate(trace.created_at)} · {trace.error ?? "Lỗi chưa có mô tả"}</p></div><Link to={`/admin/customer-experience?user_id=${encodeURIComponent(trace.user_id)}`} className="font-semibold text-emerald-800 underline underline-offset-4">Xem trace</Link></li>)}</ul>}</section>
    </>}
  </div>;
}
