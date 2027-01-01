import { useState } from "react";

import { EmptyState } from "../../../design/components/EmptyState";
import { PageLoading } from "../../../design/components/PageLoading";
import { useLanguage } from "../../../i18n/context";
import { GAMES_COPY } from "../gamesCopy";
import quiz from "../plQuiz/PlQuiz.module.css";
import type { ShareBrowser } from "../plQuiz/shareResult";
import { useLoadedBank } from "../useLoadedBank";
import { loadSquadBank } from "./loadSquadBank";
import { PointsRound } from "./PointsRound";
import { drawRound, type Deal } from "./round";
import type { SquadBank } from "./squadBank";
import { SQUAD_POINTS_COPY } from "./squadPointsCopy";
import { readSeen } from "./squadStorage";

/** A round and its number, which tells one round's page from the next. */
interface Game extends Deal {
  round: number;
}

function PointsGame({
  bank,
  random,
  browser,
}: {
  bank: SquadBank;
  random: () => number;
  browser?: ShareBrowser;
}) {
  const deal = (round: number): Game => ({ round, ...drawRound(bank.squads, readSeen(), random) });
  const [game, setGame] = useState(() => deal(1));
  return (
    <PointsRound
      key={game.round}
      deal={game}
      opening={game.round === 1}
      onReplay={() => setGame(deal(game.round + 1))}
      browser={browser}
    />
  );
}

/**
 * KAÇ PUAN?'s page. The squad bank is its own file, asked for when the page opens: until it
 * answers the page shows the site's loading state, and a bank that cannot be read is said
 * with a way to ask again. It needs no league and no member.
 */
export function SquadPointsPage({
  load = loadSquadBank,
  random = Math.random,
  browser,
}: {
  /** Reads the bank; a test hands in its own. */
  load?: () => Promise<SquadBank>;
  /** The source of the draw; a test fixes it. */
  random?: () => number;
  browser?: ShareBrowser;
}) {
  const { language, messages } = useLanguage();
  const bank = useLoadedBank(load);
  if (bank.status === "loading") return <PageLoading label={messages.common.loading} />;
  if (bank.status === "failed") {
    return (
      <EmptyState page title={SQUAD_POINTS_COPY[language].loadFailed}>
        <button type="button" className={quiz.retry} onClick={bank.retry}>
          {GAMES_COPY[language].retry}
        </button>
      </EmptyState>
    );
  }
  return <PointsGame bank={bank.bank} random={random} browser={browser} />;
}
