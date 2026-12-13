import { useEffect, useRef, useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw, X } from "lucide-react";
import { Link, useOutletContext, useSearchParams } from "react-router-dom";

import { LocationPicker, type SelectedLocation } from "../components/location-picker";
import { WeatherIntelligenceDashboard } from "../components/weather-intelligence-dashboard";
import { Button } from "../components/ui/button";
import { useFarm, defaultGardenLocation } from "../hooks/farm-context";
import { ErrorState } from "../components/status";
import type { DashboardRange } from "../lib/weather-dashboard";
import { api } from "../services/api";
import type { CropId, WeatherOverview } from "../types";


const rangeDays: Record<DashboardRange, number> = { "3d": 3, "7d": 7, "15d": 15 };
const defaultBinhDinhLocation = defaultGardenLocation;

const emptyOverview: WeatherOverview = {
  mos: { status: "missing", coverage: "none", limitations: ["Đang chờ dữ liệu Weather cho điểm đang xem."], values: [] },
  hourly: {
    status: "missing", provider: "open_meteo", provider_url: "https://open-meteo.com/", attribution: "Weather data by Open-Meteo.com",
    requested_latitude: defaultBinhDinhLocation.latitude, requested_longitude: defaultBinhDinhLocation.longitude,
    timezone: "Asia/Ho_Chi_Minh", hours_requested: 72, cache_status: "miss", points: [], insights: [], missing_variables: [], limitations: ["Đang chờ forecast giờ."],
  },
  resolution: {
    status: "unavailable", strategy: "hourly_near_term_mos_medium_term", segments: [], overlap_comparisons: [],
    limitations: ["Đang chờ dữ liệu để xác định độ phân giải theo horizon."],
  },
  limitations: ["Trang giữ bố cục khi nguồn Weather đang tải hoặc chưa sẵn sàng."],
};


function vietnamDateInput(date: Date): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Ho_Chi_Minh", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).formatToParts(date);
  const part = (type: string) => parts.find((item) => item.type === type)?.value ?? "00";
  return `${part("year")}-${part("month")}-${part("day")}T${part("hour")}:${part("minute")}`;
}


function vietnamInputToUtc(value: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(value);
  if (!match) throw new Error("Thời gian phải theo định dạng ngày và giờ.");
  const [, year, month, day, hour, minute] = match;
  return new Date(Date.UTC(Number(year), Number(month) - 1, Number(day), Number(hour) - 7, Number(minute))).toISOString();
}


function finishForRange(start: string, range: DashboardRange): string {
  return vietnamDateInput(new Date(new Date(vietnamInputToUtc(start)).getTime() + rangeDays[range] * 86400000));
}


function hoursForRange(range: DashboardRange): number {
  return range === "3d" ? 72 : 168;
}


export function WeatherPage({ mode = "user" }: { mode?: "user" | "admin" }) {
  const locationPickerRequest = useOutletContext<{ locationPickerRequest: number } | undefined>()?.locationPickerRequest ?? 0;
  const initialStart = vietnamDateInput(new Date());
  const [searchParams] = useSearchParams();
  const selectedUserId = mode === "admin" ? searchParams.get("user_id") : null;
  const profile = useQuery({ queryKey: ["user-me"], queryFn: api.userMe, enabled: mode === "user", retry: false });
  const selectedUser = useQuery({ queryKey: ["admin-user", selectedUserId], queryFn: () => api.adminUser(selectedUserId!), enabled: mode === "admin" && Boolean(selectedUserId), retry: false });
  const hasSelectedGarden = selectedUser.data?.location_label != null && selectedUser.data.latitude != null && selectedUser.data.longitude != null;
  const queryClient = useQueryClient();
  const farm = useFarm();
  const [adminLocation, setAdminLocation] = useState<SelectedLocation>(defaultBinhDinhLocation);
  const location = mode === "admin" ? adminLocation : farm.location;
  const setLocation = mode === "admin" ? setAdminLocation : farm.setLocation;
  const [range, setRange] = useState<DashboardRange>("3d");
  const [start, setStart] = useState(initialStart);
  const [finish, setFinish] = useState(finishForRange(initialStart, "3d"));
  const { crop, setCrop, cropAge, setCropAge } = farm;
  const [growthStage, setGrowthStage] = useState("");
  const [weather, setWeather] = useState<WeatherOverview>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [draftLocation, setDraftLocation] = useState<SelectedLocation>();
  const [locationError, setLocationError] = useState("");
  const [savingLocation, setSavingLocation] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const loadedContext = useRef<string | null>(null);
  const overviewRequestId = useRef(0);

  const openLocationSettings = () => { setDraftLocation(undefined); setLocationError(""); setSettingsOpen(true); };
  useEffect(() => {
    if (settingsOpen && !dialog.current?.open) dialog.current?.showModal();
    if (!settingsOpen && dialog.current?.open) dialog.current.close();
  }, [settingsOpen]);
  useEffect(() => { if (locationPickerRequest > 0) openLocationSettings(); }, [locationPickerRequest]);

  const loadOverview = async (nextLocation: SelectedLocation, nextStart: string, nextFinish: string, nextRange: DashboardRange) => {
    const requestId = ++overviewRequestId.current;
    setLoading(true);
    setError("");
    try {
      const startIso = vietnamInputToUtc(nextStart);
      const finishIso = vietnamInputToUtc(nextFinish);
      if (new Date(finishIso) <= new Date(startIso)) throw new Error("Thời điểm kết thúc phải sau thời điểm bắt đầu.");
      const response = await api.weatherOverview(nextLocation.latitude, nextLocation.longitude, startIso, finishIso, hoursForRange(nextRange));
      if (requestId === overviewRequestId.current) setWeather(response);
      return requestId === overviewRequestId.current;
    } catch (reason) {
      if (requestId === overviewRequestId.current) setError(reason instanceof Error ? reason.message : "Không thể tải dữ liệu Weather.");
      return false;
    } finally {
      if (requestId === overviewRequestId.current) setLoading(false);
    }
  };

  useEffect(() => {
    const contextKey = mode === "admin" ? `admin:${selectedUserId ?? "default"}` : "user";
    if (loadedContext.current === contextKey || (mode === "user" && profile.isLoading) || (mode === "admin" && selectedUserId && !selectedUser.data)) return;
    const savedLocation = mode === "admin"
      ? selectedUser.data?.location_label != null && selectedUser.data.latitude != null && selectedUser.data.longitude != null
        ? { label: selectedUser.data.location_label, latitude: selectedUser.data.latitude, longitude: selectedUser.data.longitude }
        : defaultBinhDinhLocation
      : profile.data?.location ?? defaultBinhDinhLocation;
    loadedContext.current = contextKey;
    setLocation(savedLocation);
    void loadOverview(savedLocation, initialStart, finishForRange(initialStart, "3d"), "3d");
  }, [mode, selectedUserId, selectedUser.data, profile.isLoading, profile.data]);

  const refresh = () => { void loadOverview(location, start, finish, range); };
  const selectRange = (nextRange: DashboardRange) => {
    const nextFinish = finishForRange(start, nextRange);
    setRange(nextRange);
    setFinish(nextFinish);
    void loadOverview(location, start, nextFinish, nextRange);
  };
  const selectCrop = (nextCrop: CropId) => {
    setCrop(nextCrop);
    setGrowthStage("");
  };
  const selectCropAge = (nextAge: string) => {
    if (/^\d*$/.test(nextAge)) setCropAge(nextAge);
  };
  const applySettings = async (event: FormEvent) => {
    event.preventDefault();
    if (!draftLocation) { setLocationError("Hãy chọn một vị trí trước khi lưu."); return; }
    setSavingLocation(true); setLocationError("");
    try {
      if (mode === "user") {
        const updated = await api.userUpdateProfile({ location: draftLocation });
        queryClient.setQueryData(["user-me"], updated);
      }
      setLocation(draftLocation); setWeather(undefined); setSettingsOpen(false);
      void loadOverview(draftLocation, start, finish, range);
    } catch (reason) { setLocationError(reason instanceof Error ? reason.message : "Không thể lưu vị trí."); }
    finally { setSavingLocation(false); }
  };

  if (mode === "admin" && selectedUserId && !selectedUser.data) {
    return <div className="space-y-4"><Link to="/admin/users" className="text-sm font-semibold text-emerald-800 underline underline-offset-2">Quay lại danh sách người dùng</Link>{selectedUser.error ? <ErrorState message="Không đọc được tài khoản đã chọn." /> : <p role="status" className="text-sm text-[#607369]">Đang tải vị trí khu vườn…</p>}</div>;
  }

  return <div className="space-y-5">
    {mode === "admin" && <div className="rounded-2xl border border-[#cfe0cc] bg-[#eef6eb] px-4 py-3 text-sm text-[#244d38] sm:flex sm:items-center sm:justify-between sm:gap-4">
      <div><p className="font-semibold">Trang người dùng trong khu quản trị</p><p className="mt-1 leading-5">{selectedUserId ? hasSelectedGarden ? `Đang xem vị trí đã lưu của ${selectedUser.data!.full_name} (${selectedUser.data!.email}).` : `Tài khoản ${selectedUser.data!.full_name} chưa lưu vị trí; đang dùng điểm dự báo mặc định Bình Định.` : "Đang xem vị trí dự báo mặc định. Chọn một tài khoản để xem theo vườn đã lưu."} Dự báo dùng cùng giao diện và API với trang người dùng; câu hỏi trợ lý được gửi bằng phiên admin.</p></div>
      <Link to={selectedUserId ? `/admin/customer-experience?user_id=${encodeURIComponent(selectedUserId)}` : "/admin/users"} className="mt-2 inline-flex shrink-0 font-semibold text-emerald-800 underline underline-offset-2 sm:mt-0">{selectedUserId ? "Xem sự cố tài khoản" : "Chọn tài khoản"}</Link>
    </div>}
    <div className="flex justify-end"><Button variant="outline" size="sm" disabled={loading} onClick={refresh}><RefreshCw size={16} className={loading ? "animate-spin motion-reduce:animate-none" : ""} />Làm mới dự báo</Button></div>
    <dialog ref={dialog} className="location-dialog" aria-labelledby="location-dialog-title" onCancel={() => setSettingsOpen(false)} onClose={() => setSettingsOpen(false)}>
      <div className="flex items-start justify-between gap-3"><h2 id="location-dialog-title" className="text-lg font-bold">Đổi vị trí khu vườn</h2><button type="button" onClick={() => setSettingsOpen(false)} aria-label="Đóng chỉnh vị trí" className="grid size-11 shrink-0 place-items-center rounded-lg hover:bg-emerald-50"><X size={20} /></button></div>
      <form onSubmit={applySettings} className="mt-4 space-y-4"><LocationPicker autoFocusSearch value={draftLocation} onChange={setDraftLocation} />
        {locationError && <p role="alert" className="text-sm text-rose-800">{locationError}</p>}
        <Button type="submit" className="min-h-11 w-full" disabled={savingLocation}>{savingLocation ? "Đang lưu…" : mode === "admin" ? "Áp dụng vị trí xem thử" : "Lưu vị trí"}</Button>
      </form>
    </dialog>

    {error && <ErrorState message={error} />}
    {loading && <p className="motion-loading rounded-xl bg-emerald-50 px-4 py-3 text-sm font-medium text-emerald-900" role="status">Đang cập nhật forecast cho khu vườn…</p>}
    <WeatherIntelligenceDashboard overview={weather ?? emptyOverview} location={location} crop={crop} cropAge={cropAge === "" ? undefined : Number(cropAge)} growthStage={growthStage} onCropChange={selectCrop} onCropAgeChange={selectCropAge} onEditLocation={openLocationSettings} range={range} onRangeChange={selectRange} actorMode={mode === "admin" ? "admin" : undefined} />
  </div>;
}
