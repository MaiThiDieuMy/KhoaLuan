import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ArrowRight, CalendarDays, Check, CloudSun, Leaf, MapPin, MessageCircleMore, ShieldCheck, Sprout, Wind } from "lucide-react";
import { Link } from "react-router-dom";

import { Brand } from "../components/brand";
import { LivingWeatherBackground } from "../components/living-weather-background";
import { PinnedScrollExperience } from "../components/full-page-scroll-experience";
import "../pinned-scroll-experience.css";

const cropScope = ["Cải xanh", "Ngò", "Cải cúc", "Rau muống", "Xà lách"];

const activeMotionLayer = { key: "living-weather", label: "Living Weather canvas", selector: "canvas[data-living-weather]" } as const;

type MotionLayerSnapshot = {
  key: string;
  label: string;
  animation: string;
  duration: string;
  state: string;
  transform: string;
  deltaX: number;
  deltaY: number;
  opacity: string;
};

function motionDebugEnabled() {
  if (typeof window === "undefined") return false;
  const localHost = window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1";
  return localHost && new URLSearchParams(window.location.search).get("motionDebug") === "1";
}

function MotionDebugPanel() {
  const initialTransforms = useRef<Record<string, { x: number; y: number }>>({});
  const startedAt = useRef(performance.now());
  const [elapsed, setElapsed] = useState(0);
  const [layers, setLayers] = useState<MotionLayerSnapshot[]>([]);
  const [reducedMotion, setReducedMotion] = useState(false);

  useEffect(() => {
    const sample = () => {
      setReducedMotion(window.matchMedia("(prefers-reduced-motion: reduce)").matches);
      setElapsed((performance.now() - startedAt.current) / 1000);
      setLayers([activeMotionLayer].map(({ key, label, selector }) => {
        const element = document.querySelector<HTMLElement>(selector);
        if (!element) return { key, label, animation: "không có DOM", duration: "—", state: "missing", transform: "—", deltaX: 0, deltaY: 0, opacity: "0" };
        if (key === "living-weather") {
          return {
            key,
            label,
            animation: "requestAnimationFrame",
            duration: "continuous",
            state: element.dataset.livingWeatherState ?? "starting",
            transform: `t=${element.dataset.livingWeatherTime ?? "0"}s / ${element.dataset.livingWeatherFrames ?? "0"} frames`,
            deltaX: 0,
            deltaY: 0,
            opacity: "1",
          };
        }
        const style = getComputedStyle(element);
        const matrix = style.transform === "none" ? new DOMMatrixReadOnly() : new DOMMatrixReadOnly(style.transform);
        initialTransforms.current[key] ??= { x: matrix.e, y: matrix.f };
        const initial = initialTransforms.current[key];
        return {
          key,
          label,
          animation: style.animationName,
          duration: style.animationDuration,
          state: style.animationPlayState,
          transform: style.transform,
          deltaX: matrix.e - initial.x,
          deltaY: matrix.f - initial.y,
          opacity: style.opacity,
        };
      }));
    };
    sample();
    const timer = window.setInterval(sample, 400);
    return () => window.clearInterval(timer);
  }, []);

  const stylesheet = Array.from(document.styleSheets).map((sheet) => sheet.href).find(Boolean)?.split("/").pop() ?? "inline";

  return <aside className="motion-debug-panel" aria-label="Thông tin kiểm tra chuyển động">
    <div className="motion-debug-heading"><strong>Motion debug</strong><span>{elapsed.toFixed(1)}s</span></div>
    <p className="motion-debug-ok">{reducedMotion ? "Thiết bị yêu cầu giảm chuyển động · Living Weather vẫn chạy theo cấu hình sản phẩm" : "Living Weather: đang chạy"}</p>
    <p className="motion-debug-bundle">CSS: {stylesheet}</p>
    <div className="motion-debug-list">{layers.map((layer) => <div className="motion-debug-row" key={layer.key}>
      <div><span className={`motion-debug-dot motion-debug-dot-${layer.key}`} /><strong>{layer.label}</strong><small>{layer.animation} · {layer.duration} · {layer.state}</small></div>
      <code>{layer.transform} · α {layer.opacity}</code>
    </div>)}</div>
  </aside>;
}

function WeatherPreview() {
  return <div className="weather-preview" aria-label="Bản xem trước trải nghiệm bản tin thời tiết">
    <div className="weather-preview-topbar"><span className="weather-preview-brand"><span className="weather-preview-brand-dot" />Bản tin theo khu vườn</span><span className="weather-preview-demo">Bản xem trước</span></div>
    <div className="weather-preview-main">
      <div className="weather-preview-place"><span className="weather-preview-pin"><MapPin size={18} aria-hidden="true" /></span><div><span className="weather-preview-label">Điểm đang xem</span><strong>Vị trí của bạn</strong></div><button type="button" className="weather-preview-change">Chọn vị trí</button></div>
      <div className="weather-preview-focus">
        <div><span className="weather-preview-label">Dữ liệu được sắp theo thời điểm</span><h2>Đọc thời tiết<br />trước khi ra vườn.</h2><p>Chọn một vị trí để mở bản tin thực tế theo mốc giờ.</p></div>
        <span className="weather-preview-weather"><CloudSun size={48} strokeWidth={1.55} /><i /><i /><i /></span>
      </div>
      <div className="weather-preview-categories"><span><CloudSun size={16} />Nhiệt độ</span><span><Wind size={16} />Gió</span><span><Leaf size={16} />Mưa &amp; ẩm</span></div>
    </div>
    <div className="weather-preview-flow"><span><MapPin size={15} />Vị trí</span><i /><span><CalendarDays size={15} />Mốc giờ</span><i /><span><MessageCircleMore size={15} />Câu hỏi</span></div>
  </div>;
}

function IntelligenceVisual() {
  return <div className="intelligence-visual" aria-hidden="true">
    <div className="intelligence-horizon"><span /><span /><span /></div>
    <div className="intelligence-map-card"><div className="map-card-head"><span>VỊ TRÍ</span><MapPin size={16} /></div><div className="map-card-terrain"><i /><i /><i /><b /></div><div className="map-card-caption">Khu vườn đang xem</div></div>
    <div className="intelligence-timeline-card"><div className="timeline-card-head"><span>THEO GIỜ</span><CalendarDays size={16} /></div><div className="timeline-bars"><i /><i /><i /><i /><i /></div><div className="timeline-line"><span /></div></div>
    <div className="intelligence-answer-card"><span className="answer-mark">AI</span><div><span>TRỢ LÝ CANH TÁC</span><b>Hỏi trong đúng bối cảnh.</b></div><Check size={17} /></div>
  </div>;
}

const startSteps = [
  { icon: MapPin, number: "01", title: "Xác nhận điểm xem", text: "Dùng vị trí hiện tại hoặc tìm khu vườn mà bạn đang cần theo dõi." },
  { icon: CalendarDays, number: "02", title: "Chọn thời điểm", text: "Đọc diễn biến theo giờ và mốc thời gian bạn đang chuẩn bị làm việc." },
  { icon: MessageCircleMore, number: "03", title: "Hỏi theo bối cảnh", text: "Câu hỏi tiếp theo giữ lại vị trí và thời điểm đã chọn để dễ trao đổi." },
];

export function LandingPage() {
  const debugMode = motionDebugEnabled();

  return <main className={`landing-page min-h-screen bg-[#f6f8f2] text-[#19372a]${debugMode ? " motion-debug-mode" : ""}`}>
    {debugMode && createPortal(<MotionDebugPanel />, document.body)}
    <header className="landing-nav relative z-30 border-b border-[#dce7d9] bg-[#fbfdf9]/95 backdrop-blur">
      <nav className="mx-auto flex max-w-[80rem] items-center justify-between gap-4 px-5 py-3.5 sm:px-8">
        <Brand />
        <div className="flex shrink-0 items-center gap-1 sm:gap-3"><a href="#ban-tin" className="landing-nav-link hidden lg:inline-flex">Bản tin</a><a href="#cach-bat-dau" className="landing-nav-link hidden lg:inline-flex">Bắt đầu</a><Link to="/login" className="landing-nav-login hidden sm:inline-flex">Đăng nhập</Link><Link to="/login?mode=register" className="landing-nav-cta inline-flex min-h-10 items-center rounded-xl bg-emerald-800 px-3.5 py-2 text-sm font-bold text-white sm:px-4">Tạo tài khoản</Link></div>
      </nav>
    </header>

      <PinnedScrollExperience>
      <span id="ban-tin" className="landing-scroll-anchor" aria-hidden="true" />
      <div className="landing-scroll-stage" data-scrolly-stage>
      <section data-enter className="landing-scroll-scene landing-scroll-garden" data-scrolly-scene="garden">
        <div className="landing-hero relative isolate overflow-hidden">
        <LivingWeatherBackground debug={debugMode} />
        <div className="relative z-10 mx-auto grid min-h-[calc(100svh-69px)] max-w-[80rem] items-center gap-10 px-5 py-14 sm:px-8 sm:py-16 lg:grid-cols-[minmax(0,1fr)_minmax(31rem,.9fr)] lg:gap-12 lg:py-20">
          <div className="landing-hero-copy max-w-[39rem]">
            <p className="landing-hero-kicker">WEATHER INTELLIGENCE CHO KHU VƯỜN</p>
            <h1 className="landing-hero-title display-type mt-5 font-bold text-[#0a3c2d]"><span>Bản tin thời tiết</span><span>cho khu vườn rau.</span></h1>
            <p className="landing-hero-lead mt-6 max-w-[34rem] text-base leading-7 text-slate-600 sm:text-lg sm:leading-8">Theo dõi khu vườn bằng vị trí của bạn. Mỗi lần trở lại, Nông trại mở đúng bản tin và bối cảnh bạn đang chăm.</p>
            <div className="landing-hero-actions mt-8 flex flex-col gap-3 sm:flex-row"><Link to="/login?mode=register" className="landing-primary-action inline-flex min-h-12 items-center justify-center gap-2 rounded-xl bg-emerald-800 px-5 text-sm font-bold text-white">Tạo tài khoản <ArrowRight size={17} /></Link><a href="#ban-tin" className="landing-secondary-action inline-flex min-h-12 items-center justify-center rounded-xl border border-[#a8c9a5] bg-white/85 px-5 text-sm font-semibold text-emerald-900">Khám phá bản tin</a></div>
            <p className="landing-hero-assurance mt-6 flex max-w-[34rem] items-start gap-2 text-sm leading-6 text-slate-600"><ShieldCheck size={17} className="mt-0.5 shrink-0 text-emerald-700" />Bạn tự quyết định khi nào dùng vị trí hiện tại; địa chỉ luôn có thể cập nhật sau.</p>
          </div>
          <div className="landing-preview-scrolly lg:justify-self-end"><div className="weather-preview-wrap"><WeatherPreview /></div></div>
        </div>
      </div>
    </section>

    <section className="landing-scroll-scene landing-scroll-intelligence landing-intelligence" data-scrolly-scene="intelligence">
        <div
          className="scroll-story landing-intelligence-story mx-auto max-w-[80rem] px-5 sm:px-8"
          data-transition-story
          data-scroll-step="0"
        >
        <div className="scroll-story-stage landing-intelligence-stage">
          <div className="landing-story-eyebrow"><span className="landing-story-count">01</span><span className="landing-story-scene-label"><span className="landing-story-label-weather">Weather Intelligence</span><span className="landing-story-label-assistant">Trợ lý canh tác</span></span></div>
          <div className="grid gap-10 lg:grid-cols-[.85fr_1.15fr] lg:items-center lg:gap-16">
            <div className="landing-intelligence-copy"><p className="section-kicker">Từ vị trí đến bản tin dễ đọc</p><h2 className="display-type mt-4 max-w-[12ch] text-4xl font-bold leading-[1.02] tracking-[-.045em] text-[#133a2d] sm:text-5xl">Thời tiết được đặt vào đúng nơi chốn.</h2><div className="intelligence-copy-states mt-6"><p className="intelligence-copy-state intelligence-copy-location">Trước hết, hệ thống biết bạn đang xem khu vườn nào — không buộc bạn phải dò lại từ đầu.</p><p className="intelligence-copy-state intelligence-copy-timeline">Sau đó, diễn biến được đọc theo một mốc giờ rõ ràng để các yếu tố không bị rời rạc.</p><p className="intelligence-copy-state intelligence-copy-answer">Khi cần hỏi, vị trí và thời điểm đang xem vẫn ở đó để cuộc trao đổi sát với việc ngoài vườn hơn.</p></div></div>
            <IntelligenceVisual />
          </div>
          <div className="landing-story-rail" aria-hidden="true"><span>Vị trí</span><i /><span>Diễn biến</span><i /><span>Bối cảnh</span></div>
        </div>
        </div>
    </section>

    <span id="cach-bat-dau" className="landing-scroll-anchor landing-scroll-anchor-start" aria-hidden="true" />
    <section className="landing-scroll-scene landing-scroll-start landing-start border-b border-[#cfe1cb] bg-[#eaf4e7]" data-scrolly-scene="start">
      <div className="landing-start-content mx-auto max-w-[80rem] px-5 sm:px-8">
        <div className="landing-story-eyebrow"><span className="landing-story-count">02</span><span>Bắt đầu cùng khu vườn</span></div>
        <div className="grid gap-8 lg:grid-cols-[.88fr_1.12fr] lg:items-end lg:gap-16"><div><p className="section-kicker">Một luồng làm việc ngắn gọn</p><h2 className="display-type mt-4 max-w-[13ch] text-4xl font-bold leading-[1.02] tracking-[-.045em] text-[#133a2d] sm:text-5xl">Thấy điều cần thấy trước khi quyết định.</h2></div><p className="max-w-[42rem] text-base leading-7 text-slate-600 sm:text-lg sm:leading-8">Không cần đổi giữa nhiều màn hình rời rạc. Điểm xem, mốc thời gian và phần hỏi đáp được nối thành một nhịp làm việc tự nhiên.</p></div>
        <ol className="landing-start-steps">{startSteps.map(({ icon: Icon, number, title, text }) => <li className="start-step" key={number}><div className="start-step-number">{number}</div><span className="start-step-icon"><Icon size={20} aria-hidden="true" /></span><div><h3>{title}</h3><p>{text}</p></div></li>)}</ol>
      </div>
    </section>

    <section className="landing-scroll-scene landing-scroll-final landing-closing" data-scrolly-scene="final">
      <section className="landing-scope border-b border-[#d6e2d3]">
        <div className="mx-auto grid w-full max-w-[80rem] gap-10 px-5 py-16 sm:px-8 sm:py-20 lg:grid-cols-[.76fr_1.24fr] lg:items-center lg:gap-16">
          <div><p className="section-kicker">Phạm vi theo dõi có nói rõ</p><h2 className="display-type mt-4 max-w-[12ch] text-4xl font-bold leading-[1.02] tracking-[-.045em] text-[#133a2d] sm:text-5xl">Một công cụ để cân nhắc tốt hơn.</h2></div>
          <div><p className="max-w-[45rem] text-base leading-7 text-slate-600 sm:text-lg sm:leading-8">Nông trại trình bày dữ liệu, nguồn và những phần chưa đủ căn cứ để bạn cân nhắc trong điều kiện thực tế — không thay thế quyết định của người trồng.</p><div className="mt-7 flex flex-wrap gap-2">{cropScope.map((crop) => <span key={crop} className="landing-crop-chip"><Sprout size={15} aria-hidden="true" />{crop}</span>)}</div></div>
        </div>
      </section>

      <section className="landing-final-cta px-5 py-10 sm:px-8 sm:py-12"><div className="mx-auto flex max-w-[80rem] flex-col items-start justify-between gap-7 md:flex-row md:items-center"><div><p className="section-kicker">Sẵn sàng khi bạn cần</p><h2 className="display-type mt-3 text-3xl font-bold tracking-[-.045em] text-[#133a2d] sm:text-4xl">Bắt đầu từ khu vườn của bạn.</h2><p className="mt-3 text-base text-slate-600">Tạo tài khoản, rồi chọn vị trí hiện tại hoặc tìm một địa chỉ.</p></div><Link to="/login?mode=register" className="landing-primary-action inline-flex min-h-12 items-center gap-2 rounded-xl bg-emerald-800 px-5 text-sm font-bold text-white">Tạo tài khoản <ArrowRight size={17} /></Link></div></section>
      <footer className="border-t border-[#d6e2d3] bg-[#f5f8f2] px-5 py-7 sm:px-8"><div className="mx-auto flex max-w-[80rem] flex-col justify-between gap-3 text-sm text-slate-500 sm:flex-row"><Brand className="text-base" /><span>Weather, tri thức có nguồn và bối cảnh khu vườn</span></div></footer>
    </section>
      </div>
      </PinnedScrollExperience>
  </main>;
}
