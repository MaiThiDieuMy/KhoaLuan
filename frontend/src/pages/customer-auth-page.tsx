import { useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { CalendarDays, CloudSun, MapPin, ShieldCheck } from "lucide-react";

import { AuthShell } from "../components/auth-shell";
import { LocationPicker, type SelectedLocation } from "../components/location-picker";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { api } from "../services/api";


type Mode = "login" | "register";

export function CustomerAuthPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const [mode, setMode] = useState<Mode>(() => searchParams.get("mode") === "register" ? "register" : "login");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [location, setLocation] = useState<SelectedLocation>();
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    if (mode === "register" && password !== confirmPassword) {
      setError("Mật khẩu nhập lại chưa khớp.");
      return;
    }
    setSubmitting(true);
    try {
      if (mode === "login") {
        const profile = await api.userLogin(email, password);
        queryClient.setQueryData(["user-me"], profile);
      } else {
        const profile = await api.userRegister({
          full_name: fullName,
          email,
          password,
          location: location ? { label: location.label, latitude: location.latitude, longitude: location.longitude } : undefined,
        });
        queryClient.setQueryData(["user-me"], profile);
      }
      navigate("/weather", { replace: true });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Không thể hoàn tất đăng nhập.");
    } finally {
      setSubmitting(false);
    }
  };

  const changeMode = (next: Mode) => {
    setMode(next);
    setError("");
  };

  return <AuthShell
    eyebrow="Bản tin theo khu vườn"
    title="Bắt đầu từ vị trí của bạn."
    description="Lưu một vị trí để mỗi lần trở lại, Nông trại mở đúng bản tin thời tiết của khu vườn thay vì một con số chung chung."
    features={[
      { icon: MapPin, title: "Chọn vị trí", detail: "Dùng GPS hoặc tìm địa chỉ" },
      { icon: CloudSun, title: "Xem dự báo", detail: "Theo đúng vùng đang canh tác" },
      { icon: CalendarDays, title: "Theo dõi mỗi ngày", detail: "Vị trí luôn có thể cập nhật" },
    ]}
    note="Nếu chưa chọn vị trí, hệ thống dùng điểm dự báo mặc định tại Bình Định và ghi rõ nguồn."
    topAction={<Link to="/admin/login" className="auth-context-link"><ShieldCheck size={15} />Khu quản trị</Link>}
  >
    <div className="auth-tabs" role="tablist" aria-label="Chọn hình thức xác thực">
      <button type="button" role="tab" aria-selected={mode === "login"} onClick={() => changeMode("login")}>Đăng nhập</button>
      <button type="button" role="tab" aria-selected={mode === "register"} onClick={() => changeMode("register")}>Tạo tài khoản</button>
    </div>

    <div className="auth-form-heading">
      <p className="auth-eyebrow">{mode === "login" ? "Chào mừng bạn trở lại" : "Thiết lập nhanh"}</p>
      <h2 className="display-type">{mode === "login" ? "Vào khu vườn của bạn" : "Tạo hồ sơ khu vườn"}</h2>
      <p>{mode === "login" ? "Tiếp tục với vị trí và bối cảnh canh tác đã lưu." : "Tạo tài khoản, sau đó chọn vị trí hiện tại để nhận bản tin phù hợp."}</p>
    </div>

    <form onSubmit={submit} className="auth-form">
      {mode === "register" && <label className="auth-field">Họ và tên
        <Input required value={fullName} onChange={(event) => setFullName(event.target.value)} autoComplete="name" />
      </label>}
      <label className="auth-field">Email
        <Input required type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="email" />
      </label>
      <label className="auth-field">Mật khẩu
        <Input required type="password" minLength={mode === "register" ? 8 : undefined} value={password} onChange={(event) => setPassword(event.target.value)} autoComplete={mode === "login" ? "current-password" : "new-password"} />
      </label>
      {mode === "register" && <>
        <label className="auth-field">Nhập lại mật khẩu
          <Input required type="password" minLength={8} value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} autoComplete="new-password" />
        </label>
        <div className="auth-location-block"><LocationPicker value={location} onChange={setLocation} variant="onboarding" heading="Vị trí hiện tại của bạn" description="Dùng vị trí hiện tại để bản tin mở đúng khu vực bạn đang canh tác." currentActionLabel="Dùng vị trí hiện tại của tôi" searchPlaceholder="Nhập xã, phường, huyện hoặc tỉnh" /></div>
      </>}
      {error && <p role="alert" className="auth-error">{error}</p>}
      <Button type="submit" disabled={submitting} className="w-full py-3.5">
        {submitting ? "Đang xử lý…" : mode === "login" ? "Đăng nhập" : "Hoàn tất và xem thời tiết"}
      </Button>
    </form>
  </AuthShell>;
}
