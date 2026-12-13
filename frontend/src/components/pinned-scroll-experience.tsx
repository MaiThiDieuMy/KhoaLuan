export { PinnedScrollExperience } from "./full-page-scroll-experience";

/*
 * Compatibility source retained temporarily for branches that still import
 * this module. The active implementation is re-exported above.

type PinnedScrollExperienceProps = {
  children: ReactNode;
  className?: string;
};

const clamp = (value: number) => Math.min(1, Math.max(0, value));

const smoothSegment = (progress: number, start: number, end: number) => {
  const value = clamp((progress - start) / (end - start));
  return value * value * (3 - 2 * value);
};

const mix = (from: number, to: number, progress: number) => from + (to - from) * progress;

export function PinnedScrollExperience({ children, className }: PinnedScrollExperienceProps) {
  const rootRef = useRef<HTMLElement>(null);

  useEffect(() => {
    const root = rootRef.current;
    const stage = root?.querySelector<HTMLElement>("[data-scrolly-stage]");
    const garden = root?.querySelector<HTMLElement>("[data-scrolly-scene='garden']");
    const intelligence = root?.querySelector<HTMLElement>("[data-scrolly-scene='intelligence']");
    const storyElement = root?.querySelector<HTMLElement>(".landing-intelligence-story");
    const preview = root?.querySelector<HTMLElement>(".landing-preview-scrolly");
    const intelligenceVisual = root?.querySelector<HTMLElement>(".intelligence-visual");
    if (!root || !stage || !garden || !intelligence || !storyElement || !preview || !intelligenceVisual) return;

    const reducedPreference = window.matchMedia("(prefers-reduced-motion: reduce)");
    const desktopPreference = window.matchMedia("(min-width: 1024px)");
    let frame = 0;
    let previewTarget = { x: -64, y: 0, scale: 1.16 };

    const write = (name: string, value: string | number) => {
      root.style.setProperty(name, String(value));
    };

    const measureMorph = () => {
      root.dataset.scrollyMeasuring = "true";
      const source = preview.getBoundingClientRect();
      const target = intelligenceVisual.getBoundingClientRect();
      delete root.dataset.scrollyMeasuring;
      if (!source.width || !target.width) return;
      previewTarget = {
        x: target.left + target.width / 2 - (source.left + source.width / 2),
        y: target.top + target.height / 2 - (source.top + source.height / 2),
        scale: Math.min(1.12, Math.max(0.92, target.width / source.width)),
      };
    };

    const setDocumentFlow = () => {
      root.dataset.scrollyMode = "document";
      root.dataset.scrollProgress = "0.000";
      root.dataset.sceneCamera = "0.000";
      root.dataset.scrollScene = "document-flow";
      root.dataset.scrollStep = "1";
      storyElement.dataset.scrollStep = "1";
      garden.removeAttribute("aria-hidden");
      intelligence.removeAttribute("aria-hidden");
      garden.inert = false;
      intelligence.inert = false;
    };

    const setReducedPinnedScene = (progress: number) => {
      const phase = progress < 0.4 ? 0 : progress < 0.62 ? 1 : 2;
      const isOpening = phase === 1;
      const isComplete = phase === 2;

      root.dataset.scrollyMode = "pinned-reduced";

      write("--scrolly-hero-opacity", isComplete ? "0" : isOpening ? "0.72" : "1");
      write("--scrolly-hero-x", isOpening ? "-80px" : "0px");
      write("--scrolly-hero-y", isOpening ? "-28px" : "0px");
      write("--scrolly-hero-scale", isOpening ? "0.86" : "1");
      write("--scrolly-hero-rotate", "0deg");

      write("--scrolly-preview-opacity", phase === 0 ? "1" : "0");
      write("--scrolly-preview-x", phase === 0 ? "0px" : `${previewTarget.x.toFixed(2)}px`);
      write("--scrolly-preview-y", phase === 0 ? "0px" : `${previewTarget.y.toFixed(2)}px`);
      write("--scrolly-preview-scale", phase === 0 ? "1" : previewTarget.scale.toFixed(4));
      write("--scrolly-preview-rotate", "0deg");

      write("--scrolly-intelligence-opacity", phase === 0 ? "0" : "1");
      write("--scrolly-surface-alpha", phase === 0 ? "0" : "0.985");
      write("--scrolly-surface-top", "0%");
      write("--scrolly-surface-right", "0%");
      write("--scrolly-surface-bottom", "0%");
      write("--scrolly-surface-left", isOpening ? "48%" : "0%");
      write("--scrolly-surface-radius", "0px");

      write("--scrolly-copy-opacity", isComplete ? "1" : "0");
      write("--scrolly-copy-x", "0px");
      write("--scrolly-copy-y", "0px");
      write("--scrolly-copy-scale", "1");
      write("--scrolly-copy-clip", isComplete ? "0%" : "100%");

      write("--scrolly-visual-opacity", phase === 0 ? "0" : "1");
      write("--scrolly-visual-x", "0px");
      write("--scrolly-visual-y", "0px");
      write("--scrolly-visual-scale", "1");
      write("--scrolly-visual-clip", "0%");
      write("--scrolly-weather-label-opacity", isComplete ? "1" : "0");
      write("--scrolly-assistant-label-opacity", "0");

      write("--copy-location-opacity", isComplete ? "1" : "0");
      write("--copy-location-y", "0px");
      write("--copy-timeline-opacity", "0");
      write("--copy-timeline-y", "10px");
      write("--copy-answer-opacity", "0");
      write("--copy-answer-y", "10px");

      write("--map-x", "-13%");
      write("--map-y", "-7%");
      write("--map-rotate", "-5deg");
      write("--map-scale", "0.86");
      write("--map-opacity", "0.68");
      write("--timeline-x", "-8%");
      write("--timeline-y", "-34%");
      write("--timeline-rotate", "1.5deg");
      write("--timeline-scale", "1.08");
      write("--timeline-opacity", "1");
      write("--answer-x", "-8%");
      write("--answer-y", "-48%");
      write("--answer-scale", "1.02");
      write("--answer-opacity", phase === 0 ? "0" : "1");

      write("--scrolly-canvas-y", "0px");
      write("--scrolly-canvas-scale", "1");
      write("--scrolly-canvas-opacity", isComplete ? "0.42" : "1");

      root.dataset.scrollProgress = progress.toFixed(3);
      root.dataset.sceneCamera = phase === 0 ? "0.000" : isOpening ? "0.500" : "1.000";
      root.dataset.scrollScene = phase === 0
        ? "living-garden"
        : isOpening
          ? "hero-to-weather"
          : "weather-intelligence";
      root.dataset.scrollStep = phase === 0 ? "0" : "1";
      storyElement.dataset.scrollStep = root.dataset.scrollStep;
      root.style.setProperty("--story-progress", phase === 0 ? "0" : "1");
      root.style.setProperty("--story-forward", phase === 0 ? "0px" : "30px");
      root.style.setProperty("--story-back", phase === 0 ? "0px" : "-18px");
      root.style.setProperty("--story-depth", phase === 0 ? "0px" : "-34px");

      garden.inert = isComplete;
      intelligence.inert = phase === 0;
      garden.setAttribute("aria-hidden", String(isComplete));
      intelligence.setAttribute("aria-hidden", String(phase === 0));
    };

    const update = () => {
      frame = 0;
      if (!desktopPreference.matches) {
        setDocumentFlow();
        return;
      }

      const bounds = root.getBoundingClientRect();
      const travel = Math.max(1, root.offsetHeight - stage.offsetHeight);
      const progress = clamp(-bounds.top / travel);
      if (reducedPreference.matches) {
        setReducedPinnedScene(progress);
        return;
      }

      root.dataset.scrollyMode = "pinned";
      const heroDepth = smoothSegment(progress, 0.1, 0.62);
      const heroDismiss = smoothSegment(progress, 0.55, 0.82);
      const cardMorph = smoothSegment(progress, 0.1, 0.56);
      const cardHandoff = smoothSegment(progress, 0.54, 0.62);
      const surfaceReveal = smoothSegment(progress, 0.26, 0.72);
      const contentReveal = smoothSegment(progress, 0.6, 0.82);
      const visualReveal = smoothSegment(progress, 0.52, 0.74);
      const visualVisibility = smoothSegment(progress, 0.56, 0.6);
      const camera = smoothSegment(progress, 0.08, 0.86);

      write("--scrolly-hero-opacity", ((1 - heroDepth * 0.48) * (1 - heroDismiss)).toFixed(4));
      write("--scrolly-hero-x", `${mix(0, -154, heroDepth).toFixed(2)}px`);
      write("--scrolly-hero-y", `${mix(0, -58, heroDepth).toFixed(2)}px`);
      write("--scrolly-hero-scale", mix(1, 0.72, heroDepth).toFixed(4));
      write("--scrolly-hero-rotate", `${mix(0, 5.5, heroDepth).toFixed(2)}deg`);

      write("--scrolly-preview-opacity", (1 - cardHandoff).toFixed(4));
      write("--scrolly-preview-x", `${mix(0, previewTarget.x, cardMorph).toFixed(2)}px`);
      write("--scrolly-preview-y", `${mix(0, previewTarget.y, cardMorph).toFixed(2)}px`);
      write("--scrolly-preview-scale", mix(1, previewTarget.scale, cardMorph).toFixed(4));
      write("--scrolly-preview-rotate", `${mix(0, -1.6, cardMorph).toFixed(2)}deg`);

      write("--scrolly-intelligence-opacity", smoothSegment(progress, 0.36, 0.5).toFixed(4));
      write("--scrolly-surface-alpha", (0.985 * smoothSegment(progress, 0.54, 0.64)).toFixed(4));
      write("--scrolly-surface-top", `${mix(22, 0, surfaceReveal).toFixed(2)}%`);
      write("--scrolly-surface-right", `${mix(4, 0, surfaceReveal).toFixed(2)}%`);
      write("--scrolly-surface-bottom", `${mix(20, 0, surfaceReveal).toFixed(2)}%`);
      write("--scrolly-surface-left", `${mix(43, 0, surfaceReveal).toFixed(2)}%`);
      write("--scrolly-surface-radius", `${mix(30, 0, surfaceReveal).toFixed(2)}px`);

      write("--scrolly-copy-opacity", contentReveal.toFixed(4));
      write("--scrolly-copy-x", `${mix(-84, 0, contentReveal).toFixed(2)}px`);
      write("--scrolly-copy-y", `${mix(28, 0, contentReveal).toFixed(2)}px`);
      write("--scrolly-copy-scale", mix(0.92, 1, contentReveal).toFixed(4));
      write("--scrolly-copy-clip", `${mix(100, 0, contentReveal).toFixed(2)}%`);

      write("--scrolly-visual-opacity", visualVisibility.toFixed(4));
      write("--scrolly-visual-x", `${mix(52, 0, visualReveal).toFixed(2)}px`);
      write("--scrolly-visual-y", `${mix(20, 0, visualReveal).toFixed(2)}px`);
      write("--scrolly-visual-scale", mix(0.96, 1, visualReveal).toFixed(4));
      write("--scrolly-visual-clip", `${mix(100, 0, visualReveal).toFixed(2)}%`);
      write("--scrolly-weather-label-opacity", contentReveal.toFixed(4));
      write("--scrolly-assistant-label-opacity", "0");

      write("--copy-location-opacity", contentReveal.toFixed(4));
      write("--copy-location-y", `${mix(10, 0, contentReveal).toFixed(2)}px`);
      write("--copy-timeline-opacity", "0");
      write("--copy-timeline-y", "10px");
      write("--copy-answer-opacity", "0");
      write("--copy-answer-y", "10px");

      write("--map-x", `${mix(-4, -13, visualReveal).toFixed(2)}%`);
      write("--map-y", `${mix(2, -7, visualReveal).toFixed(2)}%`);
      write("--map-rotate", `${mix(-1, -5, visualReveal).toFixed(2)}deg`);
      write("--map-scale", mix(0.94, 0.86, visualReveal).toFixed(4));
      write("--map-opacity", mix(0.52, 0.68, visualReveal).toFixed(4));

      write("--timeline-x", `${mix(18, -8, visualReveal).toFixed(2)}%`);
      write("--timeline-y", `${mix(-10, -34, visualReveal).toFixed(2)}%`);
      write("--timeline-rotate", `${mix(5, 1.5, visualReveal).toFixed(2)}deg`);
      write("--timeline-scale", mix(0.82, 1.08, visualReveal).toFixed(4));
      write("--timeline-opacity", mix(0.25, 1, visualReveal).toFixed(4));

      write("--answer-x", `${mix(12, -8, visualReveal).toFixed(2)}%`);
      write("--answer-y", `${mix(112, -48, visualReveal).toFixed(2)}%`);
      write("--answer-scale", mix(0.9, 1.02, visualReveal).toFixed(4));
      write("--answer-opacity", visualReveal.toFixed(4));

      write("--scrolly-canvas-y", `${mix(0, -54, camera).toFixed(2)}px`);
      write("--scrolly-canvas-scale", mix(1, 0.9, camera).toFixed(4));
      write("--scrolly-canvas-opacity", mix(1, 0.42, camera).toFixed(4));

      root.dataset.scrollProgress = progress.toFixed(3);
      root.dataset.sceneCamera = camera.toFixed(3);
      root.dataset.scrollScene = progress < 0.18
        ? "living-garden"
        : progress < 0.88
          ? "hero-to-weather"
          : "weather-intelligence";
      root.dataset.scrollStep = progress < 0.5 ? "0" : "1";
      storyElement.dataset.scrollStep = root.dataset.scrollStep;
      root.style.setProperty("--story-progress", visualReveal.toFixed(4));
      root.style.setProperty("--story-forward", `${Math.round(visualReveal * 30)}px`);
      root.style.setProperty("--story-back", `${Math.round(visualReveal * -18)}px`);
      root.style.setProperty("--story-depth", `${Math.round(visualReveal * -34)}px`);

      const heroHidden = progress >= 0.82;
      const intelligenceHidden = progress < 0.38;
      garden.inert = heroHidden;
      intelligence.inert = intelligenceHidden;
      garden.setAttribute("aria-hidden", String(heroHidden));
      intelligence.setAttribute("aria-hidden", String(intelligenceHidden));
    };

    const schedule = () => {
      if (!frame) frame = window.requestAnimationFrame(update);
    };

    measureMorph();
    update();
    window.addEventListener("scroll", schedule, { passive: true });
    const handleResize = () => {
      measureMorph();
      schedule();
    };
    window.addEventListener("resize", handleResize);
    reducedPreference.addEventListener("change", schedule);
    desktopPreference.addEventListener("change", schedule);

    return () => {
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", handleResize);
      reducedPreference.removeEventListener("change", schedule);
      desktopPreference.removeEventListener("change", schedule);
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, []);

  return (
    <section
      ref={rootRef}
      className={["landing-scroll-experience", className].filter(Boolean).join(" ")}
      data-pinned-story
      data-scroll-progress="0.000"
      data-scroll-scene="living-garden"
      data-scroll-step="0"
    >
      {children}
    </section>
  );
}
*/
