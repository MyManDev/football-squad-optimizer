import type { CSSProperties } from "react";
import { useLanguage } from "../../../../i18n/context";
import { points, signedFigure } from "../../../../lib/format";
import type { AdviceMove, EntryAdvice, EntrySquad } from "../../types";
import board from "../MemberDecision.module.css";
import { finiteNumber } from "./adviceFacts";

/**
 * What the plan is worth against doing nothing, on the same basis as the boards and the
 * lineup total: the figure, and beside it a sentence only where the figure needs one (a
 * transfer cost not yet deducted). Where every board's share is published and none is below zero they are drawn
 * as one stacked bar at a fixed scale; otherwise the shares are listed with their signs.
 * A document without the gain gets no figure, not a zero. Under it, the transfers this
 * week uses of the free ones held and the week's hit charge, each only where published.
 */
export function GainStrip({
  view,
  squad,
  measured,
}: {
  view: EntryAdvice;
  squad: EntrySquad;
  measured: boolean;
}) {
  const { locale, messages } = useLanguage();
  const copy = messages.leagueMembers;
  const gain = view.expected_gain_vs_hold;
  const hits = view.transfer_hit_points;
  const shares = view.moves.map((move) => move.expected_points_delta);
  const allShares = measured && shares.length > 0 && shares.every(finiteNumber);
  const stacked =
    allShares && finiteNumber(gain) && gain > 0 && shares.every((share) => (share ?? 0) >= 0);
  const freeKnown =
    squad.free_transfers_known === true &&
    Number.isSafeInteger(squad.free_transfers) &&
    squad.free_transfers >= 0;
  // A Wildcard or Free Hit week makes its moves without spending a free transfer (the
  // planner pins the ones used to zero and keeps those held), so it says that instead.
  const weekChip = view.chip ?? view.chip_choice?.chip ?? null;
  const unlimited = weekChip === "wildcard" || weekChip === "freehit";
  const facts = [
    // Free transfers used of those held: a move beyond them is a hit, stated beside it.
    freeKnown && view.moves.length > 0
      ? unlimited
        ? copy.freeTransfersKeptUnderChip(
            copy.chipNames[weekChip] ?? weekChip,
            squad.free_transfers,
          )
        : copy.freeTransfersUsed(
            Math.min(view.moves.length, squad.free_transfers),
            squad.free_transfers,
          )
      : null,
    finiteNumber(hits) && view.moves.length > 0
      ? copy.hitPointsFact(hits.toLocaleString(locale, { maximumFractionDigits: 1 }))
      : null,
  ].filter((fact): fact is string => fact !== null);
  const moves = view.moves.length;
  if (!finiteNumber(gain) && facts.length === 0 && moves === 0) return null;
  const caption =
    finiteNumber(hits) && hits > 0 ? copy.gainCaptionBeforeCost(points(hits, 1, locale)) : null;
  const shortName = (move: AdviceMove) => move.player_in?.short_name || move.player_in?.name || "";
  return (
    <div className={board.gain}>
      <div className={board.gainTop}>
        {finiteNumber(gain) || moves > 0 ? (
          <div className={board.headline}>
            {finiteNumber(gain) ? (
              <p className={board.gainHead}>
                <strong
                  className={board.gainFigure}
                  data-sign={gain >= 0.005 ? "up" : gain <= -0.005 ? "down" : undefined}
                  data-arrival="gain"
                >
                  {signedFigure(gain, locale)}
                </strong>
                {caption !== null ? (
                  <>
                    {" "}
                    <span className={board.gainCaption}>{caption}</span>
                  </>
                ) : (
                  // Nothing to read beside the figure, so it is named for a screen reader only.
                  <span className="visually-hidden"> {copy.boardGainLabel}</span>
                )}
              </p>
            ) : null}
            {/* How many changes make the figure, as the boards under it count them. */}
            {moves > 0 ? (
              <p className={board.moves}>
                <span className={board.movesLabel}>{copy.storyTransfers}</span>{" "}
                <span className={board.movesCount}>{copy.storyMoves(moves)}</span>
              </p>
            ) : null}
          </div>
        ) : null}
        {facts.length > 0 ? (
          <ul className={board.facts}>
            {facts.map((fact) => (
              <li key={fact}>{fact}</li>
            ))}
          </ul>
        ) : null}
      </div>
      {stacked ? (
        <div className={board.bar} aria-hidden="true">
          <div
            className={board.segments}
            data-arrival="bar"
            style={
              {
                "--total": shares.reduce<number>((sum, share) => sum + (share ?? 0), 0),
              } as CSSProperties
            }
          >
            {view.moves.map((move, index) => {
              const share = move.expected_points_delta!;
              // Room for a label is judged at the phone's scale, the narrower of the two.
              const room = share * 80;
              const label =
                room >= 120
                  ? `${shortName(move)} ${signedFigure(share, locale)}`
                  : room >= 44
                    ? signedFigure(share, locale)
                    : "";
              return (
                <span
                  key={move.move_id}
                  className={index % 2 === 0 ? board.segment : `${board.segment} ${board.alt}`}
                  style={{ "--share": share } as CSSProperties}
                >
                  {label}
                </span>
              );
            })}
          </div>
          <span className={board.tick}>{signedFigure(gain!, locale)}</span>
        </div>
      ) : allShares && view.moves.length > 1 ? (
        <p className={board.gainList}>
          {view.moves.map((move, index) => (
            <span key={move.move_id}>
              {index > 0 ? " · " : null}
              <span className={board.gainItem}>
                {shortName(move)} {signedFigure(move.expected_points_delta!, locale)}
              </span>
            </span>
          ))}
        </p>
      ) : null}
    </div>
  );
}
