import { CountingNumber } from "../../../../design/CountingNumber";
import { useLanguage } from "../../../../i18n/context";
import { points } from "../../../../lib/format";
import { WeekLineup } from "../../advice/WeekLineup";
import { TOP100_COPY } from "../../advice/top100Copy";
import type { AdvicePlayer, EntryAdvice } from "../../types";
import styles from "../LeagueMemberPage.module.css";
import { finiteNumber } from "./adviceFacts";

/**
 * A three- or five-week window: one row per gameweek (transfers, hit points, chip,
 * expected points). The moves and the lineup above are the first week's; the rest of the
 * window lives here. Rendered only when the producer published it, so a one-week document shows
 * nothing extra. The table never scrolls sideways: on a phone each week is a block of its
 * own, the week and its expected points on the first line, then who comes in, who goes
 * out, the hit points and the chip, each under its column's name.
 */
export function WindowSection({ view }: { view: EntryAdvice }) {
  const { locale, messages } = useLanguage();
  const copy = messages.leagueMembers;
  const weeks = view.plan_weeks;
  if (!weeks || weeks.length === 0) return null;
  // Each player by the name the game gives him, as the pitch and the moves name him.
  const names = (players: AdvicePlayer[]) =>
    players.length === 0
      ? copy.rivalPlayersNone
      : players.map((player) => player.short_name.trim() || player.name).join(", ");
  const title = copy.windowTitle(weeks.length);
  return (
    <section className={styles.window} aria-label={title}>
      <h3 className={styles.lineupTitle}>{title}</h3>
      {/* The roles are stated because a phone lays each week out as a block, and a table
          whose parts change their display must still read as a table. */}
      <table className={styles.windowTable} role="table">
        <thead role="rowgroup">
          <tr role="row">
            <th scope="col" role="columnheader" className={styles.weekColumn}>
              {copy.windowWeek}
            </th>
            <th scope="col" role="columnheader">
              {copy.in}
            </th>
            <th scope="col" role="columnheader">
              {copy.out}
            </th>
            <th scope="col" role="columnheader" className={`${styles.right} ${styles.hitsColumn}`}>
              {copy.windowHits}
            </th>
            <th scope="col" role="columnheader" className={styles.chipColumn}>
              {copy.chipLabel}
            </th>
            <th
              scope="col"
              role="columnheader"
              className={`${styles.right} ${styles.pointsColumn}`}
            >
              {copy.windowPoints}
            </th>
          </tr>
        </thead>
        <tbody role="rowgroup">
          {weeks.map((week) => (
            <tr key={week.gameweek} role="row">
              <th scope="row" role="rowheader" className={`${styles.weekCell} num`}>
                {copy.windowWeekOf(week.gameweek)}
              </th>
              <td role="cell" className={styles.inCell} data-label={copy.in}>
                {names(week.transfers_in)}
              </td>
              <td role="cell" className={styles.outCell} data-label={copy.out}>
                {names(week.transfers_out)}
              </td>
              <td
                role="cell"
                className={`${styles.right} ${styles.hitsCell} num`}
                data-label={copy.windowHits}
              >
                {points(week.transfer_hit_points, 0, locale)}
              </td>
              <td role="cell" className={styles.chipCell} data-label={copy.chipLabel}>
                {week.chip ? (copy.chipNames[week.chip] ?? week.chip) : copy.rivalPlayersNone}
              </td>
              <td
                role="cell"
                className={`${styles.right} ${styles.pointsCell} num`}
                data-label={copy.windowPoints}
              >
                {points(week.expected_points, 1, locale)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {weeks.map(
        (week) =>
          week.lineup && (
            <WeekLineup key={week.gameweek} gameweek={week.gameweek} lineup={week.lineup} />
          ),
      )}
    </section>
  );
}

export function WindowComparison({
  view,
  control,
}: {
  view: EntryAdvice;
  control: EntryAdvice | null;
}) {
  const { locale, language } = useLanguage();
  const copy = TOP100_COPY[language];
  if (
    !control ||
    view.window <= 1 ||
    (view.mode === "saf-puan" && !view.top100) ||
    !view.source_snapshot_id ||
    view.source_snapshot_id !== control.source_snapshot_id ||
    view.entry_id !== control.entry_id ||
    view.league_id !== control.league_id ||
    view.window !== control.window ||
    view.season !== control.season ||
    view.gameweek !== control.gameweek ||
    control.mode !== "saf-puan" ||
    control.top100 !== undefined ||
    control.evidence !== undefined ||
    control.chip != null
  )
    return null;
  const total = (plan: EntryAdvice): number | null => {
    const weeks = plan.plan_weeks;
    if (
      !weeks ||
      weeks.length !== plan.window ||
      weeks.some(
        (week, index) =>
          week.gameweek !== plan.gameweek + index ||
          !finiteNumber(week.expected_points) ||
          !finiteNumber(week.transfer_hit_points),
      )
    )
      return null;
    const value = weeks.reduce(
      (sum, week) => sum + week.expected_points - week.transfer_hit_points,
      0,
    );
    return Number.isFinite(value) ? value : null;
  };
  const selected = total(view),
    pure = total(control);
  if (selected === null || pure === null) return null;
  return (
    <section aria-label={copy.windowComparisonTitle}>
      <h3 className={styles.lineupTitle}>{copy.windowComparisonTitle}</h3>
      <dl className={styles.armband}>
        <div>
          <dt>{copy.windowSelectedTotal}</dt>
          <dd className="num">
            <CountingNumber
              countKey={`window-total:${view.league_id}:${view.entry_id}:${view.gameweek}:${view.window}`}
              value={selected}
              format={(value) => points(value, 1, locale)}
            />
          </dd>
        </div>
        <div>
          <dt>{copy.windowPureTotal}</dt>
          <dd className="num">{points(pure, 1, locale)}</dd>
        </div>
      </dl>
    </section>
  );
}
