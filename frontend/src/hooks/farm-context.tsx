import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { SelectedLocation } from "../components/location-picker";
import type { ChatRequest, ChatResponse, CropId } from "../types";
import { api } from "../services/api";
import type { WeatherSelection } from "../lib/weather-selection";

export const defaultGardenLocation: SelectedLocation = { label: "Vị trí mặc định · lưới dự báo Bình Định 14,00°N / 109,00°E", latitude: 14, longitude: 109 };
export const cropNames: Record<CropId, string> = { cai_xanh: "Cải xanh", ngo: "Ngò rí", cai_cuc: "Cải cúc", rau_muong: "Rau muống", xa_lach: "Xà lách" };
type Turn = { question: string; context: ChatRequest; response: ChatResponse };
type Conversation = { id?: string; turns: Turn[]; draft: string; pending: boolean; pendingQuestion?: string; error: string };
const emptyConversation = (): Conversation => ({ turns: [], draft: "", pending: false, error: "" });

function useFarmState() {
  const cache = useQueryClient();
  const profile = useQuery({ queryKey: ["user-me"], queryFn: api.userMe, enabled: false });
  const [crop, setCrop] = useState<CropId>("ngo");
  const [cropAge, setCropAge] = useState("15");
  const [location, setLocation] = useState<SelectedLocation>(defaultGardenLocation);
  const [selectedDate, setSelectedDate] = useState<string>();
  const [selectedTime, setSelectedTime] = useState<string>();
  const [weatherSelection, setWeatherSelection] = useState<WeatherSelection>();
  const [chats, setChats] = useState<Record<string, Conversation>>({ user: emptyConversation(), admin: emptyConversation() });
  const live = useRef(chats); live.current = chats;
  const requests = useRef<Record<string, AbortController>>({});
  const account = useRef<string>();
  const patch = (key: string, update: Partial<Conversation>) => setChats(prev => ({ ...prev, [key]: { ...prev[key], ...update } }));
  useEffect(() => {
    if (account.current !== profile.data?.user_id) {
      Object.values(requests.current).forEach(controller => controller.abort());
      requests.current = {};
      setChats({ user: emptyConversation(), admin: emptyConversation() });
      setCrop("ngo"); setCropAge("15"); setSelectedDate(undefined); setSelectedTime(undefined);
      setWeatherSelection(undefined);
      account.current = profile.data?.user_id;
    }
    setLocation(profile.data?.location ?? defaultGardenLocation);
    setWeatherSelection(undefined);
  }, [profile.data?.user_id, profile.data?.location?.latitude, profile.data?.location?.longitude, profile.data?.location?.label]);
  useEffect(() => () => Object.values(requests.current).forEach(controller => controller.abort()), []);
  const send = async (payload: ChatRequest, actorMode?: "admin") => {
    const key = actorMode ?? "user";
    if (requests.current[key]) return false;
    const controller = new AbortController(); requests.current[key] = controller;
    // Resolve the server's development source before sending; a failed lookup
    // must not silently submit an external-provider question instead.
    let weatherMode = payload.weather_mode;
    if (!weatherMode && !actorMode) {
      try { const source = await api.forecastSource(); const mode = source.advice_default_mode ?? source.default_mode; weatherMode = mode === "external_reference" ? "current" : mode; }
      catch { delete requests.current[key]; patch(key, { error: "Chưa xác định được nguồn Weather; chưa gửi câu hỏi." }); return false; }
    }
    const request: ChatRequest = { ...payload, weather_mode: weatherMode, conversation_id: live.current[key].id, rag_version: "v2", advisory_usage_mode: "reference" };
    patch(key, { pending: true, pendingQuestion: request.question, error: "" });
    const timer = window.setTimeout(() => controller.abort(), 120_000);
    try {
      const response = await api.chat(request, actorMode, controller.signal);
      if (controller.signal.aborted || requests.current[key] !== controller) return false;
      setChats(prev => ({ ...prev, [key]: { ...prev[key], id: response.conversation_id || prev[key].id,
        turns: [...prev[key].turns, { question: request.question, context: request, response }],
        draft: prev[key].draft.trim() === request.question ? "" : prev[key].draft } }));
      void cache.invalidateQueries({ queryKey: ["conversations"] });
      return true;
    } catch (failure) {
      if (requests.current[key] === controller) patch(key, { error: controller.signal.aborted
        ? "Chưa nhận được phản hồi trong thời gian chờ. Bạn có thể thử gửi lại; kết quả đã lưu vẫn có trong lịch sử."
        : failure instanceof Error ? failure.message : "Chưa thể nhận câu trả lời. Hãy thử gửi lại." });
      return false;
    } finally {
      window.clearTimeout(timer);
      if (requests.current[key] === controller) { delete requests.current[key]; patch(key, { pending: false, pendingQuestion: undefined }); }
    }
  };
  return { crop, setCrop, cropAge, setCropAge, location, setLocation: (next: SelectedLocation) => { setWeatherSelection(undefined); setLocation(next); }, selectedDate, setSelectedDate, selectedTime, setSelectedTime, weatherSelection, setWeatherSelection,
    chats, setDraft: (value: string, actorMode?: "admin") => patch(actorMode ?? "user", { draft: value }), send };
}
const FarmContext = createContext<ReturnType<typeof useFarmState> | null>(null);
export function FarmProvider({ children }: { children: ReactNode }) { return <FarmContext.Provider value={useFarmState()}>{children}</FarmContext.Provider>; }
export function useFarm() { const value = useContext(FarmContext); if (!value) throw new Error("Missing FarmProvider"); return value; }
