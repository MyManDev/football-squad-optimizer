import { Card } from "../../../design/components/Card";
import { useLanguage } from "../../../i18n/context";
import type { Messages } from "../../../i18n/messages";
import { points } from "../../../lib/format";
import { useMinuteClock } from "../../../lib/useMinuteClock";
import { availableWeek, calendarClock, weekState } from "../../../lib/weekState";
import { LeagueDataMissing } from "../data";
import { useLeagueScoreboard } from "../useLeagueReads";
import type { BoardFigures, PlayedBoard } from "../pages/playedBoard";
import type { LeagueViewEnvelope, Scoreboard } from "../types";
import { PlayedWeekMark } from "./PlayedWeekMark";
import styles from "./ScoreboardCard.module.css";

/**
 * The scoreboard as the League page shows it at its bottom: read, or say why not. A missing
 * file is the normal state before the first weekly run that writes it, so it reads as "not
 * published yet" rather than as an error; anything else is an error.
 */
export function ScoreboardSection({ played = null }: { played?: PlayedBoard | null }) {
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
  return <ScoreboardCard envelope={query.data} played={played} />;
}

export function ScoreboardCard({
  envelope,
  played = null,
}: {
  envelope: LeagueViewEnvelope<Scoreboard>;
  played?: PlayedBoard | null;
}) {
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
  const weeks = played
    ? [...finished.filter((week) => week.gameweek !== played.week.gameweek), played.week]
    : finished;
  const total = played?.total ?? view.cumulative;
  const through =
    played?.week.gameweek ??
    availableWeek(
      state.weeks.leagueTotal ?? total.through_gameweek,
      total.through_gameweek,
      total.through_gameweek === null ? [] : [total.through_gameweek],
    );
  const columns = scoreboardColumns(copy, locale, through === null ? null : total).filter(
    (column) => column.total !== null || weeks.some((week) => column.cell(week) !== null),
  );
  // The table is named by the columns it shows, never by one it left out.
  const caption = played ? copy.title : copy.caption(columns.map((column) => column.figure));
  // A cell without a figure is empty on screen; a screen reader says so in a word.
  const noFigure = <span className="visually-hidden">{copy.noFigure}</span>;
  return (
    <Card title={copy.title}>
      {weeks.length === 0 ? (
        <p className={styles.notice}>{copy.noGameweek}</p>
      ) : (
        <div className={styles.tableWrap} tabIndex={0} role="region" aria-label={caption}>
          <table className={styles.table}>
            <caption className="visually-hidden">{caption}</caption>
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
              {weeks.map((week) => (
                <tr key={week.gameweek}>
                  <th scope="row" className="num">
                    {week.gameweek}
                    {week.gameweek === played?.week.gameweek ? (
                      <>
                        {" "}
                        <PlayedWeekMark />
                      </>
                    ) : null}
                  </th>
                  {columns.map((column) => (
                    <td key={column.key} className={`${styles.right} num`}>
                      {column.cell(week) ?? noFigure}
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
                      {column.total ?? noFigure}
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

/**
 * One figure column of the table: its heading, the words the table's name gives it, its
 * text for a week and its cumulative text.
 */
interface ScoreboardColumn {
  key: string;
  heading: string;
  figure: string;
  cell: (week: BoardFigures) => string | null;
  total: string | null;
}

/**
 * The table's figure columns, in order; `total` is the cumulative row's figure when the table
 * draws that row. The caller leaves out a column with no figure in any week shown and no
 * total: a forwarded league's table has no Top-100 column, as no Top-100 capture is taken
 * for it. A column with a figure in some of the weeks stays, its other cells empty: the listed
 * league's Top-100 column carries the mean of each week its stored Top-100 captures cover and
 * is empty for the rest.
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
      figure: copy.figures.members,
      cell: (week) => shown(week.members_mean_net, 1),
      total: total === null ? null : shown(total.members_mean_total_points, 1),
    },
    {
      key: "top100",
      heading: copy.top100,
      figure: copy.figures.top100,
      cell: (week) => shown(week.top100?.mean_score ?? null, 1),
      total: null,
    },
    {
      key: "average",
      heading: copy.average,
      figure: copy.figures.average,
      cell: (week) => shown(week.average_entry_score, 0),
      total: total === null ? null : shown(total.average_entry_score, 0),
    },
    {
      key: "highest",
      heading: copy.highest,
      figure: copy.figures.highest,
      cell: (week) => shown(week.highest_score, 0),
      total: null,
    },
  ];
}
