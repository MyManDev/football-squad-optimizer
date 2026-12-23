import { Component, createRef, type ReactNode, type RefObject } from "react";
import {
  APPEAR,
  LIVE_EASE,
  claimMotion,
  holdRow,
  lightRow,
  motionTimes,
  playRow,
  type MotionGate,
  type MotionPlan,
  type MotionTimes,
  type RowMotion,
} from "../liveMotion";
import { keepBy, readingAnchors, type Place } from "../livePlace";
import {
  SCROLL_FRAMES_AFTER_SLIDE,
  SCROLL_INPUTS,
  SCROLL_QUIET_MS,
  barBottom,
  newPlan,
  pageClear,
  partsOf,
  recapPlaces,
  topOf,
} from "./flowGeometry";

interface FlowRefs {
  recap: RefObject<HTMLElement | null>;
  groups: RefObject<HTMLDivElement | null>;
  after: RefObject<HTMLDetailsElement | null>;
}

interface FlowProps {
  plan: MotionPlan | null;
  gate: MotionGate;
  locale: string;
  /** The recap's items, in order: a change in them may move what stands below. */
  recapKey: string;
  children: (refs: FlowRefs) => ReactNode;
}

interface FlowSnapshot {
  /** Where the groups' top stood on the screen before the change, and the phone bar's bottom. */
  groupsTop: number;
  barBottom: number;
  /** What the visitor may be reading, likeliest first (`readingAnchors`). */
  anchors: Place[];
  /** On a read: each row's, heading's and Farklar's top on the screen before the change. */
  places: Map<string, number> | null;
  recapKey: string;
  /** Where each of the recap's names stood in it before the change. */
  recapPlaces: Map<string, readonly [number, number]>;
}

/** A row's own changes for a plan drawn while the page waited, held at their first frame. */
interface HeldRow {
  row: HTMLElement;
  motion: RowMotion;
  animations: Animation[];
}

/**
 * The recap, the groups and, on one column, Farklar below them: the one place that sees them
 * both before and after a change.
 *
 * - Where the visitor reads past the groups' top, the part they read stays where it was on the
 *   screen, whatever changed above it (the recap, a group that came or went, a row that grew):
 *   the page scrolls by the change, under reduced motion too, unless the visitor scrolled it in
 *   the last moment.
 * - A read drawn slides every row, heading and Farklar from where it stood to its new place,
 *   the rows over the headings they cross (a new heading comes into view); where the groups'
 *   top is in sight and the recap above it changed, the groups glide from where they stood,
 *   and what the recap gained comes into view. A look's clearing of the recap jumps.
 * - It plays the rows' own changes for the read (`playRow`), once; drawn while the page waits
 *   (the opening cover, a hidden tab), they are held at their first frame until it is seen.
 */
export class LiveFlow extends Component<FlowProps> {
  // Not `refs`: React keeps a field of that name on every class component.
  private readonly parts: FlowRefs = {
    recap: createRef(),
    groups: createRef(),
    after: createRef(),
  };
  /** The plan whose rows this part has taken: its own remount plays them no second time. */
  private played: string | null = null;
  private held: HeldRow[] = [];
  private heldTimes: MotionTimes | null = null;
  /** The reads whose slides run: the last to end takes off what they put on the groups. */
  private sliding = 0;
  private scrolledAt = Number.NEGATIVE_INFINITY;
  private ownScroll = false;
  private scrollSettlement: number | null = null;

  private readonly cancelScrollSettlement = () => {
    if (this.scrollSettlement !== null) window.cancelAnimationFrame(this.scrollSettlement);
    this.scrollSettlement = null;
  };

  private readonly onScroll = () => {
    if (this.ownScroll) {
      this.ownScroll = false;
      return;
    }
    this.scrolledAt = performance.now();
  };

  componentDidMount() {
    window.addEventListener("scroll", this.onScroll, { passive: true });
    for (const input of SCROLL_INPUTS) {
      window.addEventListener(input, this.cancelScrollSettlement, { capture: true, passive: true });
    }
    this.decorate();
  }

  componentWillUnmount() {
    window.removeEventListener("scroll", this.onScroll);
    for (const input of SCROLL_INPUTS) {
      window.removeEventListener(input, this.cancelScrollSettlement, true);
    }
    this.cancelScrollSettlement();
    this.drop();
  }

  getSnapshotBeforeUpdate(previous: FlowProps): FlowSnapshot | null {
    const groups = this.parts.groups.current;
    if (groups === null) return null;
    const { plan, gate } = this.props;
    const read = newPlan(plan, previous.plan);
    const bar = barBottom();
    const groupsTop = topOf(groups);
    const tops = partsOf(groups, this.parts.after.current).map(
      ([part, element]) => [part, topOf(element)] as const,
    );
    // A row the read takes to another group is not what the visitor goes on reading.
    const anchors = readingAnchors(
      tops,
      bar,
      groupsTop,
      (part) =>
        read && part.startsWith("row:") && plan.rows.get(Number(part.slice(4)))?.moved === true,
    );
    return {
      groupsTop,
      barBottom: bar,
      anchors,
      places: read && gate === "open" ? new Map(tops) : null,
      recapKey: previous.recapKey,
      recapPlaces: recapPlaces(this.parts.recap.current),
    };
  }

  componentDidUpdate(previous: FlowProps, _state: unknown, snapshot: FlowSnapshot | null) {
    const { plan, gate } = this.props;
    const groups = this.parts.groups.current;
    const read = newPlan(plan, previous.plan);
    if (read) this.cancelScrollSettlement();
    if (snapshot !== null && groups !== null) {
      const parts = partsOf(groups, this.parts.after.current);
      // Where everything stands after the change, before the page moves anything.
      const now = new Map(parts.map(([part, element]) => [part, topOf(element)]));
      const groupsNow = topOf(groups);
      // A render during the slides sees animated positions. The current read already
      // owns its original anchor until the slides settle or the visitor moves the page.
      const preservePlace =
        this.scrollSettlement === null &&
        performance.now() - this.scrolledAt >= SCROLL_QUIET_MS &&
        snapshot.anchors.some(({ part }) => now.has(part));
      const scrolled = preservePlace ? this.keep(snapshot, now) : 0;
      const times = read && gate === "open" && pageClear() ? motionTimes(groups) : null;
      let glide = 0;
      if (times !== null && scrolled === 0 && snapshot.groupsTop > snapshot.barBottom) {
        glide = snapshot.groupsTop - groupsNow;
        if (Math.abs(glide) < 1) glide = 0;
        else {
          groups.animate(
            [{ transform: `translateY(${glide}px)` }, { transform: "translateY(0px)" }],
            { duration: times.data, easing: LIVE_EASE },
          );
        }
      }
      if (times !== null && snapshot.places !== null) {
        const settledScroll = window.scrollY;
        const slides = this.slide(groups, parts, snapshot.places, now, scrolled, glide, times);
        // The browser can already have aligned the anchor before `keep` runs.
        if (preservePlace && slides) this.settleScroll(settledScroll, times.data);
      }
      if (times !== null && snapshot.recapKey !== this.props.recapKey) {
        this.reveal(snapshot.recapKey, snapshot.recapPlaces, times);
      }
    }
    if (plan?.token !== previous.plan?.token || previous.gate !== gate) this.decorate();
  }

  /**
   * The part the visitor reads stays where it was: the page scrolls by how far it moved.
   * Returns how far the page scrolled.
   */
  private keep(snapshot: FlowSnapshot, now: Map<string, number>): number {
    const by = keepBy(snapshot.anchors, now);
    if (by === 0) return 0;
    const from = window.scrollY;
    this.ownScroll = true;
    window.scrollBy({ top: by, left: 0, behavior: "instant" });
    const moved = window.scrollY - from;
    if (moved === 0) this.ownScroll = false;
    return moved;
  }

  /**
   * WebKit can change scrollable overflow at any point during the row transforms.
   * Check through the slides and their final paint. Visitor input cancels the check.
   */
  private settleScroll(top: number, duration: number) {
    let finish: number | undefined;
    let framesLeft = SCROLL_FRAMES_AFTER_SLIDE;
    const check = (time: number) => {
      this.scrollSettlement = null;
      if (!pageClear()) return;
      finish ??= time + duration;
      const from = window.scrollY;
      if (Math.abs(from - top) >= 1) {
        this.ownScroll = true;
        window.scrollTo({ top, left: 0, behavior: "instant" });
        if (window.scrollY === from) this.ownScroll = false;
      }
      if (time >= finish) framesLeft -= 1;
      if (framesLeft > 0) this.scrollSettlement = window.requestAnimationFrame(check);
    };
    this.scrollSettlement = window.requestAnimationFrame(check);
  }

  /**
   * Each row, heading and Farklar slides from where it stood on the screen to its new place,
   * the page's scroll and the groups' glide taken into account; a new heading comes into view.
   * While they slide, the rows pass over the headings that cross them, and a row that changes
   * group over the rows it crosses; nothing of it stays once they have all ended.
   */
  private slide(
    groups: HTMLElement,
    parts: [string, HTMLElement][],
    before: Map<string, number>,
    now: Map<string, number>,
    scrolled: number,
    glide: number,
    times: MotionTimes,
  ): boolean {
    const plan = this.props.plan;
    const slides: Animation[] = [];
    for (const [part, element] of parts) {
      const was = before.get(part);
      if (was === undefined) {
        if (part.startsWith("group:")) {
          element.animate(APPEAR, { duration: times.data, easing: LIVE_EASE });
        }
        continue;
      }
      // Farklar stands outside the groups, so their glide does not carry it.
      const shift = was - now.get(part)! + scrolled - (part === "after" ? 0 : glide);
      if (Math.abs(shift) < 1) continue;
      slides.push(
        element.animate(
          [{ transform: `translateY(${shift}px)` }, { transform: "translateY(0px)" }],
          { duration: times.data, easing: LIVE_EASE },
        ),
      );
      if (part.startsWith("row:") && plan?.rows.get(Number(part.slice(4)))?.moved) {
        element.dataset.liveCrossing = "";
      }
    }
    if (slides.length === 0) return false;
    groups.dataset.liveSliding = "";
    const run = (this.sliding += 1);
    const ended = () => {
      if (run !== this.sliding) return;
      delete groups.dataset.liveSliding;
      for (const row of groups.querySelectorAll<HTMLElement>("[data-live-crossing]")) {
        delete row.dataset.liveCrossing;
      }
    };
    void Promise.allSettled(slides.map((slide) => slide.finished)).then(ended);
    return true;
  }

  /**
   * What the recap gained comes into view once what stood there has slid away: a recap that was
   * not there comes in whole, its heading with its names; one that was, the names it gained and
   * those it moved along its line together, so none stands alone in a new place meanwhile.
   */
  private reveal(
    before: string,
    places: Map<string, readonly [number, number]>,
    times: MotionTimes,
  ) {
    const recap = this.parts.recap.current;
    if (recap === null) return;
    const timing = {
      duration: times.ui,
      delay: times.ui,
      easing: LIVE_EASE,
      fill: "backwards" as const,
    };
    if (before === "") {
      recap.animate(APPEAR, timing);
      return;
    }
    const now = recapPlaces(recap);
    for (const item of recap.querySelectorAll<HTMLElement>("[data-live-recap-item]")) {
      const was = places.get(item.dataset.liveRecapItem ?? "");
      const at = now.get(item.dataset.liveRecapItem ?? "");
      const moved =
        was === undefined ||
        at === undefined ||
        Math.abs(was[0] - at[0]) >= 1 ||
        Math.abs(was[1] - at[1]) >= 1;
      if (moved) item.animate(APPEAR, timing);
    }
  }

  /**
   * The rows' own changes for the plan drawn: once, by whichever part takes the plan first, so
   * a remount after the 1024 px turn plays nothing again. While the page waits (the opening
   * cover, a hidden tab) they are held at their first frame, and play once it is seen.
   */
  private decorate() {
    const { plan, gate, locale } = this.props;
    const groups = this.parts.groups.current;
    const key = plan === null ? null : `${plan.token}:rows`;
    // Rows held for a plan no longer drawn take their end at once.
    if (this.played !== key) this.drop();
    if (plan === null || key === null || groups === null) return;
    if (this.played === key) {
      if (gate === "open") this.release(locale);
      return;
    }
    if (!claimMotion(key)) return;
    this.played = key;
    const times = motionTimes(groups);
    if (times === null || (gate === "open" && !pageClear())) return;
    for (const [id, motion] of plan.rows) {
      const row = groups.querySelector<HTMLElement>(`[data-live-row='${id}']`);
      if (row === null) continue;
      if (gate === "open") playRow(row, motion, times, locale);
      else this.held.push({ row, motion, animations: holdRow(row, motion, times, locale) });
    }
    this.heldTimes = times;
  }

  /** The rows held while the page waited play now it is seen; under a dialog they just end. */
  private release(locale: string) {
    const { held, heldTimes: times } = this;
    this.held = [];
    if (times === null) return;
    const clear = pageClear();
    for (const { row, motion, animations } of held) {
      // One its figure stopped meanwhile (written again, in another language) stays stopped.
      for (const animation of animations) {
        if (animation.playState !== "paused") continue;
        if (clear) animation.play();
        else animation.finish();
      }
      if (clear) lightRow(row, motion, times, locale);
    }
  }

  /** Held rows that will not play take their end state. */
  private drop() {
    for (const { animations } of this.held) {
      for (const animation of animations) animation.cancel();
    }
    this.held = [];
  }

  render() {
    return this.props.children(this.parts);
  }
}
