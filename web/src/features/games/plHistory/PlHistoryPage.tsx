import { useRef, useState } from "react";

import { EmptyState } from "../../../design/components/EmptyState";
import { PageLoading } from "../../../design/components/PageLoading";
import { useLanguage } from "../../../i18n/context";
import { GAMES_COPY } from "../gamesCopy";
import quiz from "../plQuiz/PlQuiz.module.css";
import { QuizRound } from "../plQuiz/QuizRound";
import type { ShareBrowser } from "../plQuiz/shareResult";
import { useLoadedBank } from "../useLoadedBank";
import { CategoryScreen } from "./CategoryScreen";
import { drawHistoryRound, type HistoryDeal } from "./draw";
import { categoryCounts, type HistoryBank } from "./historyBank";
import { MIXED, type HistoryPick } from "./historyRules";
import { HISTORY_MEMORY } from "./historyStorage";
import { loadHistoryBank } from "./loadHistoryBank";
import { PL_HISTORY_COPY } from "./plHistoryCopy";

/** A round on the table: what it is played in, its questions, and its number on this page. */
interface Table {
  pick: HistoryPick;
  round: number;
  deal: HistoryDeal;
}

function HistoryGame({
  bank,
  random,
  browser,
}: {
  bank: HistoryBank;
  random: () => number;
  browser?: ShareBrowser;
}) {
  const { language } = useLanguage();
  const games = GAMES_COPY[language];
  const copy = PL_HISTORY_COPY[language];
  const [counts] = useState(() => categoryCounts(bank.questions));
  const [table, setTable] = useState<Table | null>(null);
  const [returned, setReturned] = useState(false);
  // Each round's number tells its page from the one before, whatever it is played in.
  const rounds = useRef(0);

  const start = (pick: HistoryPick) => {
    rounds.current += 1;
    setTable({
      pick,
      round: rounds.current,
      deal: drawHistoryRound(bank.questions, pick, HISTORY_MEMORY.readSeen(), random),
    });
  };

  if (table === null) {
    return (
      <CategoryScreen
        counts={counts}
        returned={returned}
        copy={copy}
        games={games}
        onPick={start}
      />
    );
  }
  const played = table.pick === MIXED ? copy.mixed : copy.categories[table.pick].name;
  return (
    <QuizRound
      key={table.round}
      deal={table.deal}
      setting={{
        name: games.historyName,
        categoryName: (category) => copy.categories[category].name,
        memory: HISTORY_MEMORY,
        shareText: (score, total, rank) => copy.shareText(played, score, total, rank),
        resultNote: played,
        leave: {
          label: copy.changeCategory,
          onLeave: () => {
            setReturned(true);
            setTable(null);
          },
        },
      }}
      // A round here starts from a button on the page, so its first question takes focus.
      opening={false}
      onReplay={() => start(table.pick)}
      browser={browser}
    />
  );
}

/**
 * PL TARİHİ's page: the categories first, then a round of the one picked, played as a round
 * of PL QUIZ is. The question bank is its own file, asked for when the page opens: until it
 * answers the page shows the site's loading state, and a bank that cannot be read is said
 * with a way to ask again. It needs no league and no member.
 */
export function PlHistoryPage({
  load = loadHistoryBank,
  random = Math.random,
  browser,
}: {
  /** Reads the bank; a test hands in its own. */
  load?: () => Promise<HistoryBank>;
  /** The source of the draw and the option order; a test fixes it. */
  random?: () => number;
  browser?: ShareBrowser;
}) {
  const { language, messages } = useLanguage();
  const copy = GAMES_COPY[language];
  const bank = useLoadedBank(load);
  if (bank.status === "loading") return <PageLoading label={messages.common.loading} />;
  if (bank.status === "failed") {
    return (
      <EmptyState page title={copy.loadFailed}>
        <button type="button" className={quiz.retry} onClick={bank.retry}>
          {copy.retry}
        </button>
      </EmptyState>
    );
  }
  return <HistoryGame bank={bank.bank} random={random} browser={browser} />;
}
