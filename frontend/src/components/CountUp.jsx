import React, { useEffect, useRef, useState } from "react";

// Numbers count up from 0 when they appear (skipped when the visitor prefers reduced motion).
export default function CountUp({ value, ms = 700 }) {
  const target = Number(value);
  const [shown, setShown] = useState(0);
  const raf = useRef(0);
  useEffect(() => {
    if (!Number.isFinite(target)) return;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) { setShown(target); return; }
    const start = performance.now();
    const tick = (now) => {
      const t = Math.min(1, (now - start) / ms);
      setShown(Math.round(target * (1 - Math.pow(1 - t, 3))));
      if (t < 1) raf.current = requestAnimationFrame(tick);
    };
    raf.current = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf.current);
  }, [target, ms]);
  return Number.isFinite(target) ? <>{shown}</> : <>{value}</>;
}
