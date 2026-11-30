import { Card } from "../../../design/components/Card";
import { useLanguage } from "../../../i18n/context";
import type { Messages } from "../../../i18n/messages";
import { points } from "../../../lib/format";
import { useMinuteClock } from "../../../lib/useMinuteClock";
import { availableWeek, calendarClock, weekState } from "../../../lib/weekState";
import { LeagueDataMissing } from "../data";
import { useLeagueScoreboard } from "../queries";
import type { LeagueViewEnvelope, Scoreboard, ScoreboardGameweek } from "../types";
import styles from "./ScoreboardCard.module.css";

/**
 * The scoreboard as the `/league` page shows it: read, or say why not. A missing file is
 * the normal state before the first weekly run that writes it, so it reads as "not
 * published yet" rather than as an error; anything else is an error.
 */
export function ScoreboardSection() {
  const { messages } = useLanguage();
  const copy = messages.leagueScoreboard;
  const query = useLeagueScoreboard();
  if (query.isPending) {
    return (
      <Card tone="muted" title={copy.title}>
        <p className={styles.notice}>{copy.loading}</p>
      </Card>
    );
  }
  if (query.isError) {
    return (
      <Card tone="muted" title={copy.title}>
        <p className={styles.notice}>
          {query.error instanceof LeagueDataMissing ? copy.notPublished : copy.notAvailable}
        </p>
      </Card>
    );
  }
  return <ScoreboardCard envelope={query.data} />;
}

export function ScoreboardCard({ envelope }: { envelope: LeagueViewEnvelope<Scoreboard> }) {
  const { locale, messages } = useLanguage();
  const copy = messages.leagueScoreboard;
  const view = envelope.payload;
  const now = useMinuteClock();
  const state = weekState({
    treeGameweek: null,
    events: view.gameweeks,
    fixtures: null,
    now: calendarClock(view, now),
  });
  const finished = view.gameweeks.filter(
    (week) =>
      state.finishedWeeks.includes(week.gameweek) &&
      state.weeks.scoreboard !== null &&
      week.gameweek <= state.weeks.scoreboard,
  );
  const total = view.cumulative;
  const through = availableWeek(
    state.weeks.leagueTotal ?? total.through_gameweek,
    total.through_gameweek,
    total.through_gameweek === null ? [] : [total.through_gameweek],
  );
  const columns = scoreboardColumns(copy, locale, through === null ? null : total).filter(
    (column) => column.total !== null || finished.some((week) => column.cell(week) !== null),
  );
  return (
    <Card title={copy.title}>
      {finished.length === 0 ? (
        <p className={styles.notice}>{copy.noGameweek}</p>
      ) : (
        <div className={styles.tableWrap} tabIndex={0} role="region" aria-label={copy.caption}>
          <table className={styles.table}>
            <caption className="visually-hidden">{copy.caption}</caption>
            <thead>
              <tr>
                <th scope="col">{copy.gameweek}</th>
                {columns.map((column) => (
                  <th key={column.key} scope="col" className={styles.right}>
                    {column.heading}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {finished.map((week) => (
                <tr key={week.gameweek}>
                  <th scope="row" className="num">
                    {week.gameweek}
                  </th>
                  {columns.map((column) => (
                    <td key={column.key} className={`${styles.right} num`}>
                      {column.cell(week) ?? "—"}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
            {through !== null && (
              <tfoot>
                <tr className={styles.total}>
                  <th scope="row">{copy.cumulative(through)}</th>
                  {columns.map((column) => (
                    <td key={column.key} className={`${styles.right} num`}>
                      {column.total ?? "—"}
                    </td>
                  ))}
                </tr>
              </tfoot>
            )}
          </table>
        </div>
      )}
    </Card>
  );
}

type ScoreboardCopy = Messages["leagueScoreboard"];

/** One figure column of the table: its heading, its text for a week, its cumulative text. */
interface ScoreboardColumn {
  key: string;
  heading: string;
  cell: (week: ScoreboardGameweek) => string | null;
  total: string | null;
}

/**
 * The table's figure columns, in order; `total` is the cumulative row when the table draws
 * one. A column without a figure in any week shown and without a total is left out by the caller, so a capture the producer did not take (the
 * Top-100 in most weeks) does not draw a column of dashes.
 */
function scoreboardColumns(
  copy: ScoreboardCopy,
  locale: string,
  total: Scoreboard["cumulative"] | null,
): ScoreboardColumn[] {
  const shown = (value: number | null, digits: number) =>
    value === null ? null : points(value, digits, locale);
  return [
    {
      key: "members",
      heading: copy.members,
      cell: (week) => shown(week.members_mean_net, 1),
      total: total === null ? null : shown(total.members_mean_total_points, 1),
    },
    {
      key: "top100",
      heading: copy.top100,
      cell: (week) => shown(week.top100?.mean_score ?? null, 1),
      total: null,
    },
    {
      key: "average",
      heading: copy.average,
      cell: (week) => shown(week.average_entry_score, 0),
      total: total === null ? null : shown(total.average_entry_score, 0),
    },
    {
      key: "highest",
      heading: copy.highest,
      cell: (week) => shown(week.highest_score, 0),
      total: null,
    },
  ];
}
