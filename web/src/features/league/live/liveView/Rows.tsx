import { memo, useId, type ReactNode, type Ref } from "react";
import { useLanguage } from "../../../../i18n/context";
import { ClubShirt } from "../../components/ClubShirt";
import { BoardArrow } from "../../components/memberIcons";
import {
  LIVE_GROUPS,
  rowPoints,
  type LiveBoard,
  type LiveGroup,
  type LiveRow,
  type RecapItem,
} from "../liveBoard";
import { signedWhole, wholePoints } from "../liveFormat";
import { LiveNumber } from "../LiveNumber";
import styles from "../LivePage.module.css";
import { rowLabel, scoreLine, subLine, type ScoreLine } from "../liveRowText";

/** A started match on a row's line: the pick's own club in weight, then the minute or his minutes. */
function ScoreLineText({ line, locale }: { line: ScoreLine; locale: string }) {
  const { score } = line;
  const club = (code: string, own: boolean) =>
    own ? <strong className={styles.ownClub}>{code}</strong> : code;
  return (
    <>
      {club(score.home, score.own === "home")} {wholePoints(score.homeGoals, locale)}-
      {wholePoints(score.awayGoals, locale)} {club(score.away, score.own === "away")}
      {line.minute !== null ? (
        <>
          {" · "}
          <span className={styles.matchMinute} data-live-minute="">
            {line.minute}
          </span>
        </>
      ) : line.tail !== null ? (
        ` · ${line.tail}`
      ) : null}
    </>
  );
}

/** An assist's mark: the red square with a white A. */
const ASSIST_MARK = "🅰️";

/**
 * A ball per goal, a red A per assist and a card: three drawn, then the count. A row's glyphs
 * (`marked`) carry what its motion finds them by.
 */
function Glyphs({
  goals,
  assists,
  card,
  marked = false,
}: {
  goals: number;
  assists: number;
  card: boolean;
  marked?: boolean;
}) {
  const mark = (kind: string) => (marked ? kind : undefined);
  const repeat = (count: number, kind: string, glyph: (index: number) => ReactNode) =>
    count <= 3 ? (
      Array.from({ length: count }, (_, index) => glyph(index))
    ) : (
      <>
        {glyph(0)}
        <span className={styles.times} data-live-glyph={mark(`${kind}-more`)}>
          ×{count}
        </span>
      </>
    );
  if (goals === 0 && assists === 0 && !card) return null;
  return (
    <span className={styles.glyphs}>
      {repeat(goals, "goal", (index) => (
        <BallIcon key={`g${index}`} glyph={mark("goal")} />
      ))}
      {repeat(assists, "assist", (index) => (
        <span key={`a${index}`} className={styles.assist} data-live-glyph={mark("assist")}>
          {ASSIST_MARK}
        </span>
      ))}
      {card ? <span className={styles.card} data-live-glyph={mark("card")} /> : null}
    </span>
  );
}

export function BallIcon({
  className = styles.ball,
  glyph,
}: {
  className?: string;
  glyph?: string;
}) {
  return (
    <svg
      className={className}
      viewBox="0 0 16 16"
      aria-hidden="true"
      focusable="false"
      data-live-glyph={glyph}
    >
      <circle cx="8" cy="8" r="7" />
      <path className={styles.patch} d="M8 4.6l2.6 1.9-1 3.1H6.4l-1-3.1z" />
      <path
        className={styles.seams}
        d="M8 1v3.6M10.6 6.5l3.6-1.2M9.6 9.6l2 3.1M6.4 9.6l-2 3.1M5.4 6.5L1.8 5.3"
      />
    </svg>
  );
}

function RowPart({ row }: { row: LiveRow }) {
  const { locale, messages } = useLanguage();
  const copy = messages.live;
  // A pick the scorer does not count brings the member nothing: its row tells no event and no
  // state, neither in words nor in its edge and arrow.
  const state = row.counted ? row.state : null;
  const arrow = state === "up" ? "up" : state === "down" ? "down" : null;
  const line = scoreLine(row, copy, locale);
  return (
    <li
      className={styles.row}
      aria-label={rowLabel(row, messages, locale)}
      data-live-row={row.elementId}
      data-state={state ?? undefined}
      data-counted={row.counted ? "" : undefined}
    >
      <span className={styles.edge} data-live-edge="" aria-hidden="true" />
      <span className={styles.rowBody} aria-hidden="true" data-live-body="">
        <ClubShirt
          code={row.code}
          name={row.fullName}
          keeper={row.position === "GK"}
          size="large"
          className={styles.shirt}
        />
        <span className={styles.rowText}>
          <span className={styles.rowName}>
            <span className={styles.name}>{row.name}</span>
            {row.armband === "captain" ? (
              <span className={styles.armband} data-live-armband="">
                {messages.leagueMembers.captainMark}
                {row.multiplier >= 2 ? (
                  <span className={styles.times}> ×{row.multiplier}</span>
                ) : null}
              </span>
            ) : row.armband === "vice" ? (
              <span className={styles.vice}>{messages.leagueMembers.viceMark}</span>
            ) : null}
            {row.autosub !== null ? (
              <span className={styles.autosub} data-autosub={row.autosub}>
                {row.autosub === "in" ? messages.leagueMembers.in : messages.leagueMembers.out}
              </span>
            ) : null}
            {row.phase === "playing" ? <span className={styles.dot} /> : null}
            {row.counted ? (
              <Glyphs goals={row.goals} assists={row.assists} card={row.card} marked />
            ) : null}
          </span>
          <span className={styles.subLine}>
            {line === null ? (
              subLine(row, copy, locale)
            ) : (
              <ScoreLineText line={line} locale={locale} />
            )}
          </span>
        </span>
        <span className={styles.points} data-live-points="">
          {row.started ? (
            <LiveNumber
              className={styles.pointsValue}
              value={rowPoints(row)}
              format={(value) => wholePoints(value, locale)}
            />
          ) : (
            <span className={styles.pointsValue}>–</span>
          )}
          <span className={styles.arrow} data-live-arrow="">
            {arrow ? <BoardArrow direction={arrow} /> : null}
          </span>
        </span>
      </span>
    </li>
  );
}

function GroupsPart({ board, ref }: { board: LiveBoard; ref?: Ref<HTMLDivElement> }) {
  const { locale, messages } = useLanguage();
  const copy = messages.live;
  const id = useId();
  return (
    <div ref={ref} className={styles.groups} data-zone="live-players">
      {LIVE_GROUPS.map((group: LiveGroup) => {
        const rows = board.groups[group];
        if (rows.length === 0) return null;
        const heading = `${id}-${group}`;
        return (
          <section key={group} className={styles.group} aria-labelledby={heading}>
            <h2 className={styles.groupTitle} id={heading} data-live-group={group}>
              {group === "playing" ? <span className={styles.dot} aria-hidden="true" /> : null}
              <span>{copy.groups[group]}</span>
              {group === "bench" ? null : (
                <span className={styles.groupCount}>{wholePoints(rows.length, locale)}</span>
              )}
            </h2>
            <ul className={styles.rows}>
              {rows.map((row) => (
                <Row key={row.elementId} row={row} />
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

function RecapPart({ items, ref }: { items: readonly RecapItem[]; ref?: Ref<HTMLElement> }) {
  const { locale, messages } = useLanguage();
  const copy = messages.live;
  const id = useId();
  return (
    <section ref={ref} className={styles.recap} aria-labelledby={id} data-zone="live-recap">
      <h2 className={styles.sectionTitle} id={id}>
        {copy.sinceLastLook}
      </h2>
      <ul className={styles.recapList}>
        {items.map((item) => (
          <li
            key={item.elementId}
            className={styles.recapItem}
            data-live-recap-item={item.elementId}
            aria-label={[
              item.name,
              item.goals > 0 ? `${copy.goal} ${wholePoints(item.goals, locale)}` : null,
              item.assists > 0 ? `${copy.assist} ${wholePoints(item.assists, locale)}` : null,
              item.card ? copy.card : null,
              item.change !== 0 ? signedWhole(item.change, locale) : null,
            ]
              .filter((part): part is string => part !== null)
              .join(", ")}
          >
            <span className={styles.recapBody} aria-hidden="true">
              <Glyphs goals={item.goals} assists={item.assists} card={item.card} />
              <span className={styles.name}>{item.name}</span>
              {item.change !== 0 ? (
                <span className={styles.change} data-sign={item.change > 0 ? "up" : "down"}>
                  {signedWhole(item.change, locale)}
                </span>
              ) : null}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

const Row = memo(RowPart);

export const Groups = memo(GroupsPart);

export const Recap = memo(RecapPart);
