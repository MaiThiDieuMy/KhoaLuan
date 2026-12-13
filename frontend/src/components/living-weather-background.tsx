import { useEffect, useRef } from "react";

import { drawScene } from "./living-weather-scene";

/**
 * Canvas wrapper supplied with the Living Weather reference. It is decorative
 * only: the forecast and page content remain regular React UI above the canvas.
 */
type LivingWeatherBackgroundProps = {
  /** Local-only diagnostic layer, enabled by `?motionDebug=1` on localhost. */
  debug?: boolean;
};

export function LivingWeatherBackground({ debug = false }: LivingWeatherBackgroundProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const context = canvas.getContext("2d", { alpha: false });
    if (!context) return;
    const storyRoot = canvas.closest<HTMLElement>("[data-pinned-story]");

    let width = 1;
    let height = 1;
    let frame = 0;
    let startTime = 0;
    let running = true;
    let frameCount = 0;

    const paint = (elapsedSeconds: number) => {
      const scrollProgress = Math.min(1, Math.max(0, Number.parseFloat(storyRoot?.dataset.sceneCamera ?? storyRoot?.dataset.scrollProgress ?? "0") || 0));
      drawScene(context, width, height, elapsedSeconds, { debug, scrollProgress });
      canvas.dataset.livingWeatherTime = elapsedSeconds.toFixed(1);
      canvas.dataset.livingWeatherFrames = `${frameCount}`;
      canvas.dataset.livingWeatherScroll = scrollProgress.toFixed(3);
      canvas.dataset.livingWeatherState = "running";
      canvas.dataset.livingWeatherDebug = debug ? "on" : "off";
      canvas.dataset.livingWeatherPolicy = "always-on";
    };

    const resize = () => {
      const rect = canvas.getBoundingClientRect();
      width = Math.max(1, rect.width);
      height = Math.max(1, rect.height);
      const devicePixelRatio = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.ceil(width * devicePixelRatio);
      canvas.height = Math.ceil(height * devicePixelRatio);
      canvas.dataset.livingWeatherSize = `${Math.round(width)}×${Math.round(height)}`;
      context.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
      paint(startTime ? (performance.now() - startTime) / 1000 : 0);
    };

    const tick = (now: number) => {
      if (!running) return;
      if (!startTime) startTime = now;
      frameCount += 1;
      paint((now - startTime) / 1000);
      frame = window.requestAnimationFrame(tick);
    };

    const observer = new ResizeObserver(resize);
    observer.observe(canvas);
    resize();
    frame = window.requestAnimationFrame(tick);

    return () => {
      running = false;
      window.cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, [debug]);

  return <canvas id="living-weather-canvas" ref={canvasRef} data-living-weather aria-hidden="true" className="living-weather-canvas" />;
}
