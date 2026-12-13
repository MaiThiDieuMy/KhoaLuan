import { useMemo, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Activity, ArrowUpRight, ExternalLink, RefreshCw, Search, UserRound, Users } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../services/api";
import { AdminNotice, EmptyPanel, ErrorPanel, formatAdminDate, LoadingPanel, MetricTile, PageHeader, SectionHeading, StatusBadge } from "./admin-ui";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import { Input } from "./ui/input";

const pages = [{ title: "Trang giới thiệu", path: "/" }, { title: "Đăng nhập", path: "/login" }, { title: "Khu vườn", path: "/weather" }];
type TraceFilter = "all" | "failed" | "completed";
function count(value?: number | null) {
  return value == null || !Number.isFinite(value) ? "Chưa có dữ liệu" : value.toLocaleString("vi-VN", { maximumFractionDigits: 1 });
}

function AccountPicker({ choose, close }: { choose: (id: string) => void; close: () => void }) {
  const [draft, setDraft] = useState("");
  const [search, setSearch] = useState("");
  const query = useQuery({ queryKey: ["admin-users", search, 0], queryFn: () => api.adminUsers(search, 0) });
  const submit = (event: FormEvent) => { event.preventDefault(); setSearch(draft.trim()); };
  return <Card className="incident-picker" id="incident-account-picker">
    <SectionHeading title="Chọn tài khoản cần kiểm tra" detail="Tìm theo tên hoặc email. Chọn tài khoản để lọc lượt hỏi đáp." action={<Button variant="outline" onClick={close}>Đóng</Button>} />
    <form onSubmit={submit} className="incident-account-search"><label htmlFor="incident-account-search">Tên hoặc email<Input autoFocus id="incident-account-search" value={draft} onChange={event => setDraft(event.target.value)} maxLength={160} placeholder="Nhập tên hoặc email" /></label><Button type="submit"><Search size={16} />Tìm tài khoản</Button></form>
    {query.isLoading ? <LoadingPanel rows={2} /> : query.error ? <ErrorPanel error={query.error} retry={() => void query.refetch()} /> : !query.data?.items.length ? <EmptyPanel title="Không tìm thấy tài khoản" detail="Thử tên hoặc email khác." /> : <>
      <div className="incident-account-list">{query.data.items.map(user => <button type="button" key={user.user_id} onClick={() => choose(user.user_id)} className="incident-account-option"><span><strong>{user.full_name}</strong><small>{user.email}</small></span><span>{user.disabled_at ? "Đã khóa" : "Chọn"}<ArrowUpRight size={15} /></span></button>)}</div>
      <p className="incident-note">Đang hiển thị {query.data.items.length} / {query.data.total} tài khoản. <Link to="/admin/users">Mở quản lý người dùng</Link></p>
    </>}
  </Card>;
}

export function CustomerExperienceScreen() {
  const [params, setParams] = useSearchParams();
  const userId = params.get("user_id") || undefined;
  const [pickerOpen, setPickerOpen] = useState(false);
  const [filter, setFilter] = useState<TraceFilter>("all");
  const [search, setSearch] = useState("");
  const query = useQuery({ queryKey: ["admin-customer-experience", userId], queryFn: () => api.customerExperience(userId), staleTime: 15_000 });
  const data = query.data;
  const traces = data?.recent_traces;
  const visible = useMemo(() => {
    const text = search.trim().toLocaleLowerCase("vi");
    return (traces ?? []).filter(trace => (filter === "all" || trace.status === filter) && (!text || [trace.user_email, trace.trace_id, trace.error].some(value => value?.toLocaleLowerCase("vi").includes(text))))
      .sort((a, b) => Number(b.status === "failed") - Number(a.status === "failed") || new Date(b.created_at).valueOf() - new Date(a.created_at).valueOf());
  }, [traces, filter, search]);
  const closePicker = () => { setPickerOpen(false); document.getElementById("incident-account-toggle")?.focus(); };
  const choose = (id?: string) => {
    const next = new URLSearchParams(params);
    if (id) next.set("user_id", id); else next.delete("user_id");
    setParams(next); closePicker(); setFilter("all"); setSearch("");
  };
  const clearFilters = () => { setFilter("all"); setSearch(""); };
  const failedShown = (traces ?? []).filter(trace => trace.status === "failed").length;

  return <div className="incident-workspace space-y-5 pb-8">
    <PageHeader title="Sự cố người dùng" description="Tìm đúng tài khoản, xem lượt lỗi và mở nhật ký để kiểm tra." updatedAt={data?.checked_at} actions={<Button variant="outline" onClick={() => void query.refetch()} disabled={query.isFetching}><RefreshCw size={16} className={query.isFetching ? "animate-spin" : ""} />Làm mới</Button>} />
    <section className="incident-scope" aria-label="Phạm vi kiểm tra">
      <div className="incident-scope-icon">{userId ? <UserRound size={21} /> : <Users size={21} />}</div>
      <div className="incident-scope-copy"><p>Phạm vi hỏi đáp · 24 giờ gần nhất</p><h2>{userId ? data?.user?.full_name ?? "Tài khoản đã chọn" : "Tất cả tài khoản"}</h2><span>{userId ? data?.user?.email ?? (query.isLoading ? "Đọc thông tin tài khoản…" : "Chưa đọc được thông tin tài khoản") : "Xem các lượt hỏi đáp đã được hệ thống ghi nhận."}{data?.user?.disabled_at ? " · Đã khóa đăng nhập" : ""}</span></div>
      <div className="incident-scope-actions"><Button id="incident-account-toggle" variant="outline" aria-expanded={pickerOpen} aria-controls="incident-account-picker" onClick={() => setPickerOpen(value => !value)}><Search size={16} />{userId ? "Đổi tài khoản" : "Chọn tài khoản"}</Button>{userId && <Button variant="ghost" onClick={() => choose()}>Xem tất cả</Button>}</div>
    </section>
    {pickerOpen && <AccountPicker choose={choose} close={closePicker} />}
    {query.isLoading ? <LoadingPanel /> : !data ? <ErrorPanel error={query.error} retry={() => void query.refetch()} /> : <>
      {query.error && <AdminNotice title="Chưa làm mới được dữ liệu" tone="warning">Đang giữ lần đọc lúc {formatAdminDate(data.checked_at)}. Thử làm mới lại.</AdminNotice>}
      <div className="incident-layout">
        <div className="incident-main">
          <section className="incident-summary" aria-label="Hỏi đáp trong phạm vi đang chọn">
            <MetricTile label="Lượt hỏi đáp đã ghi nhận" value={count(data.chat_24h.total)} note="Trong 24 giờ · theo phạm vi đang chọn" />
            <MetricTile label="Lượt hỏi đáp lỗi" value={count(data.chat_24h.failed)} note={data.chat_24h.failed > 0 ? "Mở nhật ký của lượt lỗi để xem nguyên nhân" : "Chưa ghi nhận lượt lỗi trong 24 giờ"} tone={data.chat_24h.failed > 0 ? "danger" : "success"} />
          </section>
          <Card className="incident-traces">
            <SectionHeading title="Kiểm tra lượt hỏi đáp" detail="Tối đa 20 lượt gần đây. Ưu tiên lượt lỗi, mới nhất trong mỗi nhóm; không hiển thị nội dung câu hỏi." />
            <div className="incident-filters">
              <div className="incident-filter-buttons" role="group" aria-label="Lọc trạng thái hỏi đáp">{([{ id: "all", label: "Tất cả", count: traces?.length ?? 0 }, { id: "failed", label: "Lượt lỗi", count: failedShown }, { id: "completed", label: "Hoàn tất", count: (traces?.length ?? 0) - failedShown }] as const).map(item => <button key={item.id} id={`incident-filter-${item.id}`} type="button" aria-pressed={filter === item.id} onClick={() => setFilter(item.id)}>{item.label}<span>{item.count}</span></button>)}</div>
              <label className="incident-trace-search"><Search size={17} aria-hidden="true" /><span className="sr-only">Tìm trong các lượt đã tải</span><Input value={search} onChange={event => setSearch(event.target.value)} placeholder="Tìm email, mã lượt hoặc lỗi" maxLength={200} /></label>
            </div>
            <p className="incident-result-count" role="status">Hiển thị {visible.length} / {traces?.length ?? 0} lượt đã tải{search || filter !== "all" ? <button type="button" onClick={clearFilters}>Xóa bộ lọc</button> : null}</p>
            {!traces?.length ? <EmptyPanel title="Chưa ghi nhận lượt hỏi đáp trong 24 giờ" detail="Có thể chọn tài khoản khác để kiểm tra. Sự cố mạng hoặc trình duyệt chưa tới máy chủ sẽ không xuất hiện trong danh sách này." /> : !visible.length ? <EmptyPanel title="Không có lượt khớp bộ lọc" detail="Xóa bộ lọc hoặc thử email, mã lượt hay thông báo lỗi khác." /> : <div className="incident-records">{visible.map(trace => <article key={trace.trace_id} className="incident-record" data-state={trace.status}>
              <div className="incident-record-top"><StatusBadge value={trace.status} /><time dateTime={trace.created_at}>{formatAdminDate(trace.created_at)}</time></div>
              <div className="incident-record-body"><div><h3>{trace.user_email}</h3><p className={trace.status === "failed" ? "incident-error" : "incident-complete"}>{trace.status === "failed" ? trace.error ?? "Lượt xử lý thất bại; mở nhật ký để kiểm tra." : "Hệ thống đã hoàn tất xử lý lượt hỏi đáp."}</p></div><Link to={`/admin/monitoring?trace_id=${encodeURIComponent(trace.trace_id)}`} className="incident-log-link">Mở nhật ký<ArrowUpRight size={16} /></Link></div>
              <details className="incident-trace-details"><summary>{trace.error ? "Chi tiết lỗi và mã lượt" : "Mã lượt và tài khoản"}</summary>{trace.error && <p className="incident-full-error">{trace.error}</p>}<dl><div><dt>Mã lượt</dt><dd>{trace.trace_id}</dd></div><div><dt>Tài khoản</dt><dd>{trace.user_id}</dd></div></dl>{!userId && <Link to={`/admin/customer-experience?user_id=${encodeURIComponent(trace.user_id)}`}>Chỉ xem tài khoản này</Link>}</details>
            </article>)}</div>}
          </Card>
        </div>
        <aside className="incident-side" aria-label="Dịch vụ và công cụ kiểm tra">
          <Card className="incident-services"><SectionHeading title="Lỗi dịch vụ" detail="Toàn hệ thống · 1 giờ gần nhất. Không lọc theo tài khoản." />
            {data.api_errors.status !== "connected" && <div className="mt-3"><AdminNotice title="Chưa đọc được số lỗi HTTP" tone="warning">Nguồn giám sát chưa kết nối. Giá trị thiếu không được coi là 0.</AdminNotice></div>}
            <dl>{([{ key: "account", label: "Tài khoản" }, { key: "weather", label: "Thời tiết" }, { key: "chat", label: "Trợ lý" }] as const).map(item => {
              const value = data.api_errors.status === "connected" ? data.api_errors.flows?.[item.key] : undefined;
              return <div key={item.key} data-state={value == null ? "unknown" : value > 0 ? "failed" : "quiet"}><dt>{item.label}<small>Lỗi máy chủ HTTP 5xx</small></dt><dd>{count(value)}</dd></div>;
            })}</dl><Link to="/admin/monitoring" className="incident-tool-link"><Activity size={16} />Mở giám sát hệ thống<ArrowUpRight size={15} /></Link>
          </Card>
          <Card className="incident-tools"><h2>Công cụ xử lý</h2>
            {userId && <Link to={`/admin/customer-view?user_id=${encodeURIComponent(userId)}`} className="incident-tool-link"><UserRound size={16} />Xem khu vườn tài khoản<ArrowUpRight size={15} /></Link>}
            <Link to="/admin/users" className="incident-tool-link"><Users size={16} />Quản lý người dùng<ArrowUpRight size={15} /></Link><Link to="/admin/chat-test" className="incident-tool-link">Kiểm thử hỏi đáp<ArrowUpRight size={15} /></Link>
            <details className="incident-guide"><summary>Cách kiểm tra sự cố</summary><ol><li>Chọn tài khoản và đối chiếu thời điểm báo lỗi.</li><li>Mở nhật ký của lượt tương ứng để đọc nguyên nhân.</li><li>Dùng Kiểm thử hỏi đáp để tái hiện khi phù hợp.</li></ol><p>Lỗi JavaScript hoặc lỗi mạng chưa tới máy chủ cần đối chiếu ảnh, thời điểm và Console/Network của trình duyệt.</p></details>
            <details className="incident-guide"><summary>Mở trang người dùng</summary><p>Các liên kết mở tab mới. Khu vườn cần phiên đăng nhập người dùng của bạn.</p><nav aria-label="Trang người dùng">{pages.map(page => <a key={page.path} href={page.path} target="_blank" rel="noopener noreferrer">{page.title}<ExternalLink size={14} /></a>)}</nav></details>
          </Card>
        </aside>
      </div>
    </>}
  </div>;
}
