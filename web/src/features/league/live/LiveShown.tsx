import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useShellLayout } from "../../../design/shell/layout";
import { useCoverGone } from "../../liveScore/openingCover";
import { lookedAt, recapItems, type LiveBoard } from "./liveBoard";
import { type LiveLight } from "./liveLight";
import { keepLook } from "./liveLooks";
import { lookKey, sameDuel, type MotionGate } from "./liveMotion";
import type { Told } from "./liveTold";
import { duelLate, duelLook, heldRival, tell, toldAtOpen } from "./liveTold";
import { LiveView, type LiveRivalView } from "./LiveView";
import { useTabShown } from "./useTabShown";

/**
 * The board as it is shown. Its own part, so it takes the page's board, the hold and the
 * moments' wait once all three have settled for a read: while the GOL board brings a read's
 * moments, everything (the rows, the counts, the recap, the rival's side and the duel) stays as
 * the read before left it, so nothing moves or jumps under the board, and Canlı puan stands at
 * that read's total plus what the moments that have landed brought. The duel is drawn from that
 * one read whole (its Fark, its ends, Toplam fark and Farklar), so nothing in it disagrees.
 *
 * Each newer board drawn is told against the one before (`tell`): what it adds to the recap,
 * and how it moves (`liveMotion.ts`), which waits for the opening cover to go. What was drawn is
 * kept as the visitor's last look of the week (`liveLooks.ts`).
 */
export function LiveShown({
  entryId,
  board,
  brought,
  waiting,
  team,
  own,
  rival,
  refreshing,
  reading,
  refresh,
  wide,
  windowOpen,
  windowKnown,
  light,
}: {
  /** The member the page is for. */
  entryId: number;
  board: LiveBoard;
  brought: number;
  waiting: boolean;
  team: string;
  own: boolean;
  rival: LiveRivalView | null;
  refreshing: boolean;
  /** A read is on its way: a refresh, or a followed one. */
  reading: boolean;
  refresh: () => void;
  wide: boolean;
  /** The follow window of the member's matches is open. */
  windowOpen: boolean;
  /**
   * The window is told from the reads' own matches: on a first read they come a render after
   * its board, and until then the window may stand closed.
   */
  windowKnown: boolean;
  light: LiveLight;
}) {
  const rivalBoard = rival?.board ?? null;
  const rivalDuel = rival?.duel ?? null;
  const rivalId = rival?.entryId ?? null;
  const [settled, setSettled] = useState({ board, rivalBoard, rivalDuel, rivalId });
  if (
    !waiting &&
    (board !== settled.board ||
      rivalBoard !== settled.rivalBoard ||
      rivalDuel !== settled.rivalDuel ||
      rivalId !== settled.rivalId)
  ) {
    setSettled({ board, rivalBoard, rivalDuel, rivalId });
  }
  const holding = waiting && settled.board.gameweek === board.gameweek;
  const drawn = holding ? settled.board : board;
  const drawnRival = useMemo(
    () => (rival === null || !holding ? rival : heldRival(rival, settled)),
    [rival, holding, settled],
  );
  const gained = holding ? brought : 0;
  const drawnDuel = duelLook(drawn, drawnRival);
  // A read's motion waits for the page to be seen: the opening cover gone and the tab in view.
  const coverGone = useCoverGone();
  const tabInView = useTabShown();
  const gate: MotionGate = coverGone && tabInView ? "open" : "wait";

  // What the reads since the visitor last looked brought the member: each newer board adds
  // to it, and Yenile or a return to the page (the visitor looking again) clears it. A look
  // clears it with the first newer board drawn after it, or, where no read is on its way, at
  // once: the recap changes once for a look, never under the board.
  const [told, setTold] = useState<Told>(() => toldAtOpen(drawn));
  const [lookLater, setLookLater] = useState(false);
  if (drawn !== told.board) {
    const newer =
      told.board === null ||
      lookKey(drawn) !== lookKey(told.board) ||
      Date.parse(drawn.sourceTime) > Date.parse(told.board.sourceTime);
    const clear = lookLater && !holding && (newer || !reading);
    if (clear) setLookLater(false);
    setTold((current) => tell(current, drawn, drawnDuel, clear));
  } else if (lookLater && !holding && !reading) {
    setLookLater(false);
    setTold((current) => ({ ...current, recap: lookedAt(current.recap) }));
  } else if (!holding && told.look !== null && !sameDuel(told.look.rival, drawnDuel)) {
    // The duel drawn changed without a read (the rival's first read, another rival): the next
    // read moves the duel from where it now stands. The first duel drawn for the read the plan
    // moves, late, moves with it; another rival never does.
    setTold((current) =>
      current.look === null
        ? current
        : {
            ...current,
            look: { ...current.look, rival: drawnDuel },
            plan: current.look.rival === null ? duelLate(current, drawnDuel) : current.plan,
          },
    );
  }
  const look = useCallback(() => setLookLater(true), [setLookLater]);
  // A board drawn while the tab was hidden has not been seen: coming back to it is its first
  // sight, not a look again, so the recap stays and moves with it.
  const unseen = useRef(false);
  useLayoutEffect(() => {
    if (document.visibilityState === "hidden") unseen.current = true;
  }, [told.board]);
  useEffect(() => {
    const onVisible = () => {
      if (document.visibilityState !== "visible") return;
      if (unseen.current) unseen.current = false;
      else look();
    };
    const onShow = (event: PageTransitionEvent) => {
      if (event.persisted) look();
    };
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("pageshow", onShow);
    return () => {
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("pageshow", onShow);
    };
  }, [look]);
  const onRefresh = useCallback(() => {
    look();
    refresh();
  }, [look, refresh]);

  // What was drawn is what the visitor last saw of the week, once the page is seen.
  useEffect(() => {
    if (gate === "open" && told.look !== null && told.recap !== null) {
      keepLook(told.look, told.recap);
    }
  }, [gate, told.look, told.recap]);

  // The heading's light: one of the member's own rows is being played in the board drawn. The
  // follow window stays open longer, up to three hours from a kickoff FPL has not finished,
  // only to time the reads; the board ends a match at its bound, as its groups and Maçlar do.
  // It breathes for a newer read drawn, once the opening cover has gone.
  const plan = told.plan;
  const playing = windowOpen && drawn.rows.some((row) => row.phase === "playing");
  // A read's breath is offered once its window is known: offered while the window only seems
  // closed, it would be spent unlit.
  const breath =
    windowKnown && plan !== null && plan.playing && gate === "open" ? plan.token : null;
  useEffect(() => light.set({ entryId, playing, breath }), [light, entryId, playing, breath]);
  useEffect(() => () => light.set(null), [light]);

  // Farklar: closed on a phone, open on a tablet and beside the page, until the member opens
  // or closes it; that choice then stands, through a change of rival too.
  const layout = useShellLayout();
  const [open, setOpen] = useState<boolean | null>(null);
  const recap = useMemo(() => recapItems(told.recap), [told.recap]);
  return (
    <LiveView
      team={team}
      board={drawn}
      net={drawn.net + gained}
      recap={recap}
      own={own}
      rival={drawnRival}
      refreshing={refreshing}
      onRefresh={onRefresh}
      wide={wide}
      differentialsOpen={open ?? (wide || layout !== "phone")}
      onDifferentialsToggle={setOpen}
      plan={plan}
      gate={gate}
    />
  );
}
