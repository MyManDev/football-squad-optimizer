/**
 * The league's live week as a race (the owner's pick of 2026-12-27): a lane a member, the bar
 * their week so far against the best one, the members' mean as a line across the lanes, and
 * under the race the members whose place in the league's totals has changed. A lane opens to
 * the member's fifteen with the points each has: the eleven, then the bench.
 */

import { memo, useId, useState, type CSSProperties } from "react";

import { useLanguage } from "../../../../i18n/context";
import { ClubShirt } from "../../components/ClubShirt";
import { MoveArrow } from "../../components/memberIcons";
import { rowPoints, type LiveBoard, type LiveRow } from "../liveBoard";
import { wholePoints } from "../liveFormat";
import { barShare, type LeagueRace, type RaceLane } from "../leagueRace";
import styles from "./LeagueRace.module.css";

function Squad({ board }: { board: LiveBoard }) {
  const { locale, messages } = useLanguage();
  const copy = messages.live;
  const row = (pick: LiveRow) => (
    <li key={pick.elementId} className={styles.pick} data-counted={pick.counted || undefined}>
      <ClubShirt
        code={pick.code}
        name={pick.fullName}
        keeper={pick.position === "GK"}
        size="small"
      />
      <span className={styles.pickName}>{pick.name}</span>
      {pick.armband === "captain" && pick.multiplier >= 2 ? (
        <span className={styles.armband}>
          {messages.leagueMembers.captainMark}
          <span className={styles.times}> ×{pick.multiplier}</span>
        </span>
      ) : null}
      <span className={styles.pickPoints}>
        {pick.started ? wholePoints(rowPoints(pick), locale) : "–"}
      </span>
    </li>
  );
  const eleven = board.rows.filter((pick) => pick.group !== "bench");
  const bench = board.groups.bench;
  return (
    <div className={styles.squad}>
      <ul className={styles.picks}>{eleven.map(row)}</ul>
      <p className={styles.benchTitle}>{copy.groups.bench}</p>
      <ul className={styles.picks}>{bench.map(row)}</ul>
    </div>
  );
}

function Lane({
  lane,
  scale,
  mean,
  viewer,
  own,
  open,
  onToggle,
}: {
  lane: RaceLane;
  scale: number;
  mean: number;
  viewer: boolean;
  own: boolean;
  open: boolean;
  onToggle: () => void;
}) {
  const { locale, messages } = useLanguage();
  const copy = messages.live;
  const id = useId();
  const chip =
    lane.board.chip === null ? null : (messages.leagueMembers.chipNames[lane.board.chip] ?? null);
  const share = barShare(lane.net, scale);
  return (
    <li className={styles.lane} data-viewer={viewer || undefined} data-race-lane={lane.entryId}>
      <button
        type="button"
        className={styles.laneButton}
        aria-expanded={open}
        aria-controls={`${id}-squad`}
        onClick={onToggle}
      >
        <span className={styles.laneHead}>
          <span className={styles.place}>{lane.place}</span>
          <span className={styles.team}>{lane.name}</span>
          {viewer && own ? <span className={styles.you}>{copy.you}</span> : null}
          {chip !== null ? <span className={styles.chip}>{chip}</span> : null}
          <span className={styles.left}>{copy.leftToPlay(lane.board.left)}</span>
        </span>
        <span className={styles.track} aria-hidden="true">
          <span
            className={styles.mean}
            style={{ "--at": barShare(mean, scale) } as CSSProperties}
          />
          <span className={styles.fill} style={{ "--share": share } as CSSProperties} />
        </span>
        <span className={styles.net} data-race-net="">
          <span className="visually-hidden">{copy.livePoints} </span>
          {wholePoints(lane.net, locale)}
        </span>
      </button>
      {open ? (
        <div id={`${id}-squad`} className={styles.fold}>
          <Squad board={lane.board} />
        </div>
      ) : null}
    </li>
  );
}

function Moved({ lanes }: { lanes: readonly RaceLane[] }) {
  const { locale, messages } = useLanguage();
  const copy = messages.live;
  const id = useId();
  return (
    <section className={styles.moved} aria-labelledby={id} data-live-moved="">
      <h2 className={styles.movedTitle} id={id}>
        {copy.tableMoves}
      </h2>
      <ul className={styles.movedList}>
        {lanes.map((lane) => {
          const up = lane.placeNow < lane.placeBefore;
          const by = Math.abs(lane.placeBefore - lane.placeNow);
          return (
            <li key={lane.entryId} className={styles.movedRow}>
              <span className={styles.move} data-movement={up ? "up" : "down"}>
                <span aria-hidden="true">
                  <MoveArrow direction={up ? "up" : "down"} />
                  {by}
                </span>
                <span className="visually-hidden">
                  {messages.leagueMembers.movementLabel(up ? "up" : "down", by)}
                </span>
              </span>
              <span className={styles.movedTeam}>{lane.name}</span>
              <span className={styles.places}>
                {copy.placeChange(lane.placeBefore, lane.placeNow)}
              </span>
              <span className={styles.total}>{wholePoints(lane.total, locale)}</span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function LeagueRacePart({
  race,
  viewerEntry,
  own,
  moves,
}: {
  race: LeagueRace;
  /** The member the page is for: their lane is drawn in the member's colour. */
  viewerEntry: number;
  /** The page is the visitor's own: their lane reads "Sen". */
  own: boolean;
  /** The league's table is by total points: the members who moved in it are named. */
  moves: boolean;
}) {
  const { locale, messages } = useLanguage();
  const copy = messages.live;
  const [open, setOpen] = useState<number | null>(null);
  return (
    <>
      <section className={styles.race} aria-label={copy.league} data-live-race="">
        <p
          className={styles.scale}
          style={{ "--at": barShare(race.mean, race.scale) } as CSSProperties}
        >
          <span>
            {copy.meanShort} {wholePoints(race.mean, locale)}
          </span>
        </p>
        <ol className={styles.lanes}>
          {race.lanes.map((lane) => (
            <Lane
              key={lane.entryId}
              lane={lane}
              scale={race.scale}
              mean={race.mean}
              viewer={lane.entryId === viewerEntry}
              own={own}
              open={open === lane.entryId}
              onToggle={() =>
                setOpen((current) => (current === lane.entryId ? null : lane.entryId))
              }
            />
          ))}
        </ol>
      </section>
      {moves && race.moved.length > 0 ? <Moved lanes={race.moved} /> : null}
    </>
  );
}

export const LeagueRaceView = memo(LeagueRacePart);
