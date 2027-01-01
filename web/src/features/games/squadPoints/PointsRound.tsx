import { useEffect, useReducer, useRef } from "react";

import { useLanguage } from "../../../i18n/context";
import { GAMES_COPY } from "../gamesCopy";
import { leftAlone } from "../pageKeys";
import quiz from "../plQuiz/PlQuiz.module.css";
import type { ShareBrowser } from "../plQuiz/shareResult";
import { GuessBoard } from "./GuessBoard";
import { Pitch } from "./Pitch";
import { PointsResult } from "./PointsResult";
import { PointsSteps } from "./PointsSteps";
import { PointsTop } from "./PointsTop";
import { RevealBoard } from "./RevealBoard";
import type { Deal } from "./round";
import { lockedGuess, roundReducer, startRound } from "./roundState";
import { earnedFor, missOf, roundTotals, squadTotal, verdictFor } from "./scoring";
import { keyAction } from "./squadKeys";
import { SQUAD_POINTS_COPY, type SquadPointsCopy } from "./squadPointsCopy";
import styles from "./SquadPoints.module.css";
import { writeSeen } from "./squadStorage";

/** What is announced when a guess is locked: the real total, the miss and the points earned. */
function announcement(actual: number, guess: number | null, copy: SquadPointsCopy): string {
  if (guess === null) return "";
  const miss = Math.abs(guess - actual);
  const earned = earnedFor(miss);
  return miss === 0 ? copy.saidExact(actual, earned) : copy.saidMiss(actual, guess, miss, earned);
}

/**
 * One round of KAÇ PUAN?, from its first squad to its result.
 *
 * The round's rules are `roundReducer`'s and its sums are `scoring`'s. This component draws
 * the open squad and its scoreboard, takes clicks and keys, and keeps the device's memory: a
 * squad counts as seen once it is shown. Focus goes to each new squad's first line, and to
 * the way on once the guess is locked.
 */
export function PointsRound({
  deal,
  opening,
  onReplay,
  browser,
}: {
  deal: Deal;
  /** The first round since the page opened, whose first squad may meet a cold load. */
  opening: boolean;
  onReplay: () => void;
  /** The browser's sharing, handed in by a test; the real one otherwise. */
  browser?: ShareBrowser;
}) {
  const { language, locale } = useLanguage();
  const games = GAMES_COPY[language];
  const copy = SQUAD_POINTS_COPY[language];
  const [state, dispatch] = useReducer(roundReducer, deal.squads, startRound);
  const root = useRef<HTMLDivElement>(null);
  const head = useRef<HTMLParagraphElement>(null);
  const onward = useRef<HTMLButtonElement>(null);

  const total = state.squads.length;
  const squad = state.squads[state.index]!;
  const guessed = lockedGuess(state);
  const locked = guessed !== null;
  const { finished, index } = state;
  const totals = roundTotals(state.squads, state.guesses);
  const verdicts = state.guesses.map((guess, at) => verdictFor(missOf(state.squads[at]!, guess)));

  // A squad is seen once it is shown, so a round left half-way keeps the rest unseen.
  useEffect(() => {
    const shown = deal.squads.slice(0, index + 1).map(({ id }) => id);
    writeSeen([...deal.seenBefore, ...shown]);
  }, [deal, index]);

  // Each new squad starts at the top with focus on the pitch's first line. A page loaded at
  // this address, with focus nowhere yet, is left that way, as every page of the site is.
  useEffect(() => {
    if (finished) return;
    window.scrollTo({ top: 0, behavior: "instant" });
    const nowhere = document.activeElement === null || document.activeElement === document.body;
    if (opening && index === 0 && nowhere) return;
    head.current?.focus({ preventScroll: true });
  }, [index, finished, opening]);

  // Once the guess is locked the way on takes focus, brought into view if it is below.
  useEffect(() => {
    if (!locked || finished) return;
    onward.current?.focus({ preventScroll: true });
    onward.current?.scrollIntoView?.({ block: "nearest" });
  }, [locked, finished]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      // While the menu stands over the page, the page takes no keys.
      if (leftAlone(event) || root.current?.closest("[inert]") != null) return;
      const action = keyAction(event.key);
      if (action === null) return;
      // Locking moves focus to the way on while the key is still down: without this the same
      // press of Enter would go on to press that button, and the points would never be seen.
      if (event.key === "Enter") event.preventDefault();
      dispatch(action);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  const top = (
    <PointsTop back={games.back} name={games.pointsName} score={copy.pointsSoFar(totals.total)} />
  );

  if (finished) {
    return (
      <div ref={root} className={quiz.page}>
        {top}
        <PointsResult
          squads={state.squads}
          guesses={state.guesses}
          totals={totals}
          verdicts={verdicts}
          games={games}
          copy={copy}
          locale={locale}
          onReplay={onReplay}
          browser={browser}
        />
      </div>
    );
  }

  const last = index === total - 1;
  const actual = squadTotal(squad);

  return (
    <div ref={root} className={quiz.page}>
      {top}
      <PointsSteps
        total={total}
        verdicts={verdicts}
        open={index}
        label={games.progress}
        copy={copy}
      />
      <Pitch squad={squad} open={locked} number={index + 1} total={total} head={head} copy={copy} />
      {locked ? (
        <>
          <RevealBoard actual={actual} guess={guessed} copy={copy} />
          <button
            ref={onward}
            type="button"
            className={styles.go}
            onClick={() => dispatch({ type: "next" })}
          >
            {last ? copy.seeResult : copy.next}
          </button>
        </>
      ) : (
        <GuessBoard
          gameweek={squad.gw}
          guess={state.guess}
          onSet={(value) => dispatch({ type: "set", value })}
          onNudge={(by) => dispatch({ type: "nudge", by })}
          onLock={() => dispatch({ type: "lock" })}
          copy={copy}
        />
      )}
      <p className="visually-hidden" role="status" aria-live="polite">
        {announcement(actual, guessed, copy)}
      </p>
    </div>
  );
}
