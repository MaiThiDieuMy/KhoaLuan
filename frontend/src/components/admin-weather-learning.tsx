import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Database, LockKeyhole, Play, RefreshCw, CalendarDays, Layers3, Cpu, SlidersHorizontal, ChartNoAxesCombined, ShieldCheck, CircleAlert } from "lucide-react";
import { api } from "../services/api";
import type { WeatherTrainingJob } from "../types";
import { Card } from "./ui/card";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { AdminTabs, AdminTabPanel, EmptyPanel, ErrorPanel, LoadingPanel, SectionHeading, formatAdminDate, statusTone } from "./admin-ui";

const date = (value?: string | null) => value ? value.split("-").reverse().join("/") : "Chưa có";
const number = (value: number) => value.toLocaleString("vi-VN", { maximumFractionDigits: 4 });
const jobLabels: Record<string, string> = { QUEUED: "Đang chờ", RUNNING: "Đang huấn luyện", COMPLETED: "Đã có kết quả", FAILED: "Chạy không thành công" };
const targetLabels: Record<string, string> = { "2t": "Nhiệt độ", "2d": "Điểm sương", "10u": "Gió Đông–Tây", "10v": "Gió Bắc–Nam", tp: "Mưa", ssr: "Bức xạ sóng ngắn", str: "Bức xạ sóng dài" };
const jobErrors: Record<string, string> = {
  SELECTED_DATA_CHANGED_BEFORE_TRAINING: "Dữ liệu hoặc cấu hình đã đổi sau khi xác nhận. Chọn lại khoảng ngày để tạo lượt mới.",
  SELECTED_DATA_CHANGED_DURING_SNAPSHOT: "Dữ liệu thay đổi trong lúc chụp đầu vào. Cập nhật dữ liệu rồi tạo lượt mới.",
  SELECTED_SPLITS_CHANGED: "Các mẫu học hoặc kiểm tra đã đổi. Cần tạo lượt mới với bộ dữ liệu được khóa lại.",
  NEW_CHRONOLOGICAL_SPLITS_NOT_READY: "Dữ liệu chưa đủ để tách ba tập không chồng nhãn.",
  INPUT_OR_CODE_CHANGED_DURING_TRAINING: "Dữ liệu hoặc mã huấn luyện thay đổi trong lúc chạy. Kết quả chưa được chấp nhận.",
  BASELINE_WEIGHTS_CHANGED: "Trọng số đối chứng không khớp hồ sơ đã khóa. Kiểm tra lại model gốc.",
  TRAINING_TIMEOUT: "Đã hết thời gian chạy cho phép. Xem nhật ký để điều chỉnh số mẫu hoặc cấu hình.",
  WORKER_INTERRUPTED: "Máy huấn luyện bị ngắt khi đang chạy. Kiểm tra nhật ký trước khi tạo lượt mới.",
  TRAINING_PROCESS_FAILED: "Tiến trình huấn luyện gặp lỗi. Xem nhật ký theo mã lượt bên dưới.",
  TRAINING_FAILED: "Không hoàn thành được tác vụ. Xem nhật ký theo mã lượt bên dưới.",
};

function TrainingResult({ job }: { job: WeatherTrainingJob }) {
  const result = job.result;
  const assessment = result?.assessment;
  return <article className="rounded-xl border border-slate-200 p-4 text-sm">
    <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold text-slate-900">{job.mode === "fine_tune" ? "Tinh chỉnh model" : "Huấn luyện từ đầu"}</h3><span className={`rounded-full px-3 py-1 text-xs font-medium ring-1 ring-inset ${statusTone(job.status)}`}>{jobLabels[job.status] ?? job.status}</span></div>
    <p className="mt-2 text-slate-600">{formatAdminDate(job.created_at)}{job.selection ? ` · ${date(job.selection.start_day)} – ${date(job.selection.end_day)}` : " · Lượt cũ chưa lưu lựa chọn ngày"}</p>
    <p className="mt-1 text-slate-600">{job.phase}</p>
    {job.progress && <p className="mt-3">Vòng học {job.progress.epoch} · MAE chuẩn hóa trên tập chọn model: {number(job.progress.validation_scaled_mae)}</p>}
    {job.error && <p role="alert" className="mt-3 rounded-lg bg-rose-50 p-3 text-rose-800">{jobErrors[job.error] ?? job.error}</p>}
    {result && <div className="mt-4 space-y-3">
      <div className="grid grid-cols-2 gap-3 rounded-lg bg-slate-50 p-3"><div><p className="text-xs text-slate-600">MAE chuẩn hóa · bản đối chứng</p><p className="mt-1 text-xl font-semibold tabular-nums">{number(result.baseline_scaled_mae)}</p></div><div><p className="text-xs text-slate-600">MAE chuẩn hóa · ứng viên</p><p className="mt-1 text-xl font-semibold tabular-nums">{number(result.candidate_scaled_mae)}</p></div></div>
      <p className="leading-6">Sai số thấp hơn là tốt hơn trên cùng tập kiểm tra. {assessment?.comparison_status === "BETTER" ? "Ứng viên đạt tiêu chí so sánh với một trọng số gốc." : "Chưa xác nhận ứng viên đạt đủ tiêu chí so sánh."} Đây là đánh giá phát triển bằng ERA5.</p>
      {assessment && <><ul className="space-y-2">{assessment.checks.map(check => <li key={check.id} className="flex items-start justify-between gap-4 border-b border-slate-100 pb-2"><span>{check.label}</span><span className={`shrink-0 font-medium ${check.status === "PASS" ? "text-emerald-800" : check.status === "FAIL" ? "text-rose-800" : "text-slate-500"}`}>{check.status === "PASS" ? "Đạt" : check.status === "FAIL" ? "Chưa đạt" : "Chưa đo"}</span></li>)}</ul>
        <details><summary className="cursor-pointer py-2 font-medium text-emerald-900">Xem MAE, RMSE và Bias từng biến</summary><div className="mt-2 overflow-x-auto"><table className="admin-table"><caption className="pb-3 text-left text-xs text-slate-600">Mỗi ô: bản đối chứng → ứng viên. MAE và RMSE càng thấp càng tốt; Bias gần 0.</caption><thead><tr><th>Biến / đơn vị</th><th>MAE</th><th>RMSE</th><th>Bias</th></tr></thead><tbody>{assessment.metrics.map(row => <tr key={row.target}><td>{targetLabels[row.target] ?? row.target}<span className="block text-xs text-slate-500">{row.unit}</span></td>{(["mae", "rmse", "bias"] as const).map(metric => <td key={metric} className="whitespace-nowrap tabular-nums">{number(row[metric].baseline)} → {number(row[metric].candidate)}</td>)}</tr>)}</tbody></table></div></details>
        <p className="rounded-lg bg-amber-50 p-3 leading-6 text-amber-900">{assessment.promotion_reason}</p></>}
    </div>}
    <details className="mt-3"><summary className="cursor-pointer py-1 text-xs text-slate-500">Mã lượt và bộ đánh giá</summary><p className="mt-2 break-all font-mono text-xs text-slate-500">Lượt: {job.job_id}<br />Bộ đánh giá: {job.selection?.selection_id ?? result?.evaluation_cohort_id ?? "Lượt cũ chưa có mã cố định"}</p></details>
  </article>;
}

export function AdminWeatherLearning() {
  const client = useQueryClient();
  const [tab, setTab] = useState<"training" | "results" | "release">("training");
  const [mode, setMode] = useState<"fine_tune" | "retrain">("fine_tune");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [reviewId, setReviewId] = useState<string | null>(null);
  const query = useQuery({ queryKey: ["weather-learning"], queryFn: api.weatherLearning, refetchInterval: 15000, refetchIntervalInBackground: false });
  const data = query.data;
  useEffect(() => {
    if (data?.daily.first_day) setStart(value => value || data.daily.first_day!);
    if (data?.daily.last_day) setEnd(value => value || data.daily.last_day!);
  }, [data?.daily.first_day, data?.daily.last_day]);
  const validDates = Boolean(start && end && start <= end);
  const planQuery = useQuery({ queryKey: ["weather-training-preview", start, end], queryFn: () => api.weatherTrainingPreview(start, end), enabled: validDates, refetchInterval: 15000, refetchIntervalInBackground: false });
  const plan = validDates ? planQuery.data : undefined;
  useEffect(() => setReviewId(null), [start, end, mode]);
  const mutation = useMutation({
    mutationFn: () => {
      if (!plan || plan.selection_id !== reviewId) throw new Error("Bộ dữ liệu đã đổi. Hãy kiểm tra và xác nhận lại.");
      return api.startWeatherTraining(mode, { start_day: start, end_day: end, selection_id: reviewId });
    },
    onSuccess: () => { setTab("results"); setReviewId(null); void client.invalidateQueries({ queryKey: ["weather-learning"] }); },
    onError: () => { setReviewId(null); void planQuery.refetch(); },
  });
  if (!data) return <Card><SectionHeading title="Dữ liệu và huấn luyện" detail="Đọc số liệu từ kho dữ liệu và worker hiện tại." /><div className="mt-4">{query.isLoading ? <LoadingPanel rows={2} /> : <ErrorPanel error={query.error} retry={() => void query.refetch()} />}</div></Card>;
  const busy = data.jobs.some(job => ["QUEUED", "RUNNING"].includes(job.status));
  const canRun = Boolean(plan?.ready && data.training.worker_online && !busy && !mutation.isPending && !planQuery.isFetching && !planQuery.isError && !query.isError);
  const reviewing = reviewId && plan?.selection_id === reviewId;

  const assessment = data.jobs.find(job => job.result?.assessment)?.result?.assessment;
  const gateLabels: Record<string, string> = { paired: "Cùng bộ kiểm tra", mae: "Sai số tốt hơn", serving: "So với model đang dùng", prospective: "Kiểm chứng dự báo mới", release: "Phê duyệt phát hành" };
  const gateStatus = (key: string) => {
    const ids = key === 'mae' ? ['mae', 'guardrails'] : [key];
    const checks = ids.map(id => assessment?.checks.find(check => check.id === id)?.status);
    return checks.some(status => status === 'FAIL') ? 'Chưa đạt' : checks.every(status => status === 'PASS') ? 'Đạt' : 'Chưa đo';
  };
  return <section aria-label="Quản lý dữ liệu và huấn luyện model" className="mlops-workspace">
    <dl className="mlops-inventory">
      <div className="mlops-stat"><span className="mlops-stat-icon"><Database /></span><div><dt>Tổng dữ liệu</dt><dd>{number(data.inventory.total_states)}</dd><small>Mốc sáu giờ, đã loại trùng</small></div></div>
      <div className="mlops-stat"><span className="mlops-stat-icon"><CalendarDays /></span><div><dt>Dữ liệu mới</dt><dd>{number(data.daily.complete_days)} <span className="text-sm font-normal tracking-normal">ngày</span></dd><small>{date(data.daily.first_day)} – {date(data.daily.last_day)}</small></div></div>
      <div className="mlops-stat" data-tone={data.plan.mature_origins === 0 ? "warning" : "info"}><span className="mlops-stat-icon"><Layers3 /></span><div><dt>Mẫu đủ nhãn</dt><dd>{number(data.plan.mature_origins)}</dd><small>{data.plan.mature_origins === 0 ? "Chưa có mẫu đủ lịch sử và 15 ngày tương lai" : "Có đủ lịch sử và 15 ngày tương lai"}</small></div></div>
      <div className="mlops-stat" data-tone={data.training.worker_online ? "success" : "warning"}><span className="mlops-stat-icon"><Cpu /></span><div><dt>Máy huấn luyện</dt><dd style={{fontSize:18,letterSpacing:'-.02em'}}>{data.training.worker_online ? 'Đang kết nối' : 'Mất kết nối'}</dd><small>{busy ? 'Có tác vụ đang xử lý' : 'Chưa có tác vụ đang chạy'}</small></div></div>
    </dl>
    <AdminTabs id="mlops" label="Công việc MLOps" value={tab} onChange={setTab} tabs={[
      {id:'training',label:'Huấn luyện',icon:<SlidersHorizontal />},
      {id:'results',label:'Kết quả',icon:<ChartNoAxesCombined />,count:data.jobs.length},
      {id:'release',label:'Áp dụng model',icon:<ShieldCheck />},
    ]} />
    <AdminTabPanel id="mlops" value="training" active={tab}>
      <div className="mlops-train-grid">
        <div className="mlops-form">
          <div className="mlops-form-head"><h2>Chuẩn bị lượt huấn luyện</h2><span className={`mlops-state ${!plan?.ready?'is-warning':''}`}>{plan?.ready?'Đủ điều kiện':'Chưa đủ dữ liệu'}</span></div>
          {plan&&!plan.ready&&<div className="mlops-notice" role="status"><CircleAlert/><div><strong>Chưa đủ dữ liệu để huấn luyện</strong><span>Cần tối thiểu {plan.minimum_contiguous_days} ngày liên tục theo cách chia hiện tại.</span><details className="mt-1"><summary className="cursor-pointer font-semibold underline decoration-dotted underline-offset-4">Xem lý do</summary><div className="mt-2 space-y-2">{plan.reasons.map(reason=><p key={reason}>{reason}</p>)}{plan.missing_days_between>0&&<p>Khoảng chọn thiếu {plan.missing_days_between} ngày.</p>}<p>Đây là yêu cầu kỹ thuật để tách ba tập; chưa phải lịch hẹn có dữ liệu hoặc bảo đảm đủ mẫu nghiên cứu.</p></div></details></div></div>}
          <div className="admin-form-block">
            <h3 className="admin-block-title"><CalendarDays />Khoảng dữ liệu mới</h3>
            <div className="grid gap-3 sm:grid-cols-2"><label className="space-y-1.5 text-xs font-semibold text-slate-600"><span className="block">Từ ngày (UTC)</span><Input type="date" value={start} min={data.daily.first_day??undefined} max={data.daily.last_day??undefined} onChange={event=>setStart(event.target.value)} disabled={mutation.isPending} /></label><label className="space-y-1.5 text-xs font-semibold text-slate-600"><span className="block">Đến ngày (UTC)</span><Input type="date" value={end} min={data.daily.first_day??undefined} max={data.daily.last_day??undefined} onChange={event=>setEnd(event.target.value)} disabled={mutation.isPending} /></label></div>
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2"><span className="text-xs text-slate-500">{validDates?`${date(start)} – ${date(end)}`:'Chọn đủ hai ngày'}</span><Button variant="ghost" className="text-xs" disabled={!data.daily.first_day||mutation.isPending} onClick={()=>{setStart(data.daily.first_day??'');setEnd(data.daily.last_day??'');}}>Chọn toàn bộ</Button></div>
            {!validDates&&<p role="alert" className="mt-2 text-xs text-rose-800">{start&&end?'Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.':'Chọn đủ ngày bắt đầu và ngày kết thúc.'}</p>}
            {validDates&&!plan&&planQuery.isLoading&&<LoadingPanel rows={1}/>}
            {planQuery.isError&&<ErrorPanel error={planQuery.error} retry={()=>void planQuery.refetch()}/>}
            {plan&&<dl className="mlops-mini-grid">{[['Ngày đã tải',plan.days],['Mốc thời tiết',plan.states],['Mẫu đủ nhãn',plan.mature_origins]].map(([label,value])=><div key={label} data-tone={label === "Mẫu đủ nhãn" && Number(value) === 0 ? "warning" : undefined}><dt>{label}</dt><dd>{number(Number(value))}</dd></div>)}</dl>}
          </div>
          <fieldset className="admin-form-block" disabled={mutation.isPending}><legend className="sr-only">Cách tạo ứng viên</legend><h3 className="admin-block-title"><SlidersHorizontal />Cách huấn luyện</h3><div className="mlops-modes">{([['fine_tune','Tinh chỉnh (fine-tune)','Học tiếp từ một trọng số TCN gốc.'],['retrain','Huấn luyện từ đầu','Khởi tạo mới, giữ cùng kiến trúc.']]as const).map(([value,label,detail])=><label className="mlops-mode" key={value}><input type="radio" name="training-mode" value={value} checked={mode===value} onChange={()=>setMode(value)}/><span><strong>{label}</strong><small>{detail}</small></span></label>)}</div></fieldset>

          <div className="mlops-action-bar"><p className={`mlops-worker ${!data.training.worker_online?'is-offline':''}`}><i/>{data.training.worker_online?'Máy đã kết nối':'Chờ kết nối máy'}{busy?' · đang có tác vụ':''}</p>{!reviewing&&<Button disabled={!canRun} onClick={()=>setReviewId(plan!.selection_id)}><Play size={16}/>{busy?'Đang có tác vụ':'Chuẩn bị huấn luyện'}</Button>}</div>
          {reviewing&&<div className="mt-4 rounded-xl border border-emerald-300 bg-emerald-50 p-4 text-sm"><h3 className="font-semibold">Xác nhận lượt huấn luyện</h3><p className="mt-2 leading-6">{date(start)} – {date(end)}. Học mới {plan!.splits.train.count} mẫu; chọn model {plan!.splits.validation.count}; kiểm tra {plan!.splits.test.count}.</p><p className="mt-2 text-xs text-emerald-900">Tạo ứng viên riêng; model phục vụ được thay sau khi đủ điều kiện phát hành.</p><div className="mt-4 flex flex-wrap gap-2"><Button disabled={!canRun} onClick={()=>mutation.mutate()}><Check size={16}/>{mutation.isPending?'Đang gửi…':'Xác nhận và chạy'}</Button><Button variant="outline" disabled={mutation.isPending} onClick={()=>setReviewId(null)}>Quay lại</Button></div></div>}
          {mutation.error&&<p role="alert" className="mt-3 text-sm text-rose-800">{mutation.error.message}</p>}
          {query.error&&<p role="alert" className="mt-3 text-sm text-rose-800">Chưa đọc được trạng thái mới. Cập nhật trước khi tạo tác vụ.</p>}
        </div>
        <aside className="mlops-side" aria-label="Thiết lập và bộ kiểm tra">
          <Card><SectionHeading title="Thiết lập lượt chạy"/><dl className="mlops-specs"><div><dt>Vòng học</dt><dd>{data.plan.training_parameters.epochs}</dd></div><div><dt>CPU</dt><dd>{data.plan.training_parameters.threads} luồng</dd></div><div><dt>Giới hạn</dt><dd>{number(data.plan.training_parameters.timeout_seconds/60)} phút</dd></div><div><dt>Thay model</dt><dd><LockKeyhole size={13} className="mr-1 inline"/>Chờ đánh giá</dd></div></dl><p className="mt-2 text-xs leading-5 text-slate-500">Thời gian hoàn tất phụ thuộc số mẫu và CPU.</p></Card>
          <Card><SectionHeading title="Bộ kiểm tra cố định"/>{plan&&<><dl className="mt-1 mlops-specs">{([['train','Học model'],['validation','Chọn model'],['test','Kiểm tra']]as const).map(([key,label])=><div key={key}><dt>{label}</dt><dd>{number(plan.splits[key].count)} mẫu</dd></div>)}</dl><details className="mt-2 text-xs leading-6 text-slate-600"><summary className="cursor-pointer py-2 font-semibold text-emerald-900">Cách chia và khóa dữ liệu</summary><div className="mt-2 space-y-3"><p>Mỗi mẫu cần 8 mốc lịch sử và 60 mốc tương lai (15 ngày). Chia theo thời gian 60% / 20% / 20%, rồi loại nhãn chồng lấn giữa các tập. Không nối qua ngày thiếu.</p><p>Khóa ngày, mã mẫu, phiên bản nguồn và cấu hình khi xác nhận. Validation chọn vòng học; hai model được chấm cùng test. Replay thêm tối đa {plan.replay_limit} mẫu train lịch sử, giữ riêng validation/test cũ.</p><p>Đổi khoảng ngày tạo bộ kiểm tra khác. Chạy lặp trên bộ đã xem điểm là đánh giá phát triển, không phải kiểm định độc lập.</p><p>{number(plan.values)} giá trị khí tượng trong khoảng chọn. Giá trị khí tượng khác số mẫu học.</p>{(['train','validation','test']as const).map(key=><p key={key}>{key}: {date(plan.splits[key].first_day)} – {date(plan.splits[key].last_day)}</p>)}</div></details></>}</Card>
        </aside>
      </div>
    </AdminTabPanel>
    <AdminTabPanel id="mlops" value="results" active={tab}>
      <Card><SectionHeading title="Kết quả huấn luyện" detail="So sánh ứng viên trên cùng bộ kiểm tra."/><div className="mt-5 space-y-4" aria-live="polite">{mutation.isSuccess&&<p role="status" className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-900">Đã tạo tác vụ. Tiến độ cập nhật sau mỗi vòng học.</p>}{data.jobs.length?data.jobs.map(job=><TrainingResult key={job.job_id} job={job}/>):<div className="py-8 text-center"><ChartNoAxesCombined size={32} className="mx-auto text-slate-300"/><h3 className="mt-4 font-semibold text-slate-700">Chưa có lượt huấn luyện</h3><p className="mt-2 text-sm text-slate-500">Kết quả và bảng so sánh sẽ xuất hiện tại đây.</p><Button variant="outline" className="mt-5" onClick={()=>setTab('training')}>Chuẩn bị lượt đầu tiên</Button></div>}</div></Card>
    </AdminTabPanel>
    <AdminTabPanel id="mlops" value="release" active={tab}>
      <div className="mlops-release-grid"><Card><SectionHeading title="Điều kiện áp dụng model" detail="Mở từng mục để xem yêu cầu."/><div className="mlops-gates mt-4">{data.release_policy.criteria.map(criterion=><details key={criterion.id} className="mlops-gate" data-status={gateStatus(criterion.id) === "Đạt" ? "pass" : gateStatus(criterion.id) === "Chưa đạt" ? "fail" : "unmeasured"}><summary><span>{gateLabels[criterion.id]??criterion.label}</span><span className="mlops-gate-status">{gateStatus(criterion.id)}</span></summary><p>{criterion.label}</p></details>)}</div></Card><Card><SectionHeading title="Trạng thái phát hành"/><div className="mlops-notice mt-4"><LockKeyhole/><div><strong>Chưa mở áp dụng</strong><span>Luồng này mới so một trọng số gốc; còn thiếu kiểm chứng cả tổ hợp và bước phát hành.</span></div></div><Button variant="outline" disabled className="mt-4 w-full"><LockKeyhole size={16}/>Chưa mở áp dụng ứng viên</Button><details className="mt-3 text-xs leading-6 text-slate-500"><summary className="cursor-pointer py-2 font-semibold">Phạm vi và cách thay model</summary><p className="mt-2">{data.release_policy.replacement}</p><p className="mt-2">Huấn luyện được quản trị viên kích hoạt thủ công. Chưa có điểm đo cho các cổng còn thiếu.</p></details></Card></div>
    </AdminTabPanel>
    <details className="admin-fold"><summary>Kho dữ liệu và trạng thái thu thập</summary><div className="grid gap-4 text-sm sm:grid-cols-2"><div><h3 className="font-semibold text-slate-700">Dữ liệu lịch sử</h3><p className="mt-2 text-slate-500">{number(data.historical.states)} mốc · {date(data.historical.first_day)} – {date(data.historical.last_day)}</p><p className="mt-2 text-xs leading-5 text-slate-500">Chỉ dùng lại phần train. Bộ chọn model và kiểm tra cũ được giữ riêng.</p></div><div><h3 className="font-semibold text-slate-700">Dữ liệu mới đã tải</h3><p className="mt-2 text-slate-500">{number(data.daily.complete_days*4)} mốc · {date(data.daily.first_day)} – {date(data.daily.last_day)}</p><p className="mt-2 text-xs leading-5 text-slate-500">Nguồn cung cấp đến {date(data.daily.latest_advertised_day)}; chưa đồng nghĩa đã tải xong. {data.daily.editions['0005']??0} biên nhận bản sơ bộ ERA5T. Ưu tiên bản chính thức cùng ngày.</p><p className="mt-2 text-xs leading-5 text-slate-500">Thiếu giữa khoảng: {data.daily.missing_days_between} ngày. Kiểm tra lúc {formatAdminDate(data.daily.last_checked_at)}.</p><p className="mt-2 text-xs leading-5 text-slate-500">{data.daily.job_status==='FAILED'?'Lượt thu gần nhất gặp lỗi.':data.daily.work_state==='WAITING'?'Đang chờ nguồn xử lý yêu cầu.':'Thu thập tiếp tục tự động.'}</p></div></div><Button variant="outline" className="mt-4" onClick={()=>{void query.refetch();if(validDates)void planQuery.refetch();}}><RefreshCw size={15}/>Cập nhật dữ liệu</Button></details>
  </section>;
}
