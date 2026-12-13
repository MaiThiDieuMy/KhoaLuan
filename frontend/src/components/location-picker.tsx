import { useState } from "react";
import { CheckCircle2, ChevronRight, LocateFixed, MapPin, Search } from "lucide-react";

import { api } from "../services/api";
import type { LocationCandidate } from "../types";
import { ErrorState, EmptyState } from "./status";
import { Button } from "./ui/button";
import { Input } from "./ui/input";

export interface SelectedLocation {
  label: string;
  latitude: number;
  longitude: number;
}

interface LocationPickerProps {
  value?: SelectedLocation;
  onChange: (location?: SelectedLocation) => void;
  autoFocusSearch?: boolean;
  variant?: "standard" | "onboarding";
  heading?: string;
  description?: string;
  currentActionLabel?: string;
  searchPlaceholder?: string;
}

const fromCandidate = (candidate: LocationCandidate): SelectedLocation => ({
  label: candidate.display_name,
  latitude: candidate.latitude,
  longitude: candidate.longitude,
});

export function LocationPicker({
  value,
  onChange,
  autoFocusSearch = false,
  variant = "standard",
  heading = "Vị trí khu vườn",
  description = "Nhập địa chỉ, xã/phường, huyện hoặc tỉnh để xem dự báo cho khu vườn.",
  currentActionLabel = "Dùng vị trí hiện tại",
  searchPlaceholder = "Ví dụ: Nhơn Bình, Quy Nhơn hoặc An Nhơn, Gia Lai",
}: LocationPickerProps) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<LocationCandidate[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [hasSearched, setHasSearched] = useState(false);
  const isOnboarding = variant === "onboarding";

  const search = async () => {
    const valueToSearch = query.trim();
    if (valueToSearch.length < 3) {
      setError("Nhập ít nhất 3 ký tự của địa chỉ, xã, phường hoặc huyện.");
      return;
    }
    setLoading(true); setError(""); setResults([]); setHasSearched(false);
    try {
      const response = await api.locationSearch(valueToSearch);
      setResults(response.items);
      setHasSearched(true);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Không thể tìm vị trí.");
    } finally {
      setLoading(false);
    }
  };

  const useCurrentLocation = () => {
    if (!navigator.geolocation) {
      setError("Trình duyệt này không hỗ trợ vị trí hiện tại.");
      return;
    }
    setLoading(true); setError("");
    navigator.geolocation.getCurrentPosition(
      (position) => {
        onChange({
          label: "Vị trí hiện tại của bạn",
          latitude: position.coords.latitude,
          longitude: position.coords.longitude,
        });
        setResults([]); setHasSearched(false); setLoading(false);
      },
      () => {
        setError("Không lấy được vị trí hiện tại. Hãy cho phép quyền vị trí hoặc tìm bằng địa chỉ.");
        setLoading(false);
      },
      { enableHighAccuracy: false, timeout: 10000, maximumAge: 300000 },
    );
  };

  const choose = (candidate: LocationCandidate) => {
    onChange(fromCandidate(candidate));
    setQuery(candidate.display_name); setResults([]); setHasSearched(false); setError("");
  };

  return <div className="space-y-3 md:col-span-2">
    <div>
      <p className={isOnboarding ? "text-base font-extrabold text-slate-950" : "font-medium"}>{heading}</p>
      <p className="mt-1 text-sm leading-6 text-slate-600">{description}</p>
    </div>
    {value ? <div className={isOnboarding ? "rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-950 shadow-sm" : "rounded-md border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-950"}>
      <div className="flex items-start gap-3">
        <span className="grid size-9 shrink-0 place-items-center rounded-full bg-emerald-700 text-white"><CheckCircle2 size={18} /></span>
        <div className="min-w-0 flex-1">
          <p className="font-bold">{isOnboarding ? "Vị trí đã được chọn" : "Đã chọn vị trí"}</p>
          <p className="mt-1 break-words leading-5">{value.label}</p>
        </div>
      </div>
      <Button type="button" className={isOnboarding ? "mt-4 w-full rounded-xl bg-white text-emerald-800 ring-1 ring-emerald-300 hover:bg-emerald-100" : "mt-3 bg-white text-emerald-800 ring-1 ring-emerald-300 hover:bg-emerald-100"} onClick={() => { onChange(undefined); setQuery(""); }}>Chọn vị trí khác</Button>
    </div> : <>
      {isOnboarding ? <div className="rounded-2xl border border-emerald-100 bg-[#f5fbf7] p-3">
        <button type="button" disabled={loading} onClick={useCurrentLocation} className="location-current-action group flex w-full items-center gap-3 rounded-xl bg-emerald-800 px-4 py-4 text-left text-white shadow-[0_10px_24px_rgba(6,95,70,0.18)] transition hover:bg-emerald-900 disabled:cursor-not-allowed disabled:opacity-70">
          <span className="location-current-icon grid size-10 shrink-0 place-items-center rounded-xl bg-white/15"><LocateFixed size={21} /></span>
          <span className="min-w-0 flex-1"><span className="block font-bold">{loading ? "Đang xác định vị trí…" : currentActionLabel}</span><span className="mt-0.5 block text-xs text-emerald-100">Cho phép trình duyệt lấy vị trí gần đúng của bạn</span></span>
          <ChevronRight size={19} className="shrink-0 transition group-hover:translate-x-0.5" />
        </button>
        <div className="my-4 flex items-center gap-3 text-xs font-medium text-slate-400"><span className="h-px flex-1 bg-emerald-100" />hoặc<span className="h-px flex-1 bg-emerald-100" /></div>
        <div className="flex flex-col gap-2 sm:flex-row">
          <div className="relative min-w-0 flex-1"><Search size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" /><Input aria-label={heading} className="rounded-xl pl-9" value={query} onChange={(event) => { setQuery(event.target.value); setError(""); setHasSearched(false); }} onKeyDown={(event) => { if (event.key === "Enter") { event.preventDefault(); void search(); } }} placeholder={searchPlaceholder} /></div>
          <Button type="button" className="rounded-xl bg-white text-emerald-800 ring-1 ring-emerald-200 hover:bg-emerald-50" disabled={loading} onClick={() => void search()}>{loading ? "Đang tìm…" : "Tìm địa chỉ"}</Button>
        </div>
        <p className="mt-3 flex items-start gap-1.5 text-xs leading-5 text-slate-500"><MapPin size={14} className="mt-0.5 shrink-0 text-emerald-700" />Bạn có thể cập nhật vị trí bất kỳ lúc nào trong trang thời tiết.</p>
      </div> : <div className="flex flex-col gap-2 sm:flex-row">
        <Input aria-label={heading} autoFocus={autoFocusSearch} value={query} onChange={(event) => { setQuery(event.target.value); setError(""); setHasSearched(false); }} onKeyDown={(event) => { if (event.key === "Enter") { event.preventDefault(); void search(); } }} placeholder={searchPlaceholder} />
        <Button type="button" disabled={loading} onClick={() => void search()}>{loading ? "Đang tìm…" : "Tìm vị trí"}</Button>
        <Button type="button" className="bg-slate-700 hover:bg-slate-800" disabled={loading} onClick={useCurrentLocation}>{currentActionLabel}</Button>
      </div>}
      {error && <ErrorState message={error} />}
      {results.length > 0 && <div className="rounded-md border bg-white p-2">
        <p className="px-2 py-1 text-sm text-slate-600">Chọn đúng vị trí:</p>
        <ul>{results.map((candidate) => <li key={`${candidate.latitude}:${candidate.longitude}:${candidate.display_name}`}><button type="button" onClick={() => choose(candidate)} className="w-full rounded px-2 py-2 text-left text-sm hover:bg-emerald-50">{candidate.display_name}</button></li>)}</ul>
        <p className="px-2 pt-2 text-xs text-slate-500">Tìm kiếm © OpenStreetMap contributors</p>
      </div>}
      {!loading && hasSearched && results.length === 0 && !error && <EmptyState title="Chưa có kết quả" detail="Thử thêm xã/phường, huyện hoặc tỉnh vào vị trí." />}
    </>}
  </div>;
}
