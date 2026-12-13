import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";

import { cn } from "../lib/utils";

/** Shared timing vocabulary. Use CSS variables for visual styling; use these values for JS-driven motion. */
export const motionTokens = {
  duration: { instant: 120, ui: 180, enter: 620, story: 760 },
  easing: { enter: "cubic-bezier(.22, 1, .36, 1)", ui: "cubic-bezier(.2, .8, .2, 1)" },
} as const;

function localMotionDebugEnabled() {
  if (typeof window === "undefined") return false;
  const localHost = window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1";
  return localHost && new URLSearchParams(window.location.search).get("motionDebug") === "1";
}

export function prefersReducedMotion() {
  return typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Subscribe to the OS setting for components that need a React-level motion decision. */
export function useReducedMotion() {
  const [reduced, setReduced] = useState(prefersReducedMotion);

  useEffect(() => {
    const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReduced(preference.matches);
    update();
    preference.addEventListener("change", update);
    return () => preference.removeEventListener("change", update);
  }, []);

  return reduced;
}

export function MotionProvider({ children }: { children: ReactNode }) {
  useEffect(() => {
    document.documentElement.classList.add("motion-ready");
    return () => document.documentElement.classList.remove("motion-ready");
  }, []);

  return <div className="motion-content">{children}</div>;
}

export function RouteEntrance({ children }: { children: ReactNode }) {
  return <div className="motion-route">{children}</div>;
}

export function ScrollMoment({ children, className, delay = 0 }: { children: ReactNode; className?: string; delay?: number }) {
  const reference = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const node = reference.current;
    if (!node) return;
    const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
    if ((preference.matches && !localMotionDebugEnabled()) || !("IntersectionObserver" in window)) {
      setVisible(true);
      return;
    }
    const observer = new IntersectionObserver(([entry]) => {
      if (!entry?.isIntersecting) return;
      setVisible(true);
      observer.disconnect();
    }, { rootMargin: "0px 0px -8%", threshold: 0.14 });
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  return <div ref={reference} className={cn("motion-reveal", visible && "is-visible", className)} style={{ "--motion-delay": `${Math.max(0, delay)}ms` } as CSSProperties}>{children}</div>;
}

export function ScrollScene({ children, className }: { children: ReactNode; className?: string }) {
  const reference = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const node = reference.current;
    if (!node) return;
    let frame = 0;
    const update = () => {
      frame = 0;
      if (window.matchMedia("(prefers-reduced-motion: reduce)").matches && !localMotionDebugEnabled()) {
        node.style.setProperty("--scene-forward", "0px");
        node.style.setProperty("--scene-back", "0px");
        node.style.setProperty("--scene-slow-x", "0px");
        node.style.setProperty("--scene-slow-y", "0px");
        node.style.setProperty("--scene-reverse-x", "0px");
        node.style.setProperty("--scene-reverse-y", "0px");
        return;
      }
      const bounds = node.getBoundingClientRect();
      const travel = Math.max(1, Math.min(bounds.height * 0.78, window.innerHeight));
      const progress = Math.max(0, Math.min(1, -bounds.top / travel));
      node.style.setProperty("--scene-forward", `${Math.round(progress * 76)}px`);
      node.style.setProperty("--scene-back", `${Math.round(progress * -52)}px`);
      node.style.setProperty("--scene-slow-x", `${Math.round(progress * 28)}px`);
      node.style.setProperty("--scene-slow-y", `${Math.round(progress * 20)}px`);
      node.style.setProperty("--scene-reverse-x", `${Math.round(progress * -42)}px`);
      node.style.setProperty("--scene-reverse-y", `${Math.round(progress * 34)}px`);
    };
    const schedule = () => { if (!frame) frame = window.requestAnimationFrame(update); };
    update();
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    return () => {
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, []);

  return <div ref={reference} className={cn("scroll-scene", className)}>{children}</div>;
}

export function ScrollStory({ children, className }: { children: ReactNode; className?: string }) {
  const reference = useRef<HTMLDivElement>(null);
  const [step, setStep] = useState(0);

  useEffect(() => {
    const node = reference.current;
    if (!node) return;
    let frame = 0;
    const update = () => {
      frame = 0;
      if (window.matchMedia("(prefers-reduced-motion: reduce)").matches && !localMotionDebugEnabled()) {
        node.style.setProperty("--story-progress", "1");
        node.style.setProperty("--story-forward", "0px");
        node.style.setProperty("--story-back", "0px");
        node.style.setProperty("--story-depth", "0px");
        setStep(2);
        return;
      }
      const bounds = node.getBoundingClientRect();
      // A story begins at step zero when its section reaches the top of the viewport.
      // This keeps the first visual state visible instead of jumping ahead as soon as it enters.
      const travelled = Math.max(0, Math.min(1, -bounds.top / Math.max(1, bounds.height - window.innerHeight * 0.46)));
      const nextStep = travelled < 0.34 ? 0 : travelled < 0.67 ? 1 : 2;
      node.style.setProperty("--story-progress", travelled.toFixed(3));
      node.style.setProperty("--story-forward", `${Math.round(travelled * 44)}px`);
      node.style.setProperty("--story-back", `${Math.round(travelled * -28)}px`);
      node.style.setProperty("--story-depth", `${Math.round(travelled * -52)}px`);
      setStep((current) => current === nextStep ? current : nextStep);
    };
    const schedule = () => { if (!frame) frame = window.requestAnimationFrame(update); };
    update();
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    return () => {
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, []);

  return <div ref={reference} className={cn("scroll-story", className)} data-scroll-step={step}>{children}</div>;
}
