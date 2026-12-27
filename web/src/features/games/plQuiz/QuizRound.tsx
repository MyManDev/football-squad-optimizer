import { useEffect, useReducer, useRef, useState, type CSSProperties } from "react";

import { useLanguage } from "../../../i18n/context";
import { GAMES_COPY, type GamesCopy } from "../gamesCopy";
import styles from "./PlQuiz.module.css";
import { keyAction, optionLetter } from "./quizKeys";
import { QuizResult } from "./QuizResult";
import { keepBest, readBest, writeSeen } from "./quizStorage";
import { QuizSteps } from "./QuizSteps";
import { QuizTop } from "./QuizTop";
import type { Deal, ShownQuestion } from "./round";
import {
  QUESTION_MS,
  roundReducer,
  scoreOf,
  secondsLeft,
  startRound,
  type Pick,
} from "./roundState";
import type { ShareBrowser } from "./shareResult";
import { useQuestionClock } from "./useQuestionClock";

type Verdict = "good" | "bad" | "dim";

/** How a locked question draws one option: the right one, a wrong pick, or the rest. */
function verdictOf(option: number, question: ShownQuestion, picked: Pick | null): Verdict | null {
  if (picked === null) return null;
  if (option === question.answer) return "good";
  return option === picked ? "bad" : "dim";
}

/** A tick for the right option, a cross for a wrong pick. */
function VerdictMark({ verdict }: { verdict: Verdict | null }) {
  if (verdict !== "good" && verdict !== "bad") return null;
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d={verdict === "good" ? "M4.5 12.5l5 5 10-11" : "M6 6l12 12M18 6L6 18"} />
    </svg>
  );
}

/** A key the quiz leaves alone: typed into a field, a browser shortcut, or a held key. */
function leftAlone(event: KeyboardEvent): boolean {
  if (event.defaultPrevented || event.repeat) return true;
  if (event.ctrlKey || event.metaKey || event.altKey) return true;
  const target = event.target instanceof Element ? event.target : null;
  if (target === null) return false;
  if (target.closest("input, textarea, select, [contenteditable='true']") !== null) return true;
  // Enter on a button or a link is that control's own press.
  return event.key === "Enter" && target.closest("button, a[href], summary") !== null;
}

/** What is announced when a question locks: right, or wrong with the right answer. */
function announcement(
  question: ShownQuestion,
  picked: Pick | null,
  answer: string,
  copy: GamesCopy,
): string {
  if (picked === null) return "";
  if (picked === question.answer) return copy.right;
  return picked === "timeout" ? copy.timeUp(answer) : copy.wrong(answer);
}

/**
 * One round of PL QUIZ, from its first question to its result.
 *
 * The round's rules are `roundReducer`'s. This component draws the open question, runs its
 * clock, takes clicks and keys, and keeps the device's memory: a question counts as seen
 * once it is shown, and the best score is kept when the round ends. Focus goes to each new
 * question, and to the way on once a question is locked.
 */
export function QuizRound({
  deal,
  opening,
  onReplay,
  browser,
}: {
  deal: Deal;
  /** The first round since the page opened, whose first question may meet a cold load. */
  opening: boolean;
  onReplay: () => void;
  /** The browser's sharing, handed in by a test; the real one otherwise. */
  browser?: ShareBrowser;
}) {
  const { language } = useLanguage();
  const copy = GAMES_COPY[language];
  const [state, dispatch] = useReducer(roundReducer, deal.questions, startRound);
  const [bestBefore] = useState(readBest);
  const root = useRef<HTMLDivElement>(null);
  const questionText = useRef<HTMLParagraphElement>(null);
  const onward = useRef<HTMLButtonElement>(null);

  const total = state.questions.length;
  const question = state.questions[state.index]!;
  const words = question[language];
  const score = scoreOf(state);
  const locked = state.picked !== null;
  const { finished, index } = state;

  useQuestionClock(!locked && !finished, (elapsedMs) => dispatch({ type: "tick", elapsedMs }));

  // A question is seen once it is shown, so a round left half-way keeps the rest unseen.
  useEffect(() => {
    const shown = deal.questions.slice(0, index + 1).map(({ id }) => id);
    writeSeen([...deal.seenBefore, ...shown]);
  }, [deal, index]);

  useEffect(() => {
    if (finished) keepBest(score);
  }, [finished, score]);

  // Each new question starts at the top with focus on its words. A page loaded at this
  // address, with focus nowhere yet, is left that way, as every page of the site is.
  useEffect(() => {
    if (finished) return;
    window.scrollTo({ top: 0, behavior: "instant" });
    const nowhere = document.activeElement === null || document.activeElement === document.body;
    if (opening && index === 0 && nowhere) return;
    questionText.current?.focus({ preventScroll: true });
  }, [index, finished, opening]);

  // Once a question is locked the way on takes focus, brought into view if it is below.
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

  if (finished) {
    return (
      <div ref={root} className={styles.page}>
        <QuizTop score={score} copy={copy} />
        <QuizResult
          outcomes={state.outcomes}
          best={Math.max(score, bestBefore ?? 0)}
          copy={copy}
          onReplay={onReplay}
          browser={browser}
        />
      </div>
    );
  }

  // True and false stand side by side. A comparison's two sides can be long names, so they
  // stand one under the other like any other options.
  const pair = question.format === "true_false";
  const seconds = secondsLeft(state.remainingMs);
  const said = announcement(question, state.picked, words.options[question.answer]!, copy);
  const last = index === total - 1;

  return (
    <div ref={root} className={styles.page}>
      <QuizTop score={score} copy={copy} />
      <QuizSteps total={total} outcomes={state.outcomes} open={index} copy={copy} />
      <section className={styles.board}>
        <div className={styles.boardHead}>
          <p className={styles.count}>
            <span className="visually-hidden">{copy.questionOf(index + 1, total)}</span>
            <span className={styles.led} aria-hidden="true">
              <small>{copy.questionWord}</small>
              {String(index + 1).padStart(2, "0")}
              <i>/{total}</i>
            </span>
          </p>
          <span
            className={styles.timer}
            role="timer"
            aria-label={copy.secondsLeft(seconds)}
            style={{ "--left": String(state.remainingMs / QUESTION_MS) } as CSSProperties}
          >
            <b aria-hidden="true">{seconds}</b>
          </span>
        </div>
        <span className={styles.tag}>{copy.categories[question.category]}</span>
        {words.clues.length > 0 ? (
          <ol className={styles.clues} aria-label={copy.cluesLabel}>
            {words.clues.map((clue) => (
              <li key={clue}>{clue}</li>
            ))}
          </ol>
        ) : null}
        <p
          ref={questionText}
          tabIndex={-1}
          className={styles.question}
          data-quiz-question={question.id}
        >
          {words.question}
        </p>
      </section>
      <ol
        className={styles.options}
        aria-label={copy.optionsLabel}
        data-layout={pair ? "pair" : "rows"}
      >
        {words.options.map((option, place) => {
          const verdict = verdictOf(place, question, state.picked);
          const marked = verdict === "good" || verdict === "bad";
          return (
            <li key={option}>
              <button
                type="button"
                className={styles.option}
                data-state={verdict ?? undefined}
                aria-disabled={locked || undefined}
                onClick={() => dispatch({ type: "pick", option: place })}
              >
                <span className={styles.letter}>
                  {pair && marked ? <VerdictMark verdict={verdict} /> : optionLetter(place)}
                </span>
                <span className={styles.optionText}>{option}</span>
                {pair ? null : (
                  <span className={styles.verdict}>
                    <VerdictMark verdict={verdict} />
                  </span>
                )}
              </button>
            </li>
          );
        })}
      </ol>
      {locked ? (
        <button
          ref={onward}
          type="button"
          className={styles.next}
          onClick={() => dispatch({ type: "next" })}
        >
          {last ? copy.seeResult : copy.next}
        </button>
      ) : null}
      <p className="visually-hidden" role="status" aria-live="polite">
        {said}
      </p>
    </div>
  );
}
