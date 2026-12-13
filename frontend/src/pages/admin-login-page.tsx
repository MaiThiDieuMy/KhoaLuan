import { useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { Activity, Database, LockKeyhole, ShieldCheck } from "lucide-react";

import { AuthShell } from "../components/auth-shell";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { api } from "../services/api";


export function AdminLoginPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setSubmitting(true);
    setError("");
    try {
      const session = await api.adminLogin(username, password);
      queryClient.setQueryData(["admin-me"], session);
      navigate("/admin", { replace: true });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Không thể đăng nhập quản trị.");
    } finally {
      setSubmitting(false);
    }
  };

  return <AuthShell
    eyebrow="Không gian vận hành"
    title="Quản trị cùng một hệ sinh thái."
    description="Theo dõi Weather, tri thức nông nghiệp và các tác vụ hệ thống trong một giao diện rõ ràng, nhất quán với Nông trại."
    features={[
      { icon: Database, title: "Dữ liệu có nguồn", detail: "Weather và RAG được trình bày tách bạch" },
      { icon: Activity, title: "Trạng thái rõ ràng", detail: "Theo dõi tác vụ và tín hiệu vận hành" },
      { icon: ShieldCheck, title: "Khu vực riêng", detail: "Chỉ dành cho tài khoản quản trị" },
    ]}
    note="Giao diện quản trị không dùng tài khoản người trồng."
    topAction={<Link to="/login" className="auth-context-link">Đăng nhập người dùng</Link>}
  >
    <div className="auth-form-heading">
      <p className="auth-eyebrow">Nông trại Admin</p>
      <h2 className="display-type">Đăng nhập quản trị</h2>
      <p>Dùng thông tin vận hành được cấp để tiếp tục.</p>
    </div>

    <form onSubmit={submit} className="auth-form">
      <label className="auth-field">Tên đăng nhập
        <Input required value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" />
      </label>
      <label className="auth-field">Mật khẩu
        <Input required type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" />
      </label>
      {error && <p role="alert" className="auth-error">{error}</p>}
      <Button type="submit" disabled={submitting} className="w-full py-3.5">
        <LockKeyhole size={16} />{submitting ? "Đang kiểm tra…" : "Đăng nhập quản trị"}
      </Button>
    </form>
  </AuthShell>;
}
