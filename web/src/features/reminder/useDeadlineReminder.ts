import { useCallback, useEffect, useState, useSyncExternalStore } from "react";

import { reminderSupport, type ReminderBrowser, type ReminderTarget } from "./deadlineReminder";
import { reminderStore, sharedPageBrowser, type News } from "./reminderStore";

/**
 * Where the reminder stands for this browser: not yet known, a browser that cannot hold one,
 * a permission refused, off, on, or changing.
 */
export type ReminderState = "unknown" | "unsupported" | "denied" | "off" | "on" | "busy";

/**
 * The reminder in this browser. Every reader shares one state (reminderStore.ts), read from
 * the browser's own subscription when the reader appears and again each time the page comes
 * back into view, so a member who turned the reminder on earlier, or a moment ago in another
 * switch, sees it on. `enable` asks the browser's permission and subscribes for `target`;
 * `disable` drops the subscription; a refusal leaves the state as it was. `target` null gives
 * "unknown" and does nothing.
 */
export function useDeadlineReminder(
  target: ReminderTarget | null,
  browser?: ReminderBrowser,
): { state: ReminderState; enable(): void; disable(): void } {
  const page = browser ?? sharedPageBrowser();
  const store = reminderStore(page);
  const held = useSyncExternalStore(store.subscribe, store.held);
  // The browser's permission changes without an event; coming back into view looks again.
  const [, look] = useState(0);
  const support = reminderSupport(page);
  const shown = target !== null;
  const readable = shown && support === "available";

  useEffect(() => {
    if (readable) store.read();
  }, [readable, store]);

  useEffect(() => {
    if (!shown) return;
    const again = () => {
      if (document.visibilityState !== "visible") return;
      look((count) => count + 1);
      if (reminderSupport(page) === "available") store.read();
    };
    document.addEventListener("visibilitychange", again);
    return () => document.removeEventListener("visibilitychange", again);
  }, [shown, page, store]);

  const state: ReminderState = !shown
    ? "unknown"
    : support !== "available"
      ? support
      : (held ?? "unknown");

  const enable = useCallback(() => {
    if (target !== null) store.enable(target);
  }, [target, store]);
  const disable = useCallback(() => store.disable(), [store]);

  return { state, enable, disable };
}

/**
 * The squad news in this browser (ADR 0013, amendment of 2026-12-23): hidden while the reminder
 * is not on, since it rides on the reminder's subscription; off, on or changing once it is.
 * `toggle` asks for the news or stops it.
 */
export function useSquadNews(
  target: ReminderTarget | null,
  browser?: ReminderBrowser,
): { state: "hidden" | News; toggle(): void } {
  const page = browser ?? sharedPageBrowser();
  const store = reminderStore(page);
  const held = useSyncExternalStore(store.subscribe, store.held);
  const news = useSyncExternalStore(store.subscribe, store.news);
  const state = target === null || held !== "on" ? "hidden" : news;
  const toggle = useCallback(() => {
    if (target !== null && news !== "busy") store.setNews(target, news === "off");
  }, [target, store, news]);
  return { state, toggle };
}
