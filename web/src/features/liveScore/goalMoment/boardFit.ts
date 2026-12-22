import { MOTION_EASE, MOTION_MS } from "../../../design/motion";
import styles from "../GoalMoment.module.css";
import { MOMENT_TIMING } from "../goalMomentTiming";

const EASE = `cubic-bezier(${MOTION_EASE.join(", ")})`;

/** The flex gap beside the order (var(--space-2)), and the smallest LED letters. */
const FIT_GAP = 8;

const LED_MIN = 30;

/** The smallest a player's name stands on a board, beside its 26 px. */
const NAME_MIN = 18;

/** The room a board keeps from the screen's edges, the phone bar and the live score. */
const EDGE = 12;

/** The smallest a board stands to fit a short screen or a small room, its words still read. */
const MIN_SCALE = 0.45;

/**
 * Where a board stands: 38% down the screen, wholly inside it and below the phone bar, and
 * clear of the live score's head (its refresh button and total) while that is in view, so a
 * tap meant for the button reaches it and the points have somewhere to run. Where no place
 * holds it whole beside them, it stands smaller in the largest room they leave (down to
 * MIN_SCALE), and failing that keeps at least the refresh button clear, smaller if it must.
 * Beside a sidebar it stands over the page's own column, not the middle of the window.
 */
export function placeBoard(place: HTMLElement | null, board: HTMLElement | null): void {
  if (place === null || board === null) return;
  // Each placing starts from the stylesheet's, so a turned phone or a closed sidebar leaves
  // nothing of the place before.
  place.style.left = "";
  place.style.right = "";
  place.style.transform = "";
  const column = document.getElementById("main")?.getBoundingClientRect();
  if (column !== undefined && column.left > EDGE && column.width > 0) {
    place.style.left = `${Math.round(column.left + EDGE)}px`;
    place.style.right = `${Math.round(Math.max(EDGE, window.innerWidth - column.right + EDGE))}px`;
  }
  const view = window.innerHeight;
  // Below the phone bar, and below the section strip pinned under it while that is shown.
  let cover = 0;
  const bar = document.querySelector("[data-phone-bar]")?.getBoundingClientRect();
  if (bar !== undefined && bar.height > 0) cover = bar.bottom;
  const strip = document.querySelector("[data-pinned-strip]");
  if (strip !== null && strip.closest("[data-shown]") !== null) {
    const pinned = strip.getBoundingClientRect();
    if (pinned.height > 0) cover = Math.max(cover, pinned.bottom);
  }
  const ceiling = cover + EDGE;
  // A board taller than the room below the bars (a phone on its side) stands smaller, whole.
  const natural = board.offsetHeight;
  const room = view - ceiling - EDGE;
  const scale = natural > room && natural > 0 ? Math.max(MIN_SCALE, room / natural) : 1;
  if (scale < 1) place.style.transform = `scale(${scale.toFixed(3)})`;
  // The board's height on the screen, before any turn of its rise.
  const height = natural * scale;
  const floor = Math.max(ceiling, view - height - EDGE);
  let top = Math.min(Math.max(Math.round(view * 0.38), ceiling), floor);
  const over = (at: number, low: number, high: number) => high > at && low < at + height;
  const total = document.querySelector("[data-live-total]");
  const card = total?.closest("[data-live-head], [data-member-live-score]");
  // The score's head, from its top to the total's foot, while it is in view.
  let head: { from: number; to: number } | null = null;
  if (total && card) {
    const from = card.getBoundingClientRect().top;
    const to = total.getBoundingClientRect().bottom;
    if (to > 0 && from < view) head = { from, to };
  }
  if (head !== null && over(top, head.from, head.to)) {
    if (head.to + EDGE <= floor) top = head.to + EDGE;
    else if (head.from - EDGE - height >= ceiling) top = head.from - EDGE - height;
    else {
      // No room for the board beside the head: it keeps the refresh button clear if it can.
      const button = card?.querySelector("[data-live-refresh]")?.getBoundingClientRect();
      const clear = [floor, ceiling].find(
        (at) => button === undefined || !over(at, button.top, button.bottom),
      );
      if (clear !== undefined) top = clear;
    }
  }
  // What the board keeps clear while it is in view: the head and every refresh button.
  const buttons: Band[] = [];
  // A refresh button outside the head (LIVE's, under the rival on a phone) is kept clear too,
  // without standing over the head again.
  for (const node of document.querySelectorAll("[data-live-refresh]")) {
    const button = node.getBoundingClientRect();
    if (button.height === 0 || button.bottom < 0 || button.top > view) continue;
    buttons.push({ from: button.top, to: button.bottom });
    if (card?.contains(node)) continue;
    if (!over(top, button.top, button.bottom)) continue;
    const places = [button.bottom + EDGE, button.top - EDGE - height, floor, ceiling];
    const clear = places.find(
      (at) =>
        at >= ceiling &&
        at <= floor &&
        !over(at, button.top, button.bottom) &&
        (head === null || !over(at, head.from, head.to)),
    );
    if (clear !== undefined) top = clear;
  }
  // No place holds the board whole beside them (a small phone on its side): it stands smaller in
  // the largest room they leave, or failing that in the largest room the refresh buttons alone
  // leave, if that room holds it at MIN_SCALE of its size or more.
  const kept = head === null ? buttons : [head, ...buttons];
  const covers = (bands: readonly Band[]) => bands.some((band) => over(top, band.from, band.to));
  if (covers(kept)) {
    for (const bands of covers(buttons) ? [kept, buttons] : [kept]) {
      const free = largestRoom(ceiling, view - EDGE, bands);
      const fit = free === null ? 0 : Math.min(scale, (free.to - free.from) / natural);
      if (free !== null && fit >= MIN_SCALE) {
        place.style.transform = fit < 1 ? `scale(${fit.toFixed(3)})` : "";
        top = free.from;
        break;
      }
    }
  }
  place.style.top = `${Math.round(top)}px`;
}

/** A stretch of the screen from top to bottom. */
interface Band {
  from: number;
  to: number;
}

/** The tallest stretch between `from` and `to` that none of `kept` (with EDGE round each) covers. */
function largestRoom(from: number, to: number, kept: readonly Band[]): Band | null {
  const rooms: Band[] = [];
  let cursor = from;
  for (const band of [...kept].sort((a, b) => a.from - b.from)) {
    rooms.push({ from: cursor, to: Math.min(to, band.from - EDGE) });
    cursor = Math.max(cursor, band.to + EDGE);
  }
  rooms.push({ from: cursor, to });
  let best: Band | null = null;
  for (const room of rooms) {
    if (room.to > room.from && (best === null || room.to - room.from > best.to - best.from)) {
      best = room;
    }
  }
  return best;
}

/**
 * Fits a standing board's LED words and places it again whenever the screen or the page's
 * column changes (a phone turned, the iOS bars shown or hidden, the sidebar opened or closed),
 * so it never stays outside the screen or wider than it; the returned cleanup stops it.
 */
export function keepPlaced(
  place: { current: HTMLElement | null },
  board: { current: HTMLElement | null },
  refit: () => void,
) {
  return keepWatching(() => {
    refit();
    placeBoard(place.current, board.current);
  });
}

/**
 * Runs `again` whenever the screen or the page's column changes: the window or the visual
 * viewport resized, the column resized, or a transition on the page ended (the sidebar opening or
 * closing moves the column without resizing it). The returned cleanup stops it.
 */
export function keepWatching(again: () => void): () => void {
  window.addEventListener("resize", again);
  window.visualViewport?.addEventListener("resize", again);
  document.addEventListener("transitionend", again);
  const column = document.getElementById("main");
  const watch =
    column !== null && typeof ResizeObserver === "function" ? new ResizeObserver(again) : null;
  if (column !== null) watch?.observe(column);
  return () => {
    window.removeEventListener("resize", again);
    window.visualViewport?.removeEventListener("resize", again);
    document.removeEventListener("transitionend", again);
    watch?.disconnect();
  };
}

/** A line's sides: over the page's own column beside a sidebar, as a board stands. */
export function placeAcross(line: HTMLElement | null): void {
  if (line === null) return;
  line.style.left = "";
  line.style.right = "";
  const column = document.getElementById("main")?.getBoundingClientRect();
  if (column === undefined || column.left <= EDGE || column.width <= 0) return;
  line.style.left = `${Math.round(column.left + EDGE)}px`;
  line.style.right = `${Math.round(Math.max(EDGE, window.innerWidth - column.right + EDGE))}px`;
}

/**
 * Fits LED letters to their room at one size, never under the smallest LED size. With
 * `beside`, the order chip next to the letters keeps its room.
 */
export function fitLed(
  letters: HTMLElement | null,
  room: HTMLElement | null,
  beside: boolean,
): void {
  if (letters === null || room === null) return;
  letters.style.fontSize = "";
  const chip = beside ? (letters.nextElementSibling as HTMLElement | null) : null;
  const free = room.clientWidth - (chip === null ? 0 : chip.offsetWidth + FIT_GAP);
  if (free > 0 && letters.scrollWidth > free) {
    const size = parseFloat(getComputedStyle(letters).fontSize);
    letters.style.fontSize = `${Math.max(LED_MIN, Math.floor((size * free) / letters.scrollWidth))}px`;
  }
}

/**
 * Fits each player's name on a board (`data-board-name`) so it breaks only between words or
 * after a hyphen: a name with a word longer than its line stands smaller, never under
 * NAME_MIN, and only below that breaks inside the word.
 */
export function fitNames(board: HTMLElement | null): void {
  board?.querySelectorAll<HTMLElement>("[data-board-name]").forEach((name) => {
    name.style.fontSize = "";
    name.style.overflowWrap = "normal";
    // The captain's chip and the gap before it keep their size whatever the name's.
    const chip = name.querySelector<HTMLElement>("[data-board-chip]");
    const fixed = chip === null ? 0 : chip.offsetWidth + FIT_GAP;
    const free = name.clientWidth - fixed;
    const need = name.scrollWidth - fixed;
    if (free > 0 && need > free) {
      const size = parseFloat(getComputedStyle(name).fontSize);
      name.style.fontSize = `${Math.max(NAME_MIN, Math.floor((size * free) / need))}px`;
    }
    name.style.overflowWrap = "";
  });
}

/**
 * Runs `fit` now and again once the page's fonts have loaded, since a Turkish letter's face
 * (İ, Ğ, Ş) can arrive after the first fit; the returned cleanup cancels the second run.
 */
export function fitNowAndOnFonts(fit: () => void): () => void {
  fit();
  let mounted = true;
  // Absent where the page has no font loading (the tests' document).
  document.fonts?.ready.then(
    () => {
      if (mounted) fit();
    },
    () => undefined,
  );
  return () => {
    mounted = false;
  };
}

export function animate(
  element: Element | null,
  frames: Keyframe[],
  duration: number,
  extra: KeyframeAnimationOptions = {},
): Animation | null {
  if (element === null || typeof (element as HTMLElement).animate !== "function") return null;
  return (element as HTMLElement).animate(frames, {
    duration,
    easing: EASE,
    fill: "both",
    ...extra,
  });
}

/** The points run from the board's digits into the live score, which then pops once. */
export function run(
  from: HTMLElement | null,
  points: string | null,
  onLanded: () => void,
): boolean {
  const target = document.querySelector<HTMLElement>("[data-live-total]");
  if (from === null || target === null || points === null) return false;
  const start = from.getBoundingClientRect();
  const end = target.getBoundingClientRect();
  if (end.bottom < 0 || end.top > window.innerHeight || typeof from.animate !== "function") {
    return false;
  }
  const chip = document.createElement("span");
  chip.className = styles.runner!;
  chip.textContent = points;
  chip.setAttribute("aria-hidden", "true");
  document.body.append(chip);
  // The chip starts centred on the digits and ends centred on the score.
  const size = chip.getBoundingClientRect();
  const fromX = start.left + start.width / 2;
  const fromY = start.top + start.height / 2;
  chip.style.left = `${fromX - size.width / 2}px`;
  chip.style.top = `${fromY - size.height / 2}px`;
  const dx = end.left + end.width / 2 - fromX;
  const dy = end.top + end.height / 2 - fromY;
  chip
    .animate(
      [
        { transform: "translate(0, 0) scale(1)", opacity: 1 },
        { transform: `translate(${dx}px, ${dy}px) scale(0.55)`, opacity: 0.85 },
      ],
      { duration: MOMENT_TIMING.run, easing: EASE, fill: "forwards" },
    )
    .finished.then(
      () => {
        chip.remove();
        onLanded();
        animate(
          target,
          [
            { transform: "scale(1)" },
            { transform: "scale(1.12)", offset: 0.5 },
            { transform: "scale(1)" },
          ],
          MOTION_MS.data,
          { fill: "none" },
        );
      },
      () => {
        chip.remove();
        onLanded();
      },
    );
  return true;
}
