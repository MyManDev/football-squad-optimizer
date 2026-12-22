import { useEffect, useState } from "react";
import { prefersReducedMotion, REDUCED_MOTION_QUERY } from "../../../design/motion";

/**
 * The reduced-motion preference as it is now, read again whenever the visitor changes it, so a
 * page left open follows the setting.
 */
export function useReducedMotion(): boolean {
  const [, changed] = useState(0);
  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return undefined;
    const query = window.matchMedia(REDUCED_MOTION_QUERY);
    const update = () => changed((count) => count + 1);
    query.addEventListener?.("change", update);
    return () => query.removeEventListener?.("change", update);
  }, []);
  return prefersReducedMotion();
}

/** Where focus goes when it was nowhere before a board or line came: the live score's heading. */
const FOCUS_HOME = ["[data-member-live-score] h2", "[data-live-head] h2", "main h1"];

/**
 * Gives focus back where it was before a board or line rose, when it is on the board as it
 * goes (a screen reader's double tap focuses a button even with tabIndex -1), so it never falls
 * to the page's body: where it was nowhere (a page opened at a replay's address), it goes to the
 * live score's heading, or the page's.
 */
export function giveBackFocus(owner: HTMLElement | null, before: Element | null): void {
  if (owner === null || !owner.contains(document.activeElement)) return;
  if (before instanceof HTMLElement && before.isConnected && before !== document.body) {
    before.focus({ preventScroll: true });
    return;
  }
  // In that order, not the document's: the page's h1 comes before the live score's heading.
  const home =
    FOCUS_HOME.map((selector) => document.querySelector<HTMLElement>(selector)).find(
      (found) => found !== null,
    ) ?? null;
  if (home === null) {
    (document.activeElement as HTMLElement | null)?.blur();
    return;
  }
  if (!home.hasAttribute("tabindex")) home.setAttribute("tabindex", "-1");
  home.focus({ preventScroll: true });
}
