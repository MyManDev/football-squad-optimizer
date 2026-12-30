import { useEffect, useId, useRef, type Ref } from "react";
import { useLanguage } from "../../../../i18n/context";
import type { ClubCodes } from "../../../../lib/clubs";
import { signedFigure } from "../../../../lib/format";
import type { FixturesPayload } from "../../../fixtures/types";
import { ClubMark } from "../../components/ClubMark";
import { BoardArrow } from "../../components/memberIcons";
import type { AdviceMove, AdvicePlayer } from "../../types";
import board from "../MemberDecision.module.css";
import { claimPair, playBoard, releasePair } from "../../components/boardMotion";
import { FixtureStrip, PlayerName } from "./LineupSection";
import { finiteNumber } from "./adviceFacts";

function BoardPanel({
  kind,
  player,
  codes,
  fixtures,
  season,
  gameweek,
  ref,
}: {
  kind: "out" | "in";
  ref?: Ref<HTMLDivElement>;
  player: AdvicePlayer | null;
  codes: ClubCodes;
  fixtures: FixturesPayload | null;
  season: string;
  gameweek: number;
}) {
  const { messages } = useLanguage();
  const copy = messages.leagueMembers;
  return (
    <div className={`${board.panel} ${kind === "out" ? board.out : board.in}`} ref={ref}>
      <span className={board.word}>
        <BoardArrow direction={kind === "out" ? "down" : "up"} />
        {kind === "out" ? copy.out : copy.in}
      </span>
      <span className={board.name}>
        <PlayerName player={player} />
        {kind === "in" ? <span className={board.new}>{copy.boardNew}</span> : null}
      </span>
      {player ? (
        <span className={board.meta}>
          <ClubMark team={player.team} codes={codes} />
          {Object.hasOwn(messages.positions, player.position) ? (
            <>
              <span className={board.sep} aria-hidden="true">
                ·
              </span>
              <span className={board.position}>
                {messages.positions[player.position as keyof typeof messages.positions]}
              </span>
            </>
          ) : null}
        </span>
      ) : null}
      {player ? (
        <FixtureStrip
          team={player.team}
          codes={codes}
          fixtures={fixtures}
          season={season}
          gameweek={gameweek}
        />
      ) : null}
    </div>
  );
}

/**
 * One move as the fourth official's board: DEĞİŞİKLİK i/n, the player going out on red
 * and the one coming in on green, each with the word, an arrow, the club and the position
 * (colour is never the only signal), and the move's share of the plan's gain in LED
 * digits, only where the producer published it as a share.
 */
export function SubstitutionBoard({
  move,
  slot,
  index,
  count,
  measured,
  codes,
  fixtures,
  season,
  gameweek,
}: {
  move: AdviceMove;
  /** The member and the board's place, so the motion runs once per pair on each place. */
  slot: string;
  index: number;
  count: number;
  measured: boolean;
  codes: ClubCodes;
  fixtures: FixturesPayload | null;
  season: string;
  gameweek: number;
}) {
  const { locale, messages } = useLanguage();
  const copy = messages.leagueMembers;
  const headId = useId();
  const value =
    measured && finiteNumber(move.expected_points_delta)
      ? signedFigure(move.expected_points_delta, locale)
      : null;
  const outgoing = useRef<HTMLDivElement>(null);
  const incoming = useRef<HTMLDivElement>(null);
  const gain = useRef<HTMLParagraphElement>(null);
  const pair = `${move.player_out?.player_id ?? "-"}>${move.player_in?.player_id ?? "-"}`;
  // The board moves when its place shows a new pair (the week's first decision, or a
  // switch that changes the pair), never on a re-render. A motion stopped before it ends
  // leaves the pair unclaimed so it can run again. That release is for StrictMode
  // (main.tsx): in development it runs this effect, its cleanup and the effect again at
  // once, and without the release the second run would find the pair claimed and the
  // board would never move. In a build it means a remount mid-motion that keeps the pair,
  // as a quick switch to a window with the same move, plays the arrival again.
  useEffect(() => {
    if (!claimPair(slot, pair)) return;
    const running = playBoard({
      outgoing: outgoing.current,
      incoming: incoming.current,
      gain: gain.current,
    });
    return () => {
      const unfinished = running.filter((animation) => animation.playState !== "finished");
      unfinished.forEach((animation) => animation.cancel());
      if (unfinished.length > 0) releasePair(slot, pair);
    };
  }, [slot, pair]);
  return (
    <article className={board.board} aria-labelledby={headId}>
      <h3 className={board.boardHead} id={headId}>
        {copy.boardChange(index + 1, count)}
      </h3>
      <div className={board.panels}>
        <BoardPanel
          kind="out"
          ref={outgoing}
          player={move.player_out}
          codes={codes}
          fixtures={fixtures}
          season={season}
          gameweek={gameweek}
        />
        <BoardPanel
          kind="in"
          ref={incoming}
          player={move.player_in}
          codes={codes}
          fixtures={fixtures}
          season={season}
          gameweek={gameweek}
        />
      </div>
      <p className={board.led} ref={gain}>
        {value !== null ? (
          <>
            <span className={board.ledValue}>{value}</span>
            <span className={board.ledLabel}>{copy.boardGainLabel}</span>
          </>
        ) : null}
      </p>
    </article>
  );
}
