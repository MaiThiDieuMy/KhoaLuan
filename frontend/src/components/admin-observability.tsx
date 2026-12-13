import { useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight, Cpu, HardDrive, Layers, Search } from "lucide-react";
import type { AdminDashboard, MonitoringInfrastructure, MonitoringOperation } from "../types";
import { AdminNotice, EmptyPanel, MetricTile, SectionHeading, StatusBadge, formatAdminDate } from "./admin-ui";
import { Card } from "./ui/card";
import { Input } from "./ui/input";

const number = (value?: number | null, digits=0) => value == null || !Number.isFinite(value) ? "—" : value.toLocaleString('vi-VN', { maximumFractionDigits: digits });
const mib = (value?: number | null) => value == null ? '—' : `${number(value / 1048576)} MiB`;
const gib = (value?: number | null) => value == null ? '—' : `${number(value / 1073741824,1)} GiB`;
const workerNames: Record<string,string> = { 'admin-worker':'Tác vụ quản trị', 'weather-scheduler':'Lịch Weather cũ', 'weather-mlops':'MLOps cũ', 'surface-era5-watcher':'Theo dõi ERA5', 'surface-training':'Huấn luyện ứng viên' };
const stateNames: Record<string,string> = { running:'Đang chạy',exited:'Đã dừng',created:'Chưa chạy',restarting:'Đang khởi động lại',paused:'Tạm dừng',dead:'Lỗi tiến trình',online:'Có heartbeat',stale:'Mất heartbeat',unobserved:'Chưa có heartbeat',stopped:'Đã dừng',healthy:'Sẵn sàng',unhealthy:'Healthcheck lỗi',starting:'Đang khởi động',none:'Không có healthcheck' };
const operationNames: Record<string,string> = {weather_update:'Cập nhật Weather',weather_reprocess:'Xử lý lại Weather',rag_sync:'Đồng bộ RAG',rag_verify:'Kiểm tra RAG',model_verify:'Kiểm tra model',model_register:'Đăng ký model',model_prepare:'Chuẩn bị model',model_promote:'Áp dụng model',model_rollback:'Quay lại model'};

function SourceNotice({source}:{source?:MonitoringInfrastructure}) {
  return !source || source.status === 'unavailable' ? <AdminNotice tone="warning" title="Chưa kết nối được agent trên máy">CPU/RAM Windows và trạng thái Docker chưa có nguồn đọc. Kiểm tra agent; không thay dữ liệu thiếu bằng 0.</AdminNotice> : source.status === 'stale' ? <AdminNotice tone="warning" title="Số liệu máy đã ngừng cập nhật">Lần đo cuối {formatAdminDate(source.checked_at)}. Giá trị bên dưới là lần đọc trước.</AdminNotice> : source.host?.status!=='available'?<AdminNotice tone="warning" title="Agent chưa đọc được tài nguyên máy">Kiểm tra quyền và bộ đếm của hệ điều hành. Trạng thái Docker được đọc riêng.</AdminNotice>:<p className="monitor-footnote">Máy {source.host?.platform ?? 'host'} · đo {formatAdminDate(source.host?.checked_at)} · Docker {formatAdminDate(source.docker?.checked_at)} · mục tiêu lấy mẫu mỗi 15 giây.</p>;
}

export function ResourceSummary({source,onOpen}:{source?:MonitoringInfrastructure;onOpen:(view:string)=>void}) {
  const fresh=source?.status==='available', containers=source?.docker?.containers, workers=source?.workers;
  return <section className="obs-overview" aria-label="Máy và tiến trình vận hành">
    <button type="button" onClick={()=>onOpen('infrastructure')}><Cpu size={19}/><span>CPU máy {source?.host?.platform ?? ''}<strong>{fresh && source?.host?.cpu_percent!=null ? `${number(source.host.cpu_percent,1)}%` : 'Chưa cập nhật'}</strong></span><ArrowUpRight size={15}/></button>
    <button type="button" onClick={()=>onOpen('infrastructure')}><HardDrive size={19}/><span>RAM máy<strong>{fresh && source.host?.memory_total_bytes!=null && source.host.memory_available_bytes!=null ? `${gib(source.host.memory_total_bytes-source.host.memory_available_bytes)} / ${gib(source.host.memory_total_bytes)}` : 'Chưa cập nhật'}</strong></span><ArrowUpRight size={15}/></button>
    <button type="button" onClick={()=>onOpen('infrastructure')}><Layers size={19}/><span>Container đang chạy<strong>{fresh && source.docker?.status==='connected' ? `${containers?.filter(row=>row.state==='running').length ?? 0} / ${containers?.length ?? 0}` : 'Chưa cập nhật'}</strong></span><ArrowUpRight size={15}/></button>
    <button type="button" onClick={()=>onOpen('workers')}><Layers size={19}/><span>Worker có heartbeat<strong>{fresh && workers ? `${workers.filter(row=>row.state==='online').length} / ${workers.length}` : 'Chưa cập nhật'}</strong></span><ArrowUpRight size={15}/></button>
  </section>;
}

export function InfrastructurePanel({source,charts}:{source?:MonitoringInfrastructure;charts:ReactNode}) {
  const [filter,setFilter]=useState('all'); const [search,setSearch]=useState('');
  const containers=source?.docker?.containers ?? [];
  const visible=useMemo(()=>containers.filter(row=>(filter==='all'||(filter==='running'?row.state==='running':row.state!=='running'))&&(`${row.service} ${row.name}`.toLowerCase().includes(search.trim().toLowerCase()))).sort((a,b)=>Number(b.state==='running')-Number(a.state==='running')||(b.memory_bytes??0)-(a.memory_bytes??0)),[containers,filter,search]);
  const host=source?.host;
  return <>
    <SourceNotice source={source}/>
    <section className="ops-summary-grid"><MetricTile label="CPU toàn máy" value={`${number(host?.cpu_percent,1)}${host?.cpu_percent==null?'':'%'}`} note={`${number(host?.cpu_count)} CPU logic · khác CPU API.`}/><MetricTile label="RAM toàn máy đã dùng" value={host?.memory_total_bytes!=null&&host.memory_available_bytes!=null?gib(host.memory_total_bytes-host.memory_available_bytes):'—'} note={`Tổng ${gib(host?.memory_total_bytes)} · ${number(host?.memory_used_percent,1)}%`}/><MetricTile label="Thời gian máy hoạt động" value={host?.uptime_seconds==null?'—':`${number(host.uptime_seconds/3600,1)} giờ`} note="Từ lần khởi động hệ điều hành."/></section>
    <Card><SectionHeading title="Dung lượng ổ đĩa máy" detail="Dung lượng Windows; không phải dung lượng riêng từng bucket hoặc volume Docker."/>{!host?.volumes?.length?<div className="mt-4"><EmptyPanel title="Chưa có số liệu ổ đĩa" detail="Agent chưa đọc được bộ đếm này."/></div>:<div className="obs-volumes">{host.volumes.map(row=><article key={row.volume} data-warning={row.used_percent>90}><div><strong>{row.volume}</strong><span>Còn {gib(row.free_bytes)} / {gib(row.total_bytes)}</span></div><meter min={0} max={100} value={row.used_percent} aria-label={`Ổ ${row.volume} đã dùng ${number(row.used_percent,1)}%`}/><p>Đã dùng {number(row.used_percent,1)}%</p></article>)}</div>}</Card>
    {charts}
    <Card><SectionHeading title="Từng container của hệ thống" detail="Chỉ project agro-weather. CPU theo Docker CLI; RAM Docker đã trừ cache theo cách tính của CLI Linux. Container dừng không có mẫu tài nguyên hiện tại."/>
      {source?.docker?.status!=='connected'?<div className="mt-4"><EmptyPanel title="Chưa đọc được Docker" detail="Kiểm tra Docker Desktop và quyền đọc của agent."/></div>:<>
        <div className="obs-container-filters"><label><Search size={16}/><span className="sr-only">Tìm container</span><Input value={search} onChange={event=>setSearch(event.target.value)} placeholder="Tìm dịch vụ hoặc container"/></label><select aria-label="Lọc container" value={filter} onChange={event=>setFilter(event.target.value)}><option value="all">Tất cả trạng thái</option><option value="running">Đang chạy</option><option value="stopped">Các trạng thái khác</option></select><span>{visible.length} / {containers.length} container</span></div>
        {!visible.length?<EmptyPanel title="Không có container khớp bộ lọc" detail="Thử tên dịch vụ hoặc trạng thái khác."/>:<>
          <div className="obs-container-table relative overflow-x-auto"><table className="admin-table"><thead><tr><th>Dịch vụ</th><th>Trạng thái</th><th>CPU Docker</th><th>RAM Docker</th><th>PID/luồng</th><th>Khởi động lại</th><th>Healthcheck</th></tr></thead><tbody>{visible.map(row=><tr key={row.name}><td><strong>{row.service}</strong><small>{row.name}</small></td><td><span data-state={row.state} className="obs-state">{stateNames[row.state]??row.state}</span></td><td>{number(row.cpu_percent,2)}{row.cpu_percent==null?'':'%'}</td><td>{mib(row.memory_bytes)}</td><td>{number(row.pids)}</td><td>{number(row.restarts)}</td><td className={row.health==='unhealthy'?'text-rose-800':''}>{stateNames[row.health]??row.health}</td></tr>)}</tbody></table></div>
          <div className="obs-container-cards">{visible.map(row=><article key={row.name}><div><h3>{row.service}</h3><span className="obs-state" data-state={row.state}>{stateNames[row.state]??row.state}</span></div><dl><div><dt>CPU Docker</dt><dd>{number(row.cpu_percent,2)}{row.cpu_percent==null?'':'%'}</dd></div><div><dt>RAM Docker</dt><dd>{mib(row.memory_bytes)}</dd></div></dl><details><summary>Healthcheck và chi tiết</summary><p>{row.name}</p><p>{stateNames[row.health]??row.health} · khởi động lại {number(row.restarts)} lần · {number(row.pids)} PID/luồng.</p><p>Bắt đầu {formatAdminDate(row.started_at)} · mã thoát {number(row.exit_code)}.</p><p>Tổng mạng nhận/gửi {mib(row.network_rx_bytes)} / {mib(row.network_tx_bytes)}. Tổng I/O đọc/ghi {mib(row.block_read_bytes)} / {mib(row.block_write_bytes)}.</p></details></article>)}</div>
        </>}
      </>}
    </Card>
  </>;
}

function OperationRows({rows}:{rows:MonitoringOperation[]}) {
  return <ul className="obs-operations">{rows.map(row=><li key={row.operation_id}><div><strong>{operationNames[row.operation_type]??row.operation_type}</strong><StatusBadge value={row.status}/></div><p>{row.phase??'Chưa có mô tả bước xử lý'} · {row.elapsed_seconds==null?'Chưa bắt đầu':`${number(row.elapsed_seconds,1)} giây${row.status==='running'?' đã chạy':''}`}</p><small>Tạo {formatAdminDate(row.created_at)}{row.completed_at?` · xong ${formatAdminDate(row.completed_at)}`:''}</small><details><summary>Mã tác vụ</summary><p>{row.operation_id}</p></details></li>)}</ul>;
}

export function WorkersPanel({dashboard}:{dashboard:AdminDashboard}) {
  const source=dashboard.infrastructure, queue=dashboard.operations_queue;
  return <>
    <SourceNotice source={source}/>
    <Card><SectionHeading title="Worker và dấu hoạt động" detail="Heartbeat là tín hiệu của tiến trình; container đang chạy không xác nhận một tác vụ đã hoàn tất. Worker cũ đang dừng không tự khởi động khi mở trang."/>
      <div className="obs-workers">{source?.workers?.map(row=>{
        const container=source.docker?.containers?.find(item=>item.service===row.worker);
        const state=source.status==='stale'?'stale':row.state==='unobserved'&&container&&container.state!=='running'?'stopped':row.state;
        return <article key={row.worker} data-state={state}><div><h3>{workerNames[row.worker]??row.worker}</h3><span className="obs-state" data-state={state}>{stateNames[state]??state}</span></div><p>{row.phase?({idle:'Đang chờ tác vụ',checking:'Kiểm tra hàng đợi',processing:'Đang xử lý',waiting:'Chờ lượt kế tiếp'}[row.phase]??row.phase):'Chưa có thông tin bước xử lý'}{row.operation?` · ${operationNames[row.operation]??row.operation}`:''}</p><small>Heartbeat {formatAdminDate(row.heartbeat_at)}{row.age_seconds==null?'':` · ${number(row.age_seconds)} giây trước`}</small>{container&&<small>Container: {stateNames[container.state]??container.state}</small>}</article>;
      })??<EmptyPanel title="Chưa đọc được heartbeat" detail="Kiểm tra agent và lần cập nhật gần nhất."/>}</div>
    </Card>
    <section className="obs-queue-summary"><MetricTile label="Tác vụ đang chờ" value={number(queue?.queued)} note="Toàn bộ hàng đợi hiện tại."/><MetricTile label="Tác vụ đang xử lý" value={number(queue?.running)} note="Trạng thái lưu trong cơ sở dữ liệu."/><MetricTile label="Hoàn tất trong khoảng chọn" value={number(queue?.completed)}/><MetricTile label="Thất bại trong khoảng chọn" value={number(queue?.failed)} tone={(queue?.failed??0)>0?'danger':'default'}/></section>
    <section className="obs-queue-grid"><Card><SectionHeading title="Tác vụ đang chờ hoặc xử lý" detail="Tối đa 20 tác vụ, cũ nhất trước."/>{queue?.active.length?<OperationRows rows={queue.active}/>:<div className="mt-4"><EmptyPanel title={queue?'Hàng đợi quản trị không có tác vụ':'Chưa đọc được hàng đợi'} detail="Chỉ đọc trạng thái; trang này không tạo hoặc chạy lại tác vụ."/></div>}<Link to="/admin/operations" className="monitor-link">Mở quản lý tác vụ</Link></Card><Card><SectionHeading title="Lượt hoàn tất gần đây" detail="Tối đa 10 lượt có thời điểm hoàn tất trong khoảng đang chọn."/>{queue?.recent.length?<OperationRows rows={queue.recent}/>:<div className="mt-4"><EmptyPanel title="Chưa ghi nhận lượt hoàn tất trong khoảng này" detail="Thử khoảng thời gian dài hơn nếu cần xem các lượt trước."/></div>}</Card></section>
    <Card><SectionHeading title="Hàng đợi huấn luyện ứng viên" detail="Từ tối đa 100 biên nhận gần nhất của worker Surface. Hoạt động riêng với hàng đợi quản trị; không tự áp dụng model."/>{source?.status==='unavailable'||!source?<div className="mt-4"><EmptyPanel title="Chưa đọc được biên nhận" detail="Agent chưa kết nối."/></div>:source.training_jobs?.length?<ul className="obs-operations">{source.training_jobs.map(row=><li key={row.job_id}><div><strong>{row.phase??'Tác vụ huấn luyện'}</strong><StatusBadge value={row.status.toLowerCase()}/></div><small>Tạo {formatAdminDate(row.created_at)}</small><details><summary>Mã tác vụ</summary><p>{row.job_id}</p></details></li>)}</ul>:<p className="monitor-footnote mt-4">Không có biên nhận đang chờ hoặc đang chạy trong phần đã đọc.</p>}<Link to="/admin/model" className="monitor-link">Mở model và huấn luyện</Link></Card>
  </>;
}

const breakdownLabels:Record<string,string>={responded:'Provider trả về hợp lệ',failed:'Lần gọi thất bại',cancelled:'Hủy / hết hạn toàn yêu cầu',unknown:'Chưa phân loại',timeout:'Hết thời gian chờ',rate_limit:'Giới hạn lượt gọi',provider:'Lỗi provider',candidates:'Ứng viên',selected:'Được chọn',empty:'Rỗng',generated:'Hành động tạo ra',kept:'Qua kiểm tra kỹ thuật',rejected:'Không qua kiểm tra kỹ thuật',accepted:'Được tiếp nhận'};
export function AITelemetry({dashboard,charts}:{dashboard:AdminDashboard;charts:ReactNode}) {
  const s=dashboard.summary, breakdowns=dashboard.breakdowns??{};
  const emptyRate=s.rag_queries!=null&&s.rag_queries>0&&s.rag_empty!=null?100*s.rag_empty/s.rag_queries:null;
  return <>
    <section className="obs-queue-summary"><MetricTile label="Lần gọi Gemini" value={number(s.provider_attempts,1)} note="Gồm các lần thử lại; khác số câu hỏi."/><MetricTile label="Lỗi gọi provider" value={number(s.provider_errors,1)} tone={(s.provider_errors??0)>0?'warning':'default'}/><MetricTile label="Lần bị hủy / hết hạn" value={number(s.provider_cancelled,1)}/><MetricTile label="Truy xuất RAG rỗng" value={emptyRate==null?'—':`${number(emptyRate,1)}%`} note={`${number(s.rag_empty,1)} / ${number(s.rag_queries,1)} lượt đã đo.`}/></section>
    <AdminNotice title="Số liệu vận hành theo khoảng đang chọn">Counter được thu từ các lượt xử lý thực; chưa có mẫu thì để trống. RAG rỗng, số ứng viên hoặc hành động qua kiểm tra kỹ thuật không phải điểm đúng của lời khuyên.</AdminNotice>
    {charts}
    <section className="obs-breakdowns">{([{key:'provider_attempts',title:'Kết quả từng lần gọi Gemini'},{key:'provider_errors',title:'Lỗi provider theo nguyên nhân'},{key:'rag_empty_reasons',title:'Nguyên nhân RAG rỗng'},{key:'actions',title:'Kiểm tra hành động'},{key:'admission',title:'Tiếp nhận yêu cầu'},{key:'weather_context',title:'Weather dùng trong hỏi đáp'}]).map(group=><Card key={group.key}><SectionHeading title={group.title}/>{!breakdowns[group.key]?.length?<div className="mt-4"><EmptyPanel title="Chưa có mẫu đo" detail="Nhóm số liệu này sẽ xuất hiện khi phát sinh lượt xử lý tương ứng."/></div>:<dl className="obs-breakdown-list">{breakdowns[group.key].map((row,index)=><div key={index}><dt>{Object.values(row.labels).map(label=>breakdownLabels[label]??label).join(' · ')}</dt><dd>{number(row.value,1)}</dd></div>)}</dl>}</Card>)}</section>
  </>;
}
