import { useEffect, useRef } from "react";

/** How often the clock reports the time that passed, in milliseconds. */
export const CLOCK_STEP_MS = 100;

/**
 * Reports the time that passes while a question waits, in small steps, as the milliseconds
 * since the last report. The clock stands still while the tab is hidden: the time up to the
 * moment it was hidden is reported, and counting starts afresh when the tab is shown again.
 */
export function useQuestionClock(running: boolean, onElapsed: (elapsedMs: number) => void): void {
  const report = useRef(onElapsed);
  useEffect(() => {
    report.current = onElapsed;
  });
  useEffect(() => {
    if (!running) return;
    let timer: number | undefined;
    let last = 0;
    const step = () => {
      const now = Date.now();
      report.current(now - last);
      last = now;
    };
    const start = () => {
      if (timer !== undefined || document.visibilityState === "hidden") return;
      last = Date.now();
      timer = window.setInterval(step, CLOCK_STEP_MS);
    };
    const pause = () => {
      if (timer === undefined) return;
      step();
      window.clearInterval(timer);
      timer = undefined;
    };
    const onVisibility = () => {
      if (document.visibilityState === "hidden") pause();
      else start();
    };
    document.addEventListener("visibilitychange", onVisibility);
    start();
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      if (timer !== undefined) window.clearInterval(timer);
    };
  }, [running]);
}
