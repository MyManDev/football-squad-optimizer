import { useId, type CSSProperties } from "react";

import { useLanguage } from "../../../i18n/context";
import { clubCode, type ClubCodes } from "../../../lib/clubs";
import { figure } from "../../../lib/format";
import type { CoachAbsence } from "../advice/coachAbsences";
import type { ModelChange } from "../advice/modelSwitch";
import type { PlayerFlag } from "../livePlayers/playerFlags";
import { ClubShirt } from "./ClubShirt";
import { CoachNewsMark } from "./CoachNews";
import styles from "./MemberPitch.module.css";
import { playerPoints, type PitchPointsKind } from "./playerPoints";
import { priceText } from "./plateFacts";
export type { PitchPointsKind } from "./playerPoints";

/**
 * One player as the pitch draws them: a name plate on the grass, white or in club colours,
 * with the player's shirt in their club's colours on it or above it.
 */
export interface PitchPlayer {
  playerId: number;
  name: string;
  shortName: string;
  /** The published position code: GK, DEF, MID or FWD. */
  position: string;
  team: string;
  /** Expected points; null where the document states none, which is never drawn as 0. */
  expectedPoints: number | null;
  eventPoints?: number | null;
  captain: boolean;
  vice: boolean;
  /** Arrives with this plan's transfers. */
  isNew: boolean;
  /** The buying price in tenths, where a document states it. */
  priceTenths?: number | null;
  /** This week's opponent as the plate prints it (plateFacts.ts), or null where unknown. */
  opponent?: string | null;
  /** FPL's flag on him, where its newest word takes points away (livePlayers/playerFlags.ts). */
  flag?: PlayerFlag | null;
}

const LINES = ["GK", "DEF", "MID", "FWD"] as const;

/** A plate's height across: the name, the club and figure, then the week's facts. */
const PLATE_ACROSS = 58;

/** Vertical distance between plate centres in a line of `count`, horizontal layout. */
function lineStep(count: number): number {
  return count <= 3 ? 84 : count === 4 ? 70 : 64;
}

/** A line of `count` plates from the first top edge to the last bottom edge. */
function lineSpan(count: number): number {
  return count <= 1 ? PLATE_ACROSS : (count - 1) * lineStep(count) + PLATE_ACROSS;
}

/** The horizontal pitch's height: 320 px for up to four in a line, taller for five. */
function horizontalHeight(counts: readonly number[]): number {
  return Math.max(320, lineSpan(Math.max(1, ...counts)) + 48);
}

/** The plate's third line: this week's opponent and the price, where either is known. */
function Facts({
  opponent,
  priceTenths,
  className,
}: {
  opponent?: string | null;
  priceTenths?: number | null;
  className: string;
}) {
  const { locale } = useLanguage();
  const price =
    typeof priceTenths === "number" && Number.isFinite(priceTenths)
      ? priceText(priceTenths, locale)
      : null;
  if (!opponent && !price) return null;
  return (
    <span className={className} data-plate-facts="">
      {opponent ? <span>{opponent}</span> : null}
      {price ? <span>{price}</span> : null}
    </span>
  );
}

/** A plate's parts that depend on the plan shown before it (#1131). */
export type PlateChange = Pick<ModelChange, "key" | "changed"> | null;

function Plate({
  player,
  codes,
  changed,
  news,
  onSelectPlayer,
  pointsKind = "expected",
}: {
  player: PitchPlayer;
  codes: ClubCodes;
  /** Brought in by a switch of prediction model: said in the plate's text, as 'New' is. */
  changed: boolean;
  news?: CoachAbsence;
  onSelectPlayer?: (id: number) => void;
  pointsKind?: PitchPointsKind;
}) {
  const { language, locale, messages } = useLanguage();
  const code = clubCode(player.team, codes);
  const keeper = player.position === "GK";
  const shortName = player.shortName.trim() || player.name;
  const points = playerPoints(player, pointsKind);
  // The shirt is drawn three ways and the stylesheet shows the one the pitch has room for:
  // large above the plate where an upright pitch is tall enough for it, otherwise small in
  // the plate where the club swatch stood, before the name across and before the code
  // upright. It is in club colours on the white plate.
  return (
    <div className={styles.plate} data-plate="">
      {onSelectPlayer ? (
        <button
          type="button"
          className={styles.playerButton}
          aria-label={`${player.name}: ${language === "tr" ? "Oyuncu ayrıntıları" : "Player details"}`}
          onClick={(event) => {
            event.currentTarget.focus({ preventScroll: true });
            onSelectPlayer(player.playerId);
          }}
        />
      ) : null}
      {player.flag ? (
        <span
          className={styles.flag}
          data-level={player.flag.level}
          data-player-flag=""
          role="img"
          aria-label={flagLabel(player.flag)}
        >
          !
        </span>
      ) : null}
      <span className={styles.name} title={player.name}>
        <ClubShirt
          code={code}
          name={player.name}
          keeper={keeper}
          size="small"
          className={styles.shirtAcross}
        />
        <span className={styles.nameText} aria-hidden={shortName !== player.name || undefined}>
          {shortName}
        </span>
      </span>
      {shortName !== player.name ? <span className="visually-hidden">{player.name}</span> : null}
      {changed ? (
        <span className="visually-hidden"> {messages.leagueMembers.modelChangedMark}</span>
      ) : null}
      <span className={styles.code}>
        <ClubShirt
          code={code}
          name={player.name}
          keeper={keeper}
          size="small"
          className={styles.shirtUpright}
        />
        <span className={styles.codeText}>{code ?? player.team}</span>
      </span>
      {news || (points !== null && Number.isFinite(points)) ? (
        <span className={styles.xp} data-points-kind={pointsKind} data-player-points={points}>
          {points !== null && Number.isFinite(points) ? (
            <>
              {pointsKind === "actual" ? points.toLocaleString(locale) : figure(points, locale)}
              <span className="visually-hidden">
                {" "}
                {pointsKind === "actual"
                  ? messages.leagueMembers.pointsLabel
                  : messages.leagueMembers.pointsUnitSpoken}
              </span>
            </>
          ) : null}
          {news ? <CoachNewsMark news={news} name={player.name} /> : null}
        </span>
      ) : null}
      <Facts opponent={player.opponent} priceTenths={player.priceTenths} className={styles.facts} />
      {player.isNew ? <span className={styles.new}>{messages.leagueMembers.boardNew}</span> : null}
      {player.captain ? (
        <span className={styles.mark} role="img" aria-label={messages.squad.captainLabel}>
          {messages.leagueMembers.captainMark}
        </span>
      ) : player.vice ? (
        <span
          className={`${styles.mark} ${styles.vice}`}
          role="img"
          aria-label={messages.squad.viceCaptainLabel}
        >
          {messages.leagueMembers.viceMark}
        </span>
      ) : null}
      {/* Last, so the plate's text still starts with the name. */}
      <ClubShirt
        code={code}
        name={player.name}
        keeper={keeper}
        size="large"
        className={styles.shirtAbove}
      />
    </div>
  );
}

/**
 * The eleven on a marked pitch.
 *
 * One list, one item per line in the order GK, DEF, MID, FWD, whatever way the pitch is
 * drawn. It is drawn across (own goal on the left, attacking to the right) where it has
 * 640 px, and upright (own goal at the bottom) where it has less: the stylesheet decides
 * with a container query, and the description names the direction for a screen reader.
 *
 * The midfield is centred on the halfway line in both drawings, the defence and the attack
 * stand at mirrored distances from it, and the keeper stands at the own goal.
 */
export function MemberPitch({
  players,
  codes,
  modelChange = null,
  news,
  onSelectPlayer,
  pointsKind = "expected",
}: {
  players: PitchPlayer[];
  codes: ClubCodes;
  /**
   * The players a switch of prediction model brought into this plan (#1131): each of them is
   * marked, with the mark named in its plate's text. The one short rise is the squad's to
   * start, over the pitch and the bench together.
   */
  modelChange?: PlateChange;
  news?: ReadonlyMap<number, CoachAbsence>;
  onSelectPlayer?: (id: number) => void;
  pointsKind?: PitchPointsKind;
}) {
  const { messages } = useLanguage();
  const copy = messages.leagueMembers;
  const describedBy = useId();
  const lines = LINES.map((position) => ({
    position,
    players: players.filter((player) => player.position === position),
  }));
  const height = horizontalHeight(lines.map((line) => line.players.length));
  return (
    <div
      className={styles.wrap}
      data-mark="pitch"
      data-zone="pitch"
      style={{ "--hh": `${height}px` } as CSSProperties}
    >
      <p id={describedBy} className="visually-hidden">
        <span className={styles.descAcross}>{copy.pitchHorizontal}</span>
        <span className={styles.descUpright}>{copy.pitchVertical}</span>
      </p>
      <div className={styles.field}>
        <div className={styles.markings} aria-hidden="true">
          <span className={styles.boundary} />
          <span className={styles.halfway} />
          <span className={styles.circle} />
          <span className={styles.centreSpot} />
          {(["own", "far"] as const).map((end) => (
            <span key={end} className={styles[end]}>
              <span className={styles.box} />
              <span className={styles.goalArea} />
              <span className={styles.penaltySpot} />
              <span className={styles.arc} />
              <span className={styles.goal} />
            </span>
          ))}
        </div>
        <div
          className={styles.lines}
          role="list"
          aria-label={messages.squad.pitchLabel}
          aria-describedby={describedBy}
        >
          {lines.map((line) =>
            line.players.length === 0 ? null : (
              <div
                key={line.position}
                className={styles.line}
                data-line={line.position.toLowerCase()}
                role="listitem"
                aria-label={messages.positions[line.position]}
                style={
                  {
                    "--n": line.players.length,
                    "--step": `${lineStep(line.players.length)}px`,
                  } as CSSProperties
                }
              >
                {line.players.map((player, index) => (
                  <div
                    key={player.playerId}
                    className={styles.token}
                    style={{ "--i": index } as CSSProperties}
                    data-model-changed={modelChange?.changed.has(player.playerId) ? "" : undefined}
                  >
                    <div data-player-motion={player.playerId}>
                      <Plate
                        pointsKind={pointsKind}
                        player={player}
                        codes={codes}
                        news={news?.get(player.playerId)}
                        changed={modelChange?.changed.has(player.playerId) ?? false}
                        onSelectPlayer={onSelectPlayer}
                      />
                    </div>
                  </div>
                ))}
              </div>
            ),
          )}
        </div>
      </div>
    </div>
  );
}

/** One bench player, in the order the game's automatic substitutions walk the bench. */
export interface BenchPlayer {
  playerId: number;
  name: string;
  shortName: string;
  position: string;
  team: string;
  expectedPoints: number | null;
  eventPoints?: number | null;
  /** The published order, or null where none is published (shown as a hyphen, last). */
  order: number | null;
  priceTenths?: number | null;
  opponent?: string | null;
  /** FPL's flag on him, where its newest word takes points away. */
  flag?: PlayerFlag | null;
}

/** FPL's flag as words a screen reader says: 'Şüpheli: Darbe'. */
function flagLabel(flag: PlayerFlag): string {
  return flag.reason ? `${flag.word}: ${flag.reason}` : flag.word;
}

/**
 * The bench under the pitch, read left to right in the published order. A player a switch of
 * prediction model brought onto it from outside the squad is marked as a changed plate is,
 * with the mark named in the item's text.
 */
export function MemberBench({
  players,
  codes,
  modelChange = null,
  news,
  onSelectPlayer,
  pointsKind = "expected",
}: {
  players: BenchPlayer[];
  codes: ClubCodes;
  modelChange?: PlateChange;
  news?: ReadonlyMap<number, CoachAbsence>;
  onSelectPlayer?: (id: number) => void;
  pointsKind?: PitchPointsKind;
}) {
  const { language, locale, messages } = useLanguage();
  const copy = messages.leagueMembers;
  const titleId = useId();
  if (players.length === 0) return null;
  return (
    <section className={styles.bench} aria-labelledby={titleId} data-mark="bench">
      <div className={styles.benchInner}>
        <h3 className={styles.benchTitle} id={titleId}>
          {copy.bench}
        </h3>
        <ol className={styles.benchList}>
          {players.map((player) => {
            const code = clubCode(player.team, codes);
            const shortName = player.shortName.trim() || player.name;
            const changed = modelChange?.changed.has(player.playerId) ?? false;
            const points = playerPoints(player, pointsKind);
            return (
              <li
                key={player.playerId}
                className={styles.benchItem}
                data-model-changed={changed ? "" : undefined}
                data-player-motion={player.playerId}
              >
                <span className={styles.benchOrder}>{player.order ?? "-"}</span>
                <strong className={styles.benchName} data-plate="">
                  <span aria-hidden={shortName !== player.name || undefined}>{shortName}</span>
                  {shortName !== player.name ? (
                    <span className="visually-hidden">{player.name}</span>
                  ) : null}
                  {changed ? (
                    <span className="visually-hidden"> {copy.modelChangedMark}</span>
                  ) : null}
                </strong>
                <span className={styles.benchMeta}>
                  {player.flag ? (
                    <span
                      className={styles.benchFlag}
                      data-level={player.flag.level}
                      data-player-flag=""
                    >
                      {player.flag.word}
                      {player.flag.reason ? (
                        <span className="visually-hidden">: {player.flag.reason}</span>
                      ) : null}
                    </span>
                  ) : null}
                  <ClubShirt
                    code={code}
                    name={player.name}
                    keeper={player.position === "GK"}
                    size="small"
                  />
                  <span className={code ? styles.benchCode : undefined}>{code ?? player.team}</span>
                  {Object.hasOwn(messages.positionCodes, player.position) ? (
                    <span>
                      {" · "}
                      {
                        messages.positionCodes[
                          player.position as keyof typeof messages.positionCodes
                        ]
                      }
                    </span>
                  ) : null}
                </span>
                <Facts
                  opponent={player.opponent}
                  priceTenths={player.priceTenths}
                  className={styles.benchFacts}
                />
                {news?.has(player.playerId) || (points !== null && Number.isFinite(points)) ? (
                  <span
                    className={styles.benchXp}
                    data-points-kind={pointsKind}
                    data-player-points={points}
                  >
                    {points !== null && Number.isFinite(points) ? (
                      <>
                        {pointsKind === "actual"
                          ? points.toLocaleString(locale)
                          : figure(points, locale)}
                        <span className="visually-hidden">
                          {" "}
                          {pointsKind === "actual"
                            ? messages.leagueMembers.pointsLabel
                            : messages.leagueMembers.pointsUnitSpoken}
                        </span>
                      </>
                    ) : null}
                    {news?.get(player.playerId) ? (
                      <CoachNewsMark news={news.get(player.playerId)!} name={player.name} />
                    ) : null}
                  </span>
                ) : null}
                {onSelectPlayer ? (
                  <button
                    type="button"
                    className={styles.playerButton}
                    aria-label={`${player.name}: ${language === "tr" ? "Oyuncu ayrıntıları" : "Player details"}`}
                    onClick={(event) => {
                      event.currentTarget.focus({ preventScroll: true });
                      onSelectPlayer(player.playerId);
                    }}
                  />
                ) : null}
              </li>
            );
          })}
        </ol>
      </div>
    </section>
  );
}
