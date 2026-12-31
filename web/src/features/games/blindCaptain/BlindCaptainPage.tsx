import { useState } from "react";

import { EmptyState } from "../../../design/components/EmptyState";
import { PageLoading } from "../../../design/components/PageLoading";
import { useLanguage } from "../../../i18n/context";
import { GAMES_COPY } from "../gamesCopy";
import quiz from "../plQuiz/PlQuiz.module.css";
import type { ShareBrowser } from "../plQuiz/shareResult";
import { useLoadedBank } from "../useLoadedBank";
import { BLIND_CAPTAIN_COPY } from "./blindCaptainCopy";
import { CaptainRound } from "./CaptainRound";
import { readSeen } from "./captainStorage";
import type { CardBank } from "./cardBank";
import { loadCardBank } from "./loadCardBank";
import { drawRound, type Deal } from "./round";

/** A round and its number, which tells one round's page from the next. */
interface Game extends Deal {
  round: number;
}

function CaptainGame({
  bank,
  random,
  browser,
}: {
  bank: CardBank;
  random: () => number;
  browser?: ShareBrowser;
}) {
  const deal = (round: number): Game => ({ round, ...drawRound(bank.cards, readSeen(), random) });
  const [game, setGame] = useState(() => deal(1));
  return (
    <CaptainRound
      key={game.round}
      deal={game}
      opening={game.round === 1}
      onReplay={() => setGame(deal(game.round + 1))}
      browser={browser}
    />
  );
}

/**
 * Kör Kaptan's page. The card bank is its own file, asked for when the page opens: until it
 * answers the page shows the site's loading state, and a bank that cannot be read is said
 * with a way to ask again. It needs no league and no member.
 */
export function BlindCaptainPage({
  load = loadCardBank,
  random = Math.random,
  browser,
}: {
  /** Reads the bank; a test hands in its own. */
  load?: () => Promise<CardBank>;
  /** The source of the draw; a test fixes it. */
  random?: () => number;
  browser?: ShareBrowser;
}) {
  const { language, messages } = useLanguage();
  const bank = useLoadedBank(load);
  if (bank.status === "loading") return <PageLoading label={messages.common.loading} />;
  if (bank.status === "failed") {
    return (
      <EmptyState page title={BLIND_CAPTAIN_COPY[language].loadFailed}>
        <button type="button" className={quiz.retry} onClick={bank.retry}>
          {GAMES_COPY[language].retry}
        </button>
      </EmptyState>
    );
  }
  return <CaptainGame bank={bank.bank} random={random} browser={browser} />;
}
