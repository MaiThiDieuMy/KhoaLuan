import { type ReactNode, useEffect, useRef } from "react";

import "../pinned-scroll-experience.css";
import "../full-page-scroll-experience.css";

type FullPageScrollExperienceProps = {
  children: ReactNode;
};

const clamp = (value: number, min = 0, max = 1) =>
  Math.min(max, Math.max(min, value));

const smoothStep = (value: number) => value * value * (3 - 2 * value);

const segment = (value: number, start: number, end: number) =>
  smoothStep(clamp((value - start) / (end - start)));

const setSceneAccessibility = (element: HTMLElement, hidden: boolean) => {
  element.setAttribute("aria-hidden", hidden ? "true" : "false");
  element.toggleAttribute("inert", hidden);
};

/**
 * One pinned, full-viewport page transition.
 *
 * The former controller deliberately held a 50/50 intermediate composition.
 * That looked like an extra, empty page. This controller treats the second
 * scene as a full page that opens over the first one instead.
 */
export function PinnedScrollExperience({
  children,
}: FullPageScrollExperienceProps) {
  const rootRef = useRef<HTMLElement>(null);

  useEffect(() => {
    const root = rootRef.current;
    if (!root) return;

    const garden = root.querySelector<HTMLElement>('[data-scrolly-scene="garden"]');
    const intelligence = root.querySelector<HTMLElement>('[data-scrolly-scene="intelligence"]');
    const start = root.querySelector<HTMLElement>('[data-scrolly-scene="start"]');
    const final = root.querySelector<HTMLElement>('[data-scrolly-scene="final"]');

    if (!garden || !intelligence || !start || !final) return;

    const desktop = window.matchMedia("(min-width: 1024px)");
    const reducedMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    );
    let frame = 0;

    const scenes = [garden, intelligence, start, final];
    const write = (name: string, value: string | number) => {
      root.style.setProperty(name, String(value));
    };

    const makeSceneActive = (activeIndex: number) => {
      scenes.forEach((scene, index) => {
        setSceneAccessibility(scene, index !== activeIndex);
      });
    };

    const renderDocumentFlow = () => {
      root.dataset.scrollyMode = "document";
      root.dataset.scrollScene = "document";
      root.dataset.scrollProgress = "0.000";
      write("--intelligence-open", "0%");
      write("--start-open", "0%");
      write("--final-open", "0%");
      write("--hero-depth", "1");
      write("--hero-shift", "0px");
      write("--hero-opacity", "1");
      write("--intelligence-depth", "1");
      write("--intelligence-shift", "0px");
      write("--intelligence-opacity", "1");
      write("--start-depth", "1");
      write("--start-shift", "0px");
      write("--start-opacity", "1");
      write("--final-opacity", "1");
      scenes.forEach((scene) => setSceneAccessibility(scene, false));
    };

    const render = () => {
      frame = 0;

      if (!desktop.matches) {
        renderDocumentFlow();
        return;
      }

      const rect = root.getBoundingClientRect();
      const travel = Math.max(1, root.offsetHeight - window.innerHeight);
      const progress = clamp(-rect.top / travel);

      root.dataset.scrollyMode = reducedMotion.matches
        ? "pinned-reduced"
        : "pinned";
      root.style.setProperty("--scroll-progress", progress.toFixed(4));
      root.dataset.scrollProgress = progress.toFixed(3);

      if (reducedMotion.matches) {
        const activeIndex = progress < 0.2 ? 0 : progress < 0.45 ? 1 : progress < 0.7 ? 2 : 3;
        const labels = ["living-garden", "weather-intelligence", "start", "final"];
        root.dataset.scrollScene = labels[activeIndex];
        write("--intelligence-open", activeIndex >= 1 ? "0%" : "100%");
        write("--start-open", activeIndex >= 2 ? "0%" : "100%");
        write("--final-open", activeIndex >= 3 ? "0%" : "100%");
        write("--hero-depth", "1");
        write("--hero-shift", "0px");
        write("--hero-opacity", activeIndex === 0 ? "1" : "0");
        write("--intelligence-depth", "1");
        write("--intelligence-shift", "0px");
        write("--intelligence-opacity", activeIndex === 1 ? "1" : "0");
        write("--start-depth", "1");
        write("--start-shift", "0px");
        write("--start-opacity", activeIndex === 2 ? "1" : "0");
        write("--final-opacity", activeIndex === 3 ? "1" : "0");
        makeSceneActive(activeIndex);
        return;
      }

      // Four full pages. Each incoming page opens from the bottom edge and
      // replaces the previous page; there is never a parked split-screen.
      const intelligenceOpen = segment(progress, 0.08, 0.22);
      const startOpen = segment(progress, 0.33, 0.48);
      const finalOpen = segment(progress, 0.58, 0.73);
      const heroExit = segment(progress, 0.08, 0.22);
      const intelligenceExit = segment(progress, 0.33, 0.48);
      const startExit = segment(progress, 0.58, 0.73);
      const activeIndex = progress < 0.15 ? 0 : progress < 0.405 ? 1 : progress < 0.655 ? 2 : 3;
      const labels = ["living-garden", "weather-intelligence", "start", "final"];

      root.dataset.scrollScene = labels[activeIndex];
      write("--intelligence-open", `${((1 - intelligenceOpen) * 100).toFixed(3)}%`);
      write("--start-open", `${((1 - startOpen) * 100).toFixed(3)}%`);
      write("--final-open", `${((1 - finalOpen) * 100).toFixed(3)}%`);

      write("--hero-depth", (1 - heroExit * 0.045).toFixed(4));
      write("--hero-shift", `${(-22 * heroExit).toFixed(2)}px`);
      write("--hero-opacity", (1 - heroExit * 0.78).toFixed(4));

      write("--intelligence-depth", (1 - intelligenceExit * 0.04).toFixed(4));
      write("--intelligence-shift", `${(-18 * intelligenceExit).toFixed(2)}px`);
      write("--intelligence-opacity", intelligenceOpen > 0.001 ? "1" : "0");

      write("--start-depth", (1 - startExit * 0.035).toFixed(4));
      write("--start-shift", `${(-16 * startExit).toFixed(2)}px`);
      write("--start-opacity", startOpen > 0.001 ? "1" : "0");
      write("--final-opacity", finalOpen > 0.001 ? "1" : "0");

      makeSceneActive(activeIndex);
    };

    const requestRender = () => {
      if (!frame) frame = window.requestAnimationFrame(render);
    };

    render();
    window.addEventListener("scroll", requestRender, { passive: true });
    window.addEventListener("resize", requestRender);
    desktop.addEventListener("change", requestRender);
    reducedMotion.addEventListener("change", requestRender);

    return () => {
      if (frame) window.cancelAnimationFrame(frame);
      window.removeEventListener("scroll", requestRender);
      window.removeEventListener("resize", requestRender);
      desktop.removeEventListener("change", requestRender);
      reducedMotion.removeEventListener("change", requestRender);
    };
  }, []);

  return (
    <section
      ref={rootRef}
      className="landing-scroll-experience"
      data-pinned-story
      data-scroll-progress="0.000"
      data-scroll-scene="living-garden"
    >
      {children}
    </section>
  );
}
