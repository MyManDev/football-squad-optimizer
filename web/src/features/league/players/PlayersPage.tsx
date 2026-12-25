/**
 * Oyuncular: every player of the game beside the league. For each, the points the capture's
 * table expects of him in its own gameweek, his price, the one over the other, how many of the
 * league's teams hold him, how many of the game's top hundred started him, and his club's next
 * three matches. The most expected points come first; pressing a figure's heading orders the
 * list by it. A position and a search narrow it, and it is drawn fifty players at a time.
 *
 * The page stands for every league, behind the league's two steps, as Lig Röntgeni does. The
 * expected points stay those of the table's gameweek once its deadline has passed, and the page
 * says so, until the next table is published.
 */

import { useLayoutEffect, useRef, useState } from "react";

import { EmptyState } from "../../../design/components/EmptyState";
import { useShellLayout } from "../../../design/shell/layout";
import { useLanguage } from "../../../i18n/context";
import { matchingRows } from "../components/matchingRows";
import { MoreRows } from "../components/MoreRows";
import { PlayerListControls } from "../components/PlayerListControls";
import type { PositionChoice } from "../components/positions";
import { useLeagueIdentity } from "../identity/useLeagueIdentity";
import { foldedName } from "../pages/memberSearch";
import { useLeagueId } from "../useLeague";
import type { XrayDependencies } from "../xray/useXrayWeek";
import { XRAY_COPY } from "../xray/xrayCopy";
import styles from "../xray/XrayPage.module.css";
import { PLAYERS_COPY } from "./playersCopy";
import own from "./PlayersPage.module.css";
import { FIRST_ORDER, FOLDED_ON_A_PHONE, orderedPlayers, PLAYER_ROWS } from "./playersModel";
import { PlayersTable } from "./PlayersTable";
import { usePlayers, type Players } from "./usePlayers";

export function PlayersPage({ dependencies }: { dependencies?: XrayDependencies } = {}) {
  const { language, messages } = useLanguage();
  const copy = PLAYERS_COPY[language];
  const players = usePlayers(useLeagueIdentity(useLeagueId()).member, dependencies);
  return (
    <div className={styles.page}>
      <header className={styles.header} data-zone="players-header">
        <h1 className={styles.title}>{copy.title}</h1>
        {players.closed ? (
          <p className={styles.legend}>{messages.leagueMembers.deadlinePassedLabel}</p>
        ) : null}
      </header>
      {players.status === "loading" ? (
        <EmptyState title={messages.common.loading} />
      ) : players.status === "unreadable" ? (
        <EmptyState title={copy.unreadable}>
          <button type="button" onClick={players.retry}>
            {messages.leagueMembers.retryPublishedRead}
          </button>
        </EmptyState>
      ) : (
        <PlayerList players={players} />
      )}
    </div>
  );
}

function PlayerList({ players }: { players: Players }) {
  const { language, messages } = useLanguage();
  const copy = PLAYERS_COPY[language];
  const shared = XRAY_COPY[language];
  const phone = useShellLayout() === "phone";
  const [position, setPosition] = useState<PositionChoice>("all");
  const [sought, setSought] = useState("");
  const [chosen, setChosen] = useState(FIRST_ORDER);
  const [shown, setShown] = useState(PLAYER_ROWS);
  // A phone turned upright folds the figure it was ordered by, and no heading would name the
  // order: the list stands in its first one until the phone is turned back.
  const order = phone && FOLDED_ON_A_PHONE.includes(chosen.column) ? FIRST_ORDER : chosen;
  const teams = players.league?.teams ?? null;
  const matching = matchingRows(
    orderedPlayers(players.rows, order, teams),
    position,
    sought,
    foldedName,
  );
  /** Another list starts from its first players. */
  const fromTheTop =
    <Value,>(set: (next: Value) => void) =>
    (next: Value) => {
      set(next);
      setShown(PLAYER_ROWS);
    };

  const list = useRef<HTMLElement>(null);
  // The headings stay in view over a long list, so one can be pressed in the middle of it: the
  // new order is then read from its first player.
  const reordered = useRef(false);
  useLayoutEffect(() => {
    if (!reordered.current) return;
    reordered.current = false;
    const top = list.current!.getBoundingClientRect().top;
    const headings = list.current!.querySelector("th")!.getBoundingClientRect().top;
    // Further apart than the table's own line: the headings are held over its first rows.
    if (headings - top > 2) list.current!.scrollIntoView({ block: "start" });
  }, [chosen]);
  // The players a press on "Daha fazla" adds stand before the button: the keyboard goes on from
  // the first of them.
  const added = useRef<number | null>(null);
  useLayoutEffect(() => {
    if (added.current === null) return;
    const names = list.current!.querySelectorAll<HTMLElement>("tbody th");
    names[added.current]?.focus({ preventScroll: true });
    added.current = null;
  }, [shown]);

  return (
    <div className={styles.tab}>
      <PlayerListControls
        name="players-position"
        copy={shared}
        position={position}
        onPosition={fromTheTop(setPosition)}
        sought={sought}
        onSought={fromTheTop(setSought)}
        zone="players-filters"
      />
      {players.retrySquads === null ? null : (
        <div className={own.unread} role="status">
          {shared.unreadable}
          <button type="button" onClick={players.retrySquads}>
            {messages.leagueMembers.retryPublishedRead}
          </button>
        </div>
      )}
      {/* Drawn before the squads are read too, so the list does not move under a finger. */}
      {players.league !== null &&
      (teams === null || [...teams.values()].some((row) => row.mine)) ? (
        <p className={styles.legend}>
          <span className={styles.swatch} aria-hidden="true" />
          {`${shared.inYourSquad} ${messages.common.gameweekShort(players.league.gameweek)}`}
        </p>
      ) : null}
      <section ref={list} className={styles.tab} aria-label={copy.title} data-zone="players-table">
        {matching.length === 0 ? (
          <p className={styles.legend} role="status">
            {copy.noMatch}
          </p>
        ) : (
          <PlayersTable
            rows={matching.slice(0, shown)}
            players={players}
            order={order}
            onOrder={(next) => {
              reordered.current = true;
              fromTheTop(setChosen)(next);
            }}
          />
        )}
        {matching.length > shown ? (
          <MoreRows
            label={shared.more}
            onPress={() => {
              added.current = shown;
              setShown(shown + PLAYER_ROWS);
            }}
          />
        ) : null}
      </section>
    </div>
  );
}
