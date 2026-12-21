import type { MotionPlan } from "../liveMotion";

/** A scroll by the visitor this recently is theirs: the page keeps its hands off. */
export const SCROLL_QUIET_MS = 150;

export const SCROLL_INPUTS = ["pointerdown", "touchmove", "wheel", "keydown"] as const;

export const SCROLL_FRAMES_AFTER_SLIDE = 2;

/** The groups' rows and headings, and Farklar, each by a key that outlives a change of group. */
export function partsOf(groups: HTMLElement, after: HTMLElement | null): [string, HTMLElement][] {
  const parts: [string, HTMLElement][] = [];
  for (const row of groups.querySelectorAll<HTMLElement>("[data-live-row]")) {
    parts.push([`row:${row.dataset.liveRow}`, row]);
  }
  for (const heading of groups.querySelectorAll<HTMLElement>("[data-live-group]")) {
    parts.push([`group:${heading.dataset.liveGroup}`, heading]);
  }
  if (after !== null) parts.push(["after", after]);
  return parts;
}

export const topOf = (element: Element) => element.getBoundingClientRect().top;

/** Where each of the recap's names stands in it: across, and down, by element id. */
export function recapPlaces(recap: HTMLElement | null): Map<string, readonly [number, number]> {
  const places = new Map<string, readonly [number, number]>();
  if (recap === null) return places;
  const origin = recap.getBoundingClientRect();
  for (const item of recap.querySelectorAll<HTMLElement>("[data-live-recap-item]")) {
    const box = item.getBoundingClientRect();
    places.set(item.dataset.liveRecapItem ?? "", [box.left - origin.left, box.top - origin.top]);
  }
  return places;
}

/** The bottom of the phone's top bar, which covers the page under it; 0 without one. */
export function barBottom(): number {
  return document.querySelector("[data-phone-bar]")?.getBoundingClientRect().bottom ?? 0;
}

/** Nothing covers the page: a read's motion may be seen. */
export function pageClear(): boolean {
  return (
    document.visibilityState !== "hidden" &&
    document.querySelector("dialog[open], [aria-modal='true']") === null
  );
}

/** A newer read's plan, not the one drawn before (nor the same read given its duel later). */
export const newPlan = (plan: MotionPlan | null, before: MotionPlan | null): plan is MotionPlan =>
  plan !== null && plan.token !== before?.token;
