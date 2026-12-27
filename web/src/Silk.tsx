import { useEffect, useRef } from "react";

// One bundle of threads for each phase. They start apart and become one strand.
const COLOURS = ["#7db4ff", "#4fd1b8", "#ffc145", "#f39ad4", "#c9e265"];
const THREADS = 16;

export function Silk() {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const element = canvas.current;
    const pen = element?.getContext("2d");
    if (!element || !pen) return;
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let frame = 0;
    let width = 0;
    let height = 0;

    const draw = (time: number) => {
      const t = time / 1000;
      pen.clearRect(0, 0, width, height);
      pen.globalCompositeOperation = "lighter";
      pen.lineWidth = 1;
      COLOURS.forEach((colour, b) => {
        pen.strokeStyle = colour;
        for (let i = 0; i < THREADS; i++) {
          const k = i / (THREADS - 1) - 0.5;
          pen.globalAlpha = 0.1 + 0.32 * (0.5 - Math.abs(k));
          pen.beginPath();
          for (let x = -20; x <= width + 20; x += 14) {
            const p = x / width;
            const open = (1 - Math.min(1, Math.max(0, p))) ** 1.5;
            const lane = (b - 2) * height * 0.2 * open;
            const wave =
              Math.sin(p * 5.5 + t * 0.22 + b * 1.25) * height * (0.05 + 0.13 * open) +
              Math.sin(p * 2.6 - t * 0.15 + b * 2.1 + k * 1.6) * height * 0.09 * (0.25 + open);
            const twist =
              Math.sin(p * 4.2 + t * 0.18 + b * 0.9) * k * height * (0.03 + 0.24 * open);
            pen.lineTo(x, height * 0.5 + lane + wave + twist);
          }
          pen.stroke();
        }
      });
      if (!still) frame = requestAnimationFrame(draw);
    };
    const resize = new ResizeObserver(() => {
      const scale = Math.min(devicePixelRatio, 2);
      width = element.clientWidth;
      height = element.clientHeight;
      element.width = width * scale;
      element.height = height * scale;
      pen.setTransform(scale, 0, 0, scale, 0, 0);
      cancelAnimationFrame(frame);
      draw(still ? 4000 : performance.now());
    });
    resize.observe(element);
    return () => {
      cancelAnimationFrame(frame);
      resize.disconnect();
    };
  }, []);
  return <canvas ref={canvas} className="silk" aria-hidden="true" />;
}
