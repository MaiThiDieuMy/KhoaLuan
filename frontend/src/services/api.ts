import type { AdminAgronomyInventory, AdminDashboard, AdminLogs, AdminMonitoring, AdminOperation, AdminOperationType, AdminOverview, AdminRag, AdminRagV2, AdminSession, AdminTrace, AdminUser, AdminUserList, AdminWeather, ChatRequest, ChatResponse, ConversationDetail, ConversationSummary, CuratedReviewInventory, CustomerExperience, DashboardWindow, DocumentRecord, LocationSearchResponse, UserProfile, UserProfileUpdate, UserRegistration, WeatherContext, WeatherOverview } from "../types";
import type { WeatherLearning, WeatherTrainingJob, WeatherTrainingPlan } from "../types";

import type { HourlyWeatherContext } from "../types";
const baseUrl = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000/api";

function adminHeaders(adminKey?: string): Record<string, string> {
  return adminKey ? { "X-Admin-Key": adminKey } : {};
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${baseUrl}${path}`, { credentials: "include", ...init });
  } catch (failure) {
    if (init?.signal?.aborted) throw failure;
    throw new Error("Không thể kết nối với hệ thống. Vui lòng kiểm tra mạng và thử lại.");
  }
  if (!response.ok) {
    let detail = "";
    try { const body = await response.json() as { detail?: unknown }; if (typeof body.detail === "string") detail = body.detail; } catch { /* response may be an empty proxy error */ }
    if (response.status === 401 && path === "/admin/auth/login") throw new Error("Tên đăng nhập hoặc mật khẩu quản trị không đúng.");
    if (response.status === 401 && path === "/account/login") throw new Error("Email hoặc mật khẩu không đúng, hoặc tài khoản đã bị khóa.");
    if (response.status === 401) throw new Error("Phiên đăng nhập không hợp lệ hoặc đã hết hạn. Vui lòng đăng nhập lại.");
    if (response.status === 502) throw new Error("Cổng kết nối không nhận được phản hồi từ backend. Vui lòng thử lại sau.");
    if (response.status === 503) throw new Error("Dịch vụ đang khởi động hoặc tạm thời chưa sẵn sàng. Vui lòng thử lại sau.");
    if (response.status === 504) throw new Error("Yêu cầu xử lý quá thời gian chờ. Vui lòng thử lại với câu hỏi ngắn hơn hoặc sau ít phút.");
    if (response.status >= 500) throw new Error("Backend gặp lỗi khi xử lý yêu cầu. Vui lòng thử lại sau.");
    if (response.status === 401 || response.status === 403) throw new Error("Bạn không có quyền thực hiện thao tác này.");
    if (response.status === 404) throw new Error("Không tìm thấy thông tin cần xem.");
    if (response.status === 409) throw new Error(detail || "Thông tin này đã tồn tại hoặc đang được xử lý.");
    if (response.status === 422) throw new Error(detail || "Vui lòng kiểm tra lại thông tin đã nhập.");
    if (response.status === 429) throw new Error("Bạn thao tác quá nhanh. Vui lòng thử lại sau ít phút.");
    throw new Error("Hệ thống đang tạm thời bận. Vui lòng thử lại sau.");
  }
  return response.json() as Promise<T>;
}

export const api = {
  weatherHourly: (latitude: number, longitude: number, hours: number, signal?: AbortSignal) => request<HourlyWeatherContext>(`/weather/hourly?${new URLSearchParams({ latitude: String(latitude), longitude: String(longitude), hours: String(hours) })}`, { signal }),
  forecastSource: () => request<{ default_mode: "ai_experimental" | "ai_era5" | "external_reference"; advice_default_mode?: "open_meteo" | "ai_experimental" | "ai_era5" | "external_reference"; no_external_fallback: boolean }>("/weather/source"),
  downloadAdvisoryDocument: async (traceId: string): Promise<{ blob: Blob; filename: string }> => {
    let response: Response;
    try {
      response = await fetch(`${baseUrl}/advisories/${encodeURIComponent(traceId)}/document.pdf`, { credentials: "include" });
    } catch {
      throw new Error("Không thể kết nối để tải phiếu tư vấn. Vui lòng thử lại.");
    }
    if (!response.ok) {
      if (response.status === 401) throw new Error("Vui lòng đăng nhập lại để tải phiếu tư vấn.");
      if (response.status === 404 || response.status === 403) throw new Error("Không tìm thấy phiếu tư vấn trong tài khoản của bạn.");
      if (response.status === 409) throw new Error("Kết quả này chưa có bản lưu để xuất phiếu. Hãy gửi lại câu hỏi.");
      throw new Error("Chưa thể tải phiếu tư vấn. Vui lòng thử lại sau.");
    }
    if (!response.headers.get("content-type")?.includes("application/pdf")) throw new Error("Hệ thống chưa trả về phiếu PDF hợp lệ. Vui lòng thử lại.");
    const disposition = response.headers.get("content-disposition") ?? "";
    const encodedName = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
    const plainName = disposition.match(/filename="([^"]+)"/i)?.[1];
    let filename = plainName ?? `phieu-tu-van-${traceId.slice(0, 8)}.pdf`;
    if (encodedName) { try { filename = decodeURIComponent(encodedName); } catch { /* use the safe fallback filename */ } }
    filename = filename.replace(/[\\/:*?"<>|\r\n]/g, "-");
    return { blob: await response.blob(), filename };
  },
  userRegister: (payload: UserRegistration) => request<UserProfile>("/account/register", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) }),
  userLogin: (email: string, password: string) => request<UserProfile>("/account/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password }) }),
  userMe: () => request<UserProfile>("/account/me"),
  userUpdateProfile: (payload: UserProfileUpdate) => request<UserProfile>("/account/me", { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) }),
  userLogout: () => request<{ status: string }>("/account/logout", { method: "POST" }),
  adminLogin: (username: string, password: string) => request<AdminSession>("/admin/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username, password }) }),
  adminMe: () => request<AdminSession>("/admin/auth/me"),
  adminLogout: () => request<void>("/admin/auth/logout", { method: "POST" }),
  adminUsers: (q: string, offset: number) => request<AdminUserList>(`/admin/users?q=${encodeURIComponent(q)}&limit=25&offset=${offset}`),
  adminUser: (userId: string) => request<AdminUser>(`/admin/users/${encodeURIComponent(userId)}`),
  customerExperience: (userId?: string) => request<CustomerExperience>(`/admin/customer-experience${userId ? `?user_id=${encodeURIComponent(userId)}` : ""}`),
  adminSetUserEnabled: (userId: string, enabled: boolean) => request<AdminUser>(`/admin/users/${encodeURIComponent(userId)}/status`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ enabled }) }),
  health: () => request<{ status: string }>("/health"),
  weather: (latitude: number, longitude: number, start: string, end: string) =>
    request<WeatherContext>(`/weather?latitude=${encodeURIComponent(latitude)}&longitude=${encodeURIComponent(longitude)}&start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`),
  weatherOverview: (latitude: number, longitude: number, start: string, end: string, hours: number) =>
    request<WeatherOverview>(`/weather/overview?latitude=${encodeURIComponent(latitude)}&longitude=${encodeURIComponent(longitude)}&start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}&hours=${encodeURIComponent(hours)}`),
  locationSearch: (query: string) => request<LocationSearchResponse>(`/locations/search?q=${encodeURIComponent(query)}`),
  chat: (payload: ChatRequest, actorMode?: "admin", signal?: AbortSignal) => request<ChatResponse>("/chat", { method: "POST", signal, headers: { "Content-Type": "application/json", ...(actorMode === "admin" ? { "X-Actor-Role": "admin" } : {}) }, body: JSON.stringify(payload) }),
  documents: () => request<{ items: DocumentRecord[]; total: number }>("/documents"),
  document: (id: string) => request<DocumentRecord>(`/documents/${id}`),
  conversations: () => request<ConversationSummary[]>("/conversations"),
  conversation: (id: string) => request<ConversationDetail>(`/conversations/${id}`),
  uploadForecast: (form: FormData, adminKey?: string) => request<{ job_id: string; status: string; message: string }>("/forecasts/import", { method: "POST", headers: adminHeaders(adminKey), body: form }),
  uploadDocument: (form: FormData, adminKey?: string) => request<{ document_id: string; status: string; message: string }>("/documents", { method: "POST", headers: adminHeaders(adminKey), body: form }),
  adminOverview: (adminKey?: string) => request<AdminOverview>("/admin/overview", { headers: adminHeaders(adminKey) }),
  adminWeather: (adminKey?: string) => request<AdminWeather>("/admin/weather", { headers: adminHeaders(adminKey) }),
  weatherLearning: () => request<WeatherLearning>("/admin/weather/learning"),
  weatherTrainingPreview: (startDay: string, endDay: string) => request<WeatherTrainingPlan>(`/admin/weather/training/preview?start_day=${encodeURIComponent(startDay)}&end_day=${encodeURIComponent(endDay)}`),
  startWeatherTraining: (mode: "fine_tune" | "retrain", selection: { start_day: string; end_day: string; selection_id: string }) => request<WeatherTrainingJob>("/admin/weather/training", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mode, confirm: true, ...selection }) }),
  adminRag: (adminKey?: string) => request<AdminRag>("/admin/rag", { headers: adminHeaders(adminKey) }),
  adminRagV2: (adminKey?: string) => request<AdminRagV2>("/admin/rag-v2", { headers: adminHeaders(adminKey) }),
  curatedReview: () => request<CuratedReviewInventory>("/admin/rag-v2/curated-review"),
  reviewCuratedSource: (id: string, payload: { decision: "RIGHTS_VERIFIED" | "NEEDS_REVIEW" | "RESTRICTED"; reason: string; proof_reference?: string; snapshot_allowed: boolean; quote_allowed: boolean; embedding_allowed: boolean; excerpt_publication_allowed: boolean }) => request<{ operation_id: string; decision: string }>(`/admin/rag-v2/curated-review/sources/${encodeURIComponent(id)}/rights`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) }),
  reviewCuratedFact: (id: string, payload: { decision: "ACCEPT_FOR_PROJECT" | "NEEDS_REVIEW" | "REJECT_FOR_PROJECT"; reason: string; applicability: string }) => request<{ operation_id: string; decision: string }>(`/admin/rag-v2/curated-review/facts/${encodeURIComponent(id)}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) }),
  adminAgronomy: (adminKey?: string) => request<AdminAgronomyInventory>("/admin/rag-v2/agronomy", { headers: adminHeaders(adminKey) }),
  reviewAgronomyBatch: (payload: { items: { kind: "evidence" | "facts" | "stages" | "requirements" | "practices"; record_id: string; decision: "APPROVED" | "PUBLISHED" | "REJECTED" }[]; reason: string; applicability: string }) => request<{ operation_id: string; reviewer: string; timestamp: string; items: { kind: string; record_id: string; review_status: string }[] }>("/admin/rag-v2/agronomy/review-batch", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) }),
  createAgronomyDraft: (kind: "stages" | "requirements" | "practices", payload: Record<string, unknown>) => request<{ record_id: string; review_status: string }>(`/admin/rag-v2/agronomy/${kind}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) }),
  reviewAgronomyDraft: (kind: "stages" | "requirements" | "practices", id: string, status: "PUBLISHED" | "REJECTED", note: string) => request<{ record_id: string; review_status: string }>(`/admin/rag-v2/agronomy/${kind}/${encodeURIComponent(id)}/review`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status, note }) }),
  reviewRagV2Evidence: (id: string, status: "APPROVED" | "REJECTED") => request<{ evidence_id: string; review_status: string }>(`/admin/rag-v2/evidence/${encodeURIComponent(id)}/review`, { method: "POST", headers: { "Content-Type": "application/json", "X-Admin-Actor": "web-admin" }, body: JSON.stringify({ status }) }),
  createRagV2Fact: (evidenceId: string, release_id: string, fact_type = "evidence_statement", fact_payload: Record<string, unknown> = {}) => request<{ fact_id: string; review_status: string }>(`/admin/rag-v2/evidence/${encodeURIComponent(evidenceId)}/facts`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ release_id, fact_type, fact_payload }) }),
  reviewRagV2Facts: (fact_ids: string[], status: "APPROVED" | "REJECTED") => request<{ fact_ids: string[]; review_status: string }>("/admin/rag-v2/facts/review-batch", { method: "POST", headers: { "Content-Type": "application/json", "X-Admin-Actor": "web-admin" }, body: JSON.stringify({ fact_ids, status }) }),
  publishRagV2Fact: (id: string, release_id: string) => request<{ fact_id: string; review_status: string }>(`/admin/rag-v2/facts/${encodeURIComponent(id)}/publish`, { method: "POST", headers: { "Content-Type": "application/json", "X-Admin-Actor": "web-admin" }, body: JSON.stringify({ release_id }) }),
  adminMonitoring: (adminKey?: string) => request<AdminMonitoring>("/admin/monitoring", { headers: adminHeaders(adminKey) }),
  adminDashboard: (window: DashboardWindow, force = false) => request<AdminDashboard>(`/admin/dashboard?window=${window}${force ? "&refresh=true" : ""}`),
  adminLogs: (options: { window: DashboardWindow; service?: string; level?: "all" | "error"; traceId?: string; beforeNs?: string }) => {
    const params = new URLSearchParams({ window: options.window, level: options.level ?? "all" });
    if (options.service) params.set("service", options.service);
    if (options.traceId) params.set("trace_id", options.traceId);
    if (options.beforeNs) params.set("before_ns", options.beforeNs);
    return request<AdminLogs>(`/admin/logs?${params.toString()}`);
  },
  adminOperations: (adminKey?: string) => request<AdminOperation[]>("/admin/operations", { headers: adminHeaders(adminKey) }),
  adminTraces: (adminKey?: string, traceId?: string, runId?: string, includeDebug = false) => request<AdminTrace[]>(`/admin/traces?${traceId ? `trace_id=${encodeURIComponent(traceId)}&` : ""}${runId ? `run_id=${encodeURIComponent(runId)}&` : ""}${includeDebug ? "include_debug=true" : ""}`, { headers: adminHeaders(adminKey) }),
  adminOperation: (id: string, adminKey?: string) => request<AdminOperation>(`/admin/operations/${id}`, { headers: adminHeaders(adminKey) }),
  createAdminOperation: (operation_type: AdminOperationType, adminKey: string | undefined, payload: Record<string, unknown> = {}, confirm = false) => request<AdminOperation>("/admin/operations", { method: "POST", headers: { "Content-Type": "application/json", ...adminHeaders(adminKey), "X-Admin-Actor": "web-admin" }, body: JSON.stringify({ operation_type, payload, confirm }) }),
};
