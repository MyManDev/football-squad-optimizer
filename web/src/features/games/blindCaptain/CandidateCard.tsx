import type { CSSProperties } from "react";

import quiz from "../plQuiz/PlQuiz.module.css";
import type { BlindCaptainCopy } from "./blindCaptainCopy";
import styles from "./BlindCaptain.module.css";
import type { Candidate } from "./cardBank";
import { captainPoints } from "./scoring";
import { minutesShare } from "./minutesShare";

/** How an opened card draws one candidate: the best pick, the visitor's own, or the rest. */
export type CandidateState = "good" | "near" | "bad" | "dim";

/** The tallest bar, in pixels, and the points that reach it. */
const BAR_PX = 34;
const BAR_FULL_AT = 16;

/** A bar's height for a gameweek's points: a sliver for none, the full bar from sixteen. */
function barHeight(points: number): number {
  return Math.max(3, Math.round((Math.min(points, BAR_FULL_AT) / BAR_FULL_AT) * BAR_PX));
}

/**
 * One candidate as a button: his letter, position, venue, opponent, goals and assists, and
 * his last four gameweeks as bars. Once the armband is given the same button shows who he
 * is and what he scored with it on. The whole of it is said in one name, in the order it is
 * read on the page.
 */
export function CandidateCard({
  candidate,
  letter,
  state,
  picked,
  best,
  onPick,
  copy,
  locale,
}: {
  candidate: Candidate;
  letter: string;
  /** Null while the card waits for a pick: nothing of who he is shows yet. */
  state: CandidateState | null;
  picked: boolean;
  best: boolean;
  onPick: () => void;
  copy: BlindCaptainCopy;
  locale: string;
}) {
  const open = state !== null;
  const venue = candidate.home ? copy.home : copy.away;
  const share =
    candidate.minutes === undefined ? null : copy.minutes(minutesShare(candidate.minutes, locale));
  const record = copy.goalsAssists(candidate.goals, candidate.assists);
  const earned = copy.captainPoints(captainPoints(candidate));
  const said = [
    `${copy.candidate(letter)}: ${copy.positions[candidate.pos]}`,
    venue,
    copy.opponents[candidate.opp],
    ...(share === null ? [] : [share]),
    record,
    `${copy.lastFour}: ${candidate.form.join(", ")}`,
    ...(open ? [candidate.name, candidate.club, earned] : []),
    ...(open && best ? [copy.bestPick] : []),
    ...(open && picked ? [copy.yourPick] : []),
  ].join(", ");
  return (
    <button
      type="button"
      className={styles.cand}
      data-state={state ?? undefined}
      aria-disabled={open || undefined}
      aria-label={said}
      onClick={onPick}
    >
      <span className={styles.head}>
        <span className={styles.letter}>{letter}</span>
        <span className={styles.pos}>{copy.positions[candidate.pos]}</span>
        <span className={styles.venue}>{venue}</span>
      </span>
      <span className={styles.opp}>{copy.opponents[candidate.opp]}</span>
      <span className={styles.facts}>
        {share === null ? null : <span>{share}</span>}
        <span>{record}</span>
      </span>
      <span className={styles.form}>
        <span className={styles.formLabel}>{copy.lastFour}</span>
        <span className={styles.bars}>
          {candidate.form.map((points, week) => (
            <i key={week} style={{ "--h": `${barHeight(points)}px` } as CSSProperties}>
              <b>{points}</b>
            </i>
          ))}
        </span>
      </span>
      {open ? (
        <span className={styles.reveal}>
          <span className={styles.who}>
            {picked ? <span className={styles.armband}>C</span> : null}
            <b>{candidate.name}</b>
            <span>{candidate.club}</span>
          </span>
          <span className={styles.earned}>
            {best ? <span className={quiz.tag}>{copy.bestPick}</span> : null}
            <strong>{earned}</strong>
          </span>
        </span>
      ) : null}
    </button>
  );
}
