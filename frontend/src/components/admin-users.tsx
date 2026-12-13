import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { api } from "../services/api";
import type { AdminUser } from "../types";
import { EmptyPanel, ErrorPanel, formatAdminDate, LoadingPanel, PageHeader } from "./admin-ui";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import { Input } from "./ui/input";

const pageSize = 25;

export function AdminUsers() {
  const client = useQueryClient();
  const [draft, setDraft] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [notice, setNotice] = useState("");
  const query = useQuery({ queryKey: ["admin-users", search, offset], queryFn: () => api.adminUsers(search, offset) });
  const changeStatus = useMutation({
    mutationFn: ({ user, enabled }: { user: AdminUser; enabled: boolean }) => api.adminSetUserEnabled(user.user_id, enabled),
    onSuccess: (updated) => {
      setNotice(`Đã ${updated.disabled_at ? "khóa" : "mở khóa"} tài khoản ${updated.email}.`);
      void client.invalidateQueries({ queryKey: ["admin-users"] });
    },
  });
  const submit = (event: FormEvent) => { event.preventDefault(); setSearch(draft.trim()); setOffset(0); setNotice(""); };
  const toggle = (user: AdminUser) => {
    const enabled = user.disabled_at !== null;
    const verb = enabled ? "mở khóa" : "khóa";
    if (!window.confirm(`${verb === "khóa" ? "Khóa" : "Mở khóa"} tài khoản ${user.email}?${enabled ? "" : " Các phiên đăng nhập hiện tại sẽ bị thu hồi."}`)) return;
    setNotice("");
    changeStatus.mutate({ user, enabled });
  };

  return <div className="space-y-5 pb-8">
    <PageHeader title="Người dùng" description="Tìm tài khoản, xem khu vườn theo vị trí đã lưu, kiểm tra sự cố và quản lý quyền đăng nhập." />
    <Card className="p-4 sm:p-5">
      <form onSubmit={submit} className="flex flex-col gap-3 sm:flex-row sm:items-end">
        <label className="flex-1 text-sm font-medium text-slate-700">Tên hoặc email
          <Input value={draft} onChange={(event) => setDraft(event.target.value)} maxLength={160} placeholder="Tìm người dùng" className="mt-1" />
        </label>
        <Button type="submit">Tìm kiếm</Button>
      </form>
      {notice && <p role="status" className="mt-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-900">{notice}</p>}
      {changeStatus.error && <p role="alert" className="mt-4 text-sm text-rose-800">{changeStatus.error.message}</p>}
      {query.isLoading ? <div className="mt-5"><LoadingPanel rows={4} /></div> : query.error ? <div className="mt-5"><ErrorPanel error={query.error} retry={() => void query.refetch()} /></div> : query.data && <>
        <p className="mt-5 text-sm text-slate-600">{query.data.total} tài khoản{search ? ` phù hợp với “${search}”` : ""}</p>
        {query.data.items.length === 0 ? <div className="mt-4"><EmptyPanel title="Không tìm thấy tài khoản" detail={search ? "Thử tên hoặc email khác." : "Chưa có tài khoản người trồng nào đăng ký."} /></div> : <>
          <div className="mt-3 space-y-3 xl:hidden">{query.data.items.map((user) => <section key={user.user_id} className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-start justify-between gap-3"><p className="font-semibold text-slate-900">{user.full_name}</p><span className={`shrink-0 rounded-md px-2 py-1 text-[11px] font-semibold ${user.disabled_at?"bg-rose-50 text-rose-800":"bg-emerald-50 text-emerald-800"}`}>{user.disabled_at?"Đã khóa":"Đang hoạt động"}</span></div><p className="mt-1 break-all text-sm text-slate-500">{user.email}</p><details className="mt-3 border-t border-slate-100 pt-2"><summary className="min-h-9 cursor-pointer py-1 text-xs font-semibold text-emerald-800">Vườn và thao tác</summary>
            <dl className="mt-3 space-y-2 border-t border-slate-100 pt-3 text-sm"><div><dt className="text-slate-500">Vườn đã lưu</dt><dd className="mt-0.5 text-slate-800">{user.location_label ?? "Chưa chọn"}</dd></div><div><dt className="text-slate-500">Ngày tạo</dt><dd className="text-slate-800">{formatAdminDate(user.created_at)}</dd></div><div><dt className="text-slate-500">Trạng thái</dt><dd className={user.disabled_at ? "font-medium text-rose-800" : "font-medium text-emerald-800"}>{user.disabled_at ? "Đã khóa" : "Đang hoạt động"}</dd></div></dl>
            <div className="mt-4 flex flex-wrap items-center gap-3"><Link to={`/admin/customer-view?user_id=${encodeURIComponent(user.user_id)}`} className="text-sm font-semibold text-emerald-800 underline underline-offset-2">Xem khu vườn</Link><Link to={`/admin/customer-experience?user_id=${encodeURIComponent(user.user_id)}`} className="text-sm font-semibold text-emerald-800 underline underline-offset-2">Xem sự cố</Link><Button variant={user.disabled_at ? "outline" : "danger"} disabled={changeStatus.isPending} onClick={() => toggle(user)}>{user.disabled_at ? "Mở khóa" : "Khóa tài khoản"}</Button></div>
          </details></section>)}</div>
          <div className="mt-3 hidden overflow-x-auto rounded-lg border border-slate-200 xl:block"><table className="admin-table min-w-[44rem]"><thead><tr><th>Người dùng</th><th>Vườn đã lưu</th><th>Ngày tạo</th><th>Trạng thái</th><th>Thao tác</th></tr></thead><tbody>
            {query.data.items.map((user) => <tr key={user.user_id}><td><p className="font-medium text-slate-900">{user.full_name}</p><p className="text-xs text-slate-600">{user.email}</p></td><td>{user.location_label ?? "Chưa chọn"}</td><td>{formatAdminDate(user.created_at)}</td><td><span className={user.disabled_at ? "text-rose-800" : "text-emerald-800"}>{user.disabled_at ? "Đã khóa" : "Đang hoạt động"}</span></td><td><div className="flex items-center gap-3"><Link to={`/admin/customer-view?user_id=${encodeURIComponent(user.user_id)}`} className="whitespace-nowrap text-sm font-semibold text-emerald-800 underline underline-offset-2">Xem khu vườn</Link><Link to={`/admin/customer-experience?user_id=${encodeURIComponent(user.user_id)}`} className="whitespace-nowrap text-sm font-semibold text-emerald-800 underline underline-offset-2">Xem sự cố</Link><Button size="sm" variant={user.disabled_at ? "outline" : "danger"} disabled={changeStatus.isPending} onClick={() => toggle(user)}>{user.disabled_at ? "Mở khóa" : "Khóa tài khoản"}</Button></div></td></tr>)}
          </tbody></table></div>
        </>}
        {query.data.total > pageSize && <div className="mt-4 flex items-center justify-between gap-3"><span className="text-sm text-slate-600">{offset + 1}–{Math.min(offset + pageSize, query.data.total)} / {query.data.total}</span><div className="flex gap-2"><Button variant="outline" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - pageSize))}>Trước</Button><Button variant="outline" disabled={offset + pageSize >= query.data.total} onClick={() => setOffset(offset + pageSize)}>Sau</Button></div></div>}
      </>}
    </Card>
  </div>;
}
