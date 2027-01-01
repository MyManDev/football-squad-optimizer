import { useState } from "react";

import { EmptyState } from "../../../design/components/EmptyState";
import { PageLoading } from "../../../design/components/PageLoading";
import { useLanguage } from "../../../i18n/context";
import { GAMES_COPY } from "../gamesCopy";
import { loadQuestionBank } from "./loadQuestionBank";
import styles from "./PlQuiz.module.css";
import type { QuestionBank } from "./questionBank";
import { QuizRound } from "./QuizRound";
import { PL_QUIZ_MEMORY } from "./quizStorage";
import { drawRound, type Deal } from "./round";
import type { ShareBrowser } from "./shareResult";
import { useQuestionBank } from "./useQuestionBank";

/** A round and its number, which tells one round's page from the next. */
interface Game extends Deal {
  round: number;
}

function QuizGame({
  bank,
  random,
  browser,
}: {
  bank: QuestionBank;
  random: () => number;
  browser?: ShareBrowser;
}) {
  const { language } = useLanguage();
  const copy = GAMES_COPY[language];
  const deal = (round: number): Game => ({
    round,
    ...drawRound(bank.questions, PL_QUIZ_MEMORY.readSeen(), random),
  });
  const [game, setGame] = useState(() => deal(1));
  return (
    <QuizRound
      key={game.round}
      deal={game}
      setting={{
        name: copy.quizName,
        categoryName: (category) => copy.categories[category],
        memory: PL_QUIZ_MEMORY,
        shareText: copy.shareText,
      }}
      opening={game.round === 1}
      onReplay={() => setGame(deal(game.round + 1))}
      browser={browser}
    />
  );
}

/**
 * PL QUIZ's page. The question bank is its own file, asked for when the page opens: until it
 * answers the page shows the site's loading state, and a bank that cannot be read is said
 * with a way to ask again. It needs no league and no member.
 */
export function PlQuizPage({
  load = loadQuestionBank,
  random = Math.random,
  browser,
}: {
  /** Reads the bank; a test hands in its own. */
  load?: () => Promise<QuestionBank>;
  /** The source of the draw and the option order; a test fixes it. */
  random?: () => number;
  browser?: ShareBrowser;
}) {
  const { language, messages } = useLanguage();
  const copy = GAMES_COPY[language];
  const bank = useQuestionBank(load);
  if (bank.status === "loading") return <PageLoading label={messages.common.loading} />;
  if (bank.status === "failed") {
    return (
      <EmptyState page title={copy.loadFailed}>
        <button type="button" className={styles.retry} onClick={bank.retry}>
          {copy.retry}
        </button>
      </EmptyState>
    );
  }
  return <QuizGame bank={bank.bank} random={random} browser={browser} />;
}
