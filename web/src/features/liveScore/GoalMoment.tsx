/**
 * The GOL moment (the owner's Plan 1 of 2026-11-11): when a read brings a goal by one of the
 * member's players, the fourth official's board rises in the middle of the screen with the
 * shout in LED letters, the scorer on the green panel and the points in LED digits; for the
 * captain the digits show the goal's points, then the armband, then what the member receives.
 * The board goes down after a few seconds, or at once on a tap or Escape, and the points run
 * into the live score. An assist rises the same board with its own shout, and an automatic
 * substitution the board as it is meant; a card passes along a single LED line at the foot of
 * the screen. A pick the official scorer does not count raises nothing.
 *
 * The layer never holds the page: only the board takes taps, focus stays where it is, and a
 * status line says each moment once. The board stands inside the screen, clear of the live
 * score's head, and nothing plays while the opening cover, a dialog or a modal panel is up.
 * Under the reduced-motion preference nothing moves: one still line names the read's moments
 * and goes after a few seconds, or on a tap. Every duration is a `--motion-*` token's
 * (motion.ts) and every animation moves only transform and opacity.
 */

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useLanguage } from "../../i18n/context";
import { shownOnBoard, type BoardMoment } from "./boardMoments";
import styles from "./GoalMoment.module.css";
import { Board, SubstitutionBoard } from "./goalMoment/Board";
import { announcement, COPY } from "./goalMoment/copy";
import { useReducedMotion } from "./goalMoment/focus";
import { SmallLine, StillLine } from "./goalMoment/Lines";
import { usePageClear } from "./openingCover";

/** One moment on its way: its place among the read's big moments, and the stream it came in. */
interface Queued {
  moment: BoardMoment;
  order: string;
  source: string;
}

interface Batch {
  /** One stream per source (`live:`, `replay:`), so the two never stand for each other. */
  id: string;
  items: BoardMoment[];
}

interface LayerState {
  /** Every batch taken: a batch plays once, whichever stream the page shows in between. */
  taken: ReadonlySet<string>;
  /** The stream the page shows; a queued moment of another plays no more. */
  source: string | null;
  queue: Queued[];
  still: BoardMoment[] | null;
  /** The still line's revision: each read added to it gives it its full time again. */
  stillRevision: number;
  /** What the live region says: the moment playing, kept while a panel holds it back. */
  voice: { key: string | null; text: string };
  /**
   * Every moment said and not yet gone, by its stream and key (`saidKey`): each is said once,
   * on a board or on the still line, and leaves the set when its board or line goes.
   */
  said: ReadonlySet<string>;
  /** Moments that will not play (another stream, or turned into the still line), in order. */
  dropped: string[];
}

const sourceOf = (id: string) => id.split(":")[0] ?? "";

export function GoalMomentLayer({
  batch,
  source = batch === null ? "live" : sourceOf(batch.id),
  scoring = true,
  onLanded,
}: {
  batch: Batch | null;
  /**
   * Whether a moment's points run into the live score: not in the replay, whose finished week's
   * score already holds them.
   */
  scoring?: boolean;
  /**
   * The stream the page shows now (`live` or `replay`): when it changes, the other stream's
   * moments still queued play no more.
   */
  source?: string;
  /**
   * Told when a moment has played out: a goal's or assist's points have reached the live score
   * (or will not run there), a substitution's board or a card's line has gone, or the moment
   * will not play (another stream, or reduced motion turned on with it still queued).
   */
  onLanded?: (key: string) => void;
}) {
  const { language, locale } = useLanguage();
  const copy = COPY[language];
  const layer = useRef<HTMLDivElement>(null);
  // Nothing plays under the opening cover, a modal dialog or panel, or a cover over the page.
  const clear = usePageClear(layer);
  const reduce = useReducedMotion();
  const landed = useRef(onLanded);
  useEffect(() => {
    landed.current = onLanded;
  });
  const [state, setState] = useState<LayerState>({
    taken: new Set(),
    source: null,
    queue: [],
    still: null,
    stillRevision: 0,
    voice: { key: null, text: "" },
    said: new Set(),
    dropped: [],
  });
  // One pass over what changed, settled into one state for this render.
  let next = state;
  /** The still line's moments not said yet are said, and only they. */
  const sayOnStill = (moments: BoardMoment[]) => {
    const from = next.source ?? "live";
    const fresh = moments.filter((moment) => !next.said.has(saidKey(from, moment.key)));
    if (fresh.length === 0) return;
    const said = new Set(next.said);
    for (const moment of fresh) said.add(saidKey(from, moment.key));
    next = {
      ...next,
      said,
      voice: {
        key: `still:${next.stillRevision}`,
        text: fresh.map((moment) => announcement(moment, copy, locale)).join(". "),
      },
    };
  };
  // The page shows another stream: its queued moments go, and the page is told.
  if (source !== next.source) {
    const gone = next.queue.filter((queued) => queued.source !== source);
    // The still line of the stream left goes too; what was said of either is forgotten, so the
    // stream's moments are said again if it comes back.
    const goneStill = next.source === null ? [] : (next.still ?? []);
    const from = next.source ?? "live";
    next = {
      ...next,
      source,
      queue: next.queue.filter((queued) => queued.source === source),
      still: next.source === null ? next.still : null,
      said: without(next.said, [
        ...gone.map((queued) => saidKey(queued.source, queued.moment.key)),
        ...goneStill.map((moment) => saidKey(from, moment.key)),
      ]),
      voice: gone.length > 0 ? { key: null, text: "" } : next.voice,
      dropped: [...next.dropped, ...gone.map((queued) => queued.moment.key)],
    };
  }
  // A new read's moments join the queue once; under reduced motion they join the still line.
  if (batch !== null && !next.taken.has(batch.id)) {
    // Only what brings the member points: a reserve the scorer does not count raises nothing.
    const items = batch.items.filter(shownOnBoard);
    const bigs = items.filter((moment) => moment.size === "big").length;
    let big = 0;
    const queued = items.map((moment) => ({
      moment,
      order: moment.size === "big" && bigs > 1 ? `${++big}/${bigs}` : "",
      source: sourceOf(batch.id),
    }));
    const taken = new Set(next.taken).add(batch.id);
    next = reduce
      ? {
          ...next,
          taken,
          still: items.length > 0 ? [...(next.still ?? []), ...items] : next.still,
          stillRevision: items.length > 0 ? next.stillRevision + 1 : next.stillRevision,
        }
      : { ...next, taken, queue: [...next.queue, ...queued], still: null };
  }
  // Reduced motion turned on with moments still queued: they join the still line at once.
  if (reduce && next.queue.length > 0) {
    const moments = next.queue.map((queued) => queued.moment);
    next = {
      ...next,
      queue: [],
      still: [...(next.still ?? []), ...moments],
      stillRevision: next.stillRevision + 1,
      dropped: [...next.dropped, ...moments.map((moment) => moment.key)],
    };
  }
  // The still line's moments are said when it shows, not while a panel holds the page, where
  // nothing would be heard and the line would come later unsaid.
  if (clear && next.still !== null) sayOnStill(next.still);
  const playing = clear ? next.queue[0] : undefined;
  // Each moment is said once: when it starts, and not again if a panel held it back.
  if (playing !== undefined && next.voice.key !== playing.moment.key) {
    const key = playing.moment.key;
    const said = saidKey(playing.source, key);
    next = {
      ...next,
      said: new Set(next.said).add(said),
      voice: {
        key,
        text: next.said.has(said) ? next.voice.text : announcement(playing.moment, copy, locale),
      },
    };
  }
  if (next !== state) setState(next);
  // The page hears about the moments that will not play after this render, not during it.
  const told = useRef(0);
  useEffect(() => {
    const keys = state.dropped.slice(told.current);
    told.current = state.dropped.length;
    for (const key of keys) landed.current?.(key);
  }, [state.dropped]);
  // The moment that played goes by its key: a stream change may have put another at the head
  // while its board was still falling.
  const played = (key: string, from: string) =>
    setState((current) => ({
      ...current,
      queue: current.queue.filter((queued) => queued.moment.key !== key),
      said: without(current.said, [saidKey(from, key)]),
      voice: current.voice.key === key ? { key: null, text: "" } : current.voice,
    }));
  const spoken = next.voice.text;
  if (typeof document === "undefined") return null;
  return createPortal(
    <div ref={layer} className={styles.layer} lang={language} data-goal-moments>
      <p className="visually-hidden" role="status" aria-live="polite">
        {spoken}
      </p>
      {playing === undefined ? null : playing.moment.kind === "substitution" ? (
        <SubstitutionBoard
          key={playing.moment.key}
          moment={playing.moment}
          copy={copy}
          onLanded={(key) => landed.current?.(key)}
          onDone={() => played(playing.moment.key, playing.source)}
        />
      ) : playing.moment.size === "small" ? (
        <SmallLine
          key={playing.moment.key}
          moment={playing.moment}
          copy={copy}
          locale={locale}
          onLanded={(key) => landed.current?.(key)}
          onDone={() => played(playing.moment.key, playing.source)}
        />
      ) : (
        <Board
          key={playing.moment.key}
          queued={{ moment: playing.moment, order: playing.order }}
          copy={copy}
          locale={locale}
          scoring={scoring}
          onLanded={(key) => landed.current?.(key)}
          onDone={() => played(playing.moment.key, playing.source)}
        />
      )}
      {next.still !== null && clear ? (
        <StillLine
          key={next.stillRevision}
          moments={next.still}
          copy={copy}
          locale={locale}
          onDone={() =>
            setState((current) => ({
              ...current,
              still: null,
              said: without(
                current.said,
                (current.still ?? []).map((moment) =>
                  saidKey(current.source ?? "live", moment.key),
                ),
              ),
              voice: current.voice.key?.startsWith("still:")
                ? { key: null, text: "" }
                : current.voice,
            }))
          }
        />
      ) : null}
    </div>,
    document.body,
  );
}

/** A moment said, by its stream and key: a replay's key and a live read's may be the same. */
function saidKey(source: string, key: string): string {
  return `${source}:${key}`;
}

/** The set without `keys`. */
function without(set: ReadonlySet<string>, keys: readonly string[]): ReadonlySet<string> {
  if (!keys.some((key) => set.has(key))) return set;
  const rest = new Set(set);
  for (const key of keys) rest.delete(key);
  return rest;
}
