import { useEffect, useReducer, useRef } from "react";

import { useLanguage } from "../../../i18n/context";
import { GAMES_COPY } from "../gamesCopy";
import { leftAlone } from "../pageKeys";
import quiz from "../plQuiz/PlQuiz.module.css";
import type { ShareBrowser } from "../plQuiz/shareResult";
import { BLIND_CAPTAIN_COPY, type BlindCaptainCopy } from "./blindCaptainCopy";
import styles from "./BlindCaptain.module.css";
import { CandidateCard, type CandidateState } from "./CandidateCard";
import { candidateLetter, keyAction } from "./captainKeys";
import { CaptainResult } from "./CaptainResult";
import { CaptainSteps } from "./CaptainSteps";
import { writeSeen } from "./captainStorage";
import { CaptainTop } from "./CaptainTop";
import type { Card } from "./cardBank";
import type { Deal } from "./round";
import { openPick, roundReducer, startRound } from "./roundState";
import { captainPoints, isBest, roundTotals, verdictOf } from "./scoring";

/** How an opened card draws the candidate at `place`, given who got the armband. */
function stateOf(card: Card, place: number, picked: number | null): CandidateState | null {
  if (picked === null) return null;
  if (isBest(card, place)) return "good";
  if (place !== picked) return "dim";
  return verdictOf(card, place) === "near" ? "near" : "bad";
}

/** What is announced when the armband is given: the pick's points, and the best pick's. */
function announcement(card: Card, picked: number | null, copy: BlindCaptainCopy): string {
  if (picked === null) return "";
  const mine = card.candidates[picked]!;
  if (isBest(card, picked)) return copy.saidBest(mine.name, captainPoints(mine));
  const best = card.candidates.find((_, place) => isBest(card, place))!;
  return copy.saidOther(mine.name, captainPoints(mine), best.name, captainPoints(best));
}

/**
 * One round of Kör Kaptan, from its first card to its result.
 *
 * The round's rules are `roundReducer`'s and its sums are `scoring`'s. This component draws
 * the open card, takes clicks and keys, and keeps the device's memory: a card counts as seen
 * once it is shown. Focus goes to each new card's question, and to the way on once the
 * armband is given.
 */
export function CaptainRound({
  deal,
  opening,
  onReplay,
  browser,
}: {
  deal: Deal;
  /** The first round since the page opened, whose first card may meet a cold load. */
  opening: boolean;
  onReplay: () => void;
  /** The browser's sharing, handed in by a test; the real one otherwise. */
  browser?: ShareBrowser;
}) {
  const { language, locale } = useLanguage();
  const games = GAMES_COPY[language];
  const copy = BLIND_CAPTAIN_COPY[language];
  const [state, dispatch] = useReducer(roundReducer, deal.cards, startRound);
  const root = useRef<HTMLDivElement>(null);
  const ask = useRef<HTMLParagraphElement>(null);
  const onward = useRef<HTMLButtonElement>(null);

  const total = state.cards.length;
  const card = state.cards[state.index]!;
  const picked = openPick(state);
  const locked = picked !== null;
  const { finished, index } = state;
  const totals = roundTotals(state.cards, state.picks);
  const verdicts = state.picks.map((place, at) => verdictOf(state.cards[at]!, place));

  // A card is seen once it is shown, so a round left half-way keeps the rest unseen.
  useEffect(() => {
    const shown = deal.cards.slice(0, index + 1).map(({ id }) => id);
    writeSeen([...deal.seenBefore, ...shown]);
  }, [deal, index]);

  // Each new card starts at the top with focus on its question. A page loaded at this
  // address, with focus nowhere yet, is left that way, as every page of the site is.
  useEffect(() => {
    if (finished) return;
    window.scrollTo({ top: 0, behavior: "instant" });
    const nowhere = document.activeElement === null || document.activeElement === document.body;
    if (opening && index === 0 && nowhere) return;
    ask.current?.focus({ preventScroll: true });
  }, [index, finished, opening]);

  // Once the armband is given the way on takes focus, brought into view if it is below.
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
      if (action !== null) dispatch(action);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  const top = (
    <CaptainTop back={games.back} name={games.captainName} score={copy.pointsSoFar(totals.total)} />
  );

  if (finished) {
    return (
      <div ref={root} className={quiz.page}>
        {top}
        <CaptainResult
          totals={totals}
          verdicts={verdicts}
          games={games}
          copy={copy}
          onReplay={onReplay}
          browser={browser}
        />
      </div>
    );
  }

  const last = index === total - 1;

  return (
    <div ref={root} className={quiz.page}>
      {top}
      <CaptainSteps
        total={total}
        verdicts={verdicts}
        open={index}
        label={games.progress}
        copy={copy}
      />
      <p ref={ask} tabIndex={-1} className={styles.ask} data-captain-card={card.id}>
        <span className="visually-hidden">{copy.cardOf(index + 1, total)}. </span>
        {copy.ask}
      </p>
      <ol className={styles.cands} aria-label={copy.candidatesLabel}>
        {card.candidates.map((candidate, place) => (
          <li key={place}>
            <CandidateCard
              candidate={candidate}
              letter={candidateLetter(place)}
              state={stateOf(card, place, picked)}
              picked={place === picked}
              best={isBest(card, place)}
              onPick={() => dispatch({ type: "pick", candidate: place })}
              copy={copy}
              locale={locale}
            />
          </li>
        ))}
      </ol>
      {locked ? (
        <>
          <p className={styles.week}>{copy.gameweek(card.gw)}</p>
          <button
            ref={onward}
            type="button"
            className={quiz.next}
            onClick={() => dispatch({ type: "next" })}
          >
            {last ? copy.seeResult : copy.next}
          </button>
        </>
      ) : (
        <p className={styles.foot}>{copy.foot}</p>
      )}
      <p className="visually-hidden" role="status" aria-live="polite">
        {announcement(card, picked, copy)}
      </p>
    </div>
  );
}
