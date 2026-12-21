import { memberAddress } from "../../../lib/leagueAddresses";
import { useLeague, useLeagueId } from "../useLeague";
import { Fragment, useEffect, useRef, useState, type MouseEvent, type Ref } from "react";
import { Link, useParams } from "react-router";

import { recordUsage } from "../../../data/usage";
import { Card } from "../../../design/components/Card";
import { ClosedSection } from "../../../design/components/ClosedSection";
import { EmptyState } from "../../../design/components/EmptyState";
import { useShellLayout } from "../../../design/shell/layout";
import { useLanguage } from "../../../i18n/context";
import { points, signedPoints } from "../../../lib/format";
import { RowDetailsFigures, RowDetailsToggle } from "../components/RowDetails";
import { useOpenRows } from "../components/useOpenRows";
import { LeagueDataMissing } from "../dataErrors";
import { isNoAdvice, type SuggestionHistory, type WeekReview } from "../history/historyData";
import { usePlayedReview } from "../history/usePlayedReview";
import styles from "./LeagueMemberHistoryPage.module.css";
import { PublicationWeekHeading } from "./PublicationWeekHeading";
import { settledHistoryWeeks, summarizeHistory } from "../history/historySummary";
import { PersonalSeasonReport } from "../history/PersonalSeasonReport";
import { PlayedWeekMark } from "../components/PlayedWeekMark";
import { useSuggestionHistory } from "../useLeagueReads";

export function LeagueMemberHistoryPage() {
  useEffect(() => recordUsage({ step: "tool" }), []);
  const { messages } = useLanguage();
  const { league } = useLeague();
  const leagueId = league.leagueId;
  const copy = messages.suggestionHistory;
  const parameter = useParams().entryId ?? "";
  const entryId = Number(parameter);
  const valid = /^[1-9]\d*$/.test(parameter) && Number.isSafeInteger(entryId);
  // The member page's latest-week card reads the same document under the same key.
  const query = useSuggestionHistory(entryId, valid);
  if (!valid) return <EmptyState page title={messages.leagueMembers.invalidEntry} />;
  if (query.isPending) return <EmptyState title={messages.common.loading} />;
  if (query.isError) {
    const missing = query.error instanceof LeagueDataMissing;
    return (
      <EmptyState page title={missing ? copy.empty : copy.unreadable}>
        {missing ? (
          <p>{copy.emptyBody}</p>
        ) : (
          <button type="button" onClick={() => void query.refetch()}>
            {copy.retry}
          </button>
        )}
        <p>
          <Link to={memberAddress(leagueId, entryId)} className={styles.back}>
            {copy.back}
          </Link>
        </p>
      </EmptyState>
    );
  }
  return <MemberHistoryWithLiveWeek key={entryId} history={query.data} />;
}

function MemberHistoryWithLiveWeek({ history }: { history: SuggestionHistory }) {
  const played = usePlayedReview(history);
  return <LeagueMemberHistoryView history={history} played={played} />;
}

export function LeagueMemberHistoryView({
  history,
  played = null,
}: {
  history: SuggestionHistory;
  played?: WeekReview | null;
}) {
  const { messages } = useLanguage();
  const leagueId = useLeagueId();
  const copy = messages.suggestionHistory;
  const { entry_id: entryId, weeks: published } = history.payload;
  const weeks = played
    ? [...published.filter((week) => week.gameweek !== played.gameweek), played]
    : published;
  // The week a row of the table opened. Every tap is a new choice, the open week's own row
  // too, so focus follows each one to the week's name, which brings the week into view under
  // the table; a new document for the same choice moves nothing.
  const [chosen, setChosen] = useState<{ gameweek: number } | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (chosen !== null) heading.current?.focus();
  }, [chosen]);
  const week = weeks.find((item) => item.gameweek === chosen?.gameweek);
  const checked = settledHistoryWeeks(weeks);
  return (
    <div className={styles.page}>
      <header data-zone="history-header">
        <Link to={memberAddress(leagueId, entryId)} className={styles.back}>
          {copy.back}
        </Link>
        <h1>{copy.title}</h1>
        <PublicationWeekHeading history={history} />
      </header>
      <PersonalSeasonReport history={history} weeks={weeks} liveWeek={played?.gameweek} />
      {weeks.length === 0 ? (
        <EmptyState title={copy.empty}>
          <p>{copy.emptyBody}</p>
        </EmptyState>
      ) : (
        <>
          <HistoryOverview
            weeks={weeks}
            liveWeek={played?.gameweek}
            chosen={week?.gameweek}
            onSelect={(gameweek) => setChosen({ gameweek })}
          />
          {/* Each week opens with its closed parts closed. */}
          {week ? (
            <WeekResult
              key={week.gameweek}
              week={week}
              settled={checked.includes(week.gameweek)}
              live={week === played}
              headingRef={heading}
            />
          ) : null}
        </>
      )}
    </div>
  );
}

/**
 * The page's one way to a week: a tap anywhere on a week's row opens it under the table. The
 * week's button in the row does the same for a keyboard and a screen reader, and stands
 * pressed while its week is open.
 *
 * On a phone the table keeps the week and the two net scores on the screen, with no sideways
 * scroll; each week's two differences fold out under its row, and the footer carries the
 * season's difference under its label.
 */
function HistoryOverview({
  weeks,
  liveWeek,
  chosen,
  onSelect,
}: {
  weeks: WeekReview[];
  liveWeek?: number;
  chosen?: number;
  onSelect: (week: number) => void;
}) {
  const { messages, locale } = useLanguage();
  const copy = messages.suggestionHistory;
  const summary = summarizeHistory(weeks);
  const format = (value: number | null | undefined) =>
    value == null ? "—" : points(value, 1, locale);
  const signed = (value: number | null) => (value === null ? "—" : signedPoints(value, 1, locale));
  const phone = useShellLayout() === "phone";
  const fold = useOpenRows();
  const details = messages.leagueMembers.storyDetail;
  return (
    <Card title={copy.overview} zone="history-table">
      <div className={styles.overviewScroll} tabIndex={0} role="region" aria-label={copy.overview}>
        <table className={styles.overviewTable}>
          <thead>
            <tr>
              {(phone
                ? [copy.week, copy.systemNet, copy.memberNet]
                : [copy.week, copy.systemNet, copy.memberNet, copy.weekDifference, copy.cumulative]
              ).map((label) => (
                <th key={label} scope="col">
                  {label}
                </th>
              ))}
              {phone ? (
                <th scope="col">
                  <span className="visually-hidden">{details}</span>
                </th>
              ) : null}
            </tr>
          </thead>
          <tbody>
            {summary.rows.map(({ week, scored, cumulative }) => {
              const open = phone && fold.isOpen(week.gameweek);
              const detailsId = `history-week-${week.gameweek}-details`;
              const difference = signed(scored ? week.net_difference : null);
              const pressed = week.gameweek === chosen;
              // A tap on the row, or on the figures folded out under it, opens the week. The
              // row's own buttons answer for themselves: the week's, and the chevron that folds
              // the figures out.
              const openWeek = (event: MouseEvent<HTMLTableRowElement>) => {
                if (event.target instanceof Element && event.target.closest("button")) return;
                onSelect(week.gameweek);
              };
              return (
                <Fragment key={week.gameweek}>
                  <tr
                    className={styles.weekRow}
                    data-chosen={pressed || undefined}
                    onClick={openWeek}
                  >
                    <th scope="row">
                      <button
                        type="button"
                        className={styles.weekLink}
                        aria-pressed={pressed}
                        onClick={() => onSelect(week.gameweek)}
                        aria-label={`${messages.common.gameweekShort(week.gameweek)}, ${copy.gameweek(week.gameweek)}`}
                      >
                        {messages.common.gameweekShort(week.gameweek)}
                      </button>
                      {week.gameweek === liveWeek && <PlayedWeekMark />}
                      {week.status === "unsettled" && (
                        <span className={styles.rowStatus}>{copy.unsettled}</span>
                      )}
                      {isNoAdvice(week) && (
                        <span className={styles.rowStatus}>{copy.noAdvice}</span>
                      )}
                      {week.advice_source === "requested_server" && (
                        <span className={styles.rowStatus}>{copy.requested}</span>
                      )}
                    </th>
                    <td>{format(scored ? week.suggested?.net_points : null)}</td>
                    <td>{format(scored ? week.actual?.net_points : null)}</td>
                    {phone ? (
                      <td className={styles.detailsCell}>
                        <RowDetailsToggle
                          open={open}
                          controls={detailsId}
                          label={`${details}, ${copy.gameweek(week.gameweek)}`}
                          onToggle={() => fold.toggle(week.gameweek)}
                        />
                      </td>
                    ) : (
                      <>
                        <td>{difference}</td>
                        <td>{signed(cumulative)}</td>
                      </>
                    )}
                  </tr>
                  {open ? (
                    <tr
                      id={detailsId}
                      className={`${styles.weekRow} ${styles.detailRow}`}
                      data-chosen={pressed || undefined}
                      onClick={openWeek}
                    >
                      <td colSpan={4}>
                        <RowDetailsFigures
                          figures={[
                            { label: copy.weekDifference, value: difference },
                            { label: copy.cumulative, value: signed(cumulative) },
                          ]}
                        />
                      </td>
                    </tr>
                  ) : null}
                </Fragment>
              );
            })}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">
                {copy.total}
                {phone ? (
                  <span className={styles.rowStatus}>
                    {copy.difference}: {signed(summary.difference)}
                  </span>
                ) : null}
              </th>
              <td>{format(summary.suggested)}</td>
              <td>{format(summary.actual)}</td>
              {phone ? (
                <td />
              ) : (
                <>
                  <td>{signed(summary.difference)}</td>
                  <td>{signed(summary.difference)}</td>
                </>
              )}
            </tr>
          </tfoot>
        </table>
      </div>
    </Card>
  );
}

/**
 * A week opened from the table: the two net scores and their difference, then the suggested
 * move and the suggested players, each closed until a tap opens it. `headingRef` is the week's
 * name, where focus lands when a row opens the week.
 */
function WeekResult({
  week,
  settled,
  live,
  headingRef,
}: {
  week: WeekReview;
  settled: boolean;
  live: boolean;
  headingRef: Ref<HTMLHeadingElement>;
}) {
  const { messages, locale } = useLanguage();
  const copy = messages.suggestionHistory;
  const format = (value: number | null | undefined) =>
    value == null ? "—" : points(value, 1, locale);
  const { suggested, actual } = week;
  return (
    <>
      <Card
        title={copy.gameweek(week.gameweek)}
        aside={live && <PlayedWeekMark />}
        zone="history-week"
        headingRef={headingRef}
      >
        {week.advice_source === "requested_server" && (
          <span className={styles.rowStatus}>{copy.requested}</span>
        )}
        {isNoAdvice(week) ? (
          <EmptyState title={copy.noAdvice}>
            {settled && actual ? (
              <p>
                {copy.memberNet}: {format(actual.net_points)}
              </p>
            ) : null}
          </EmptyState>
        ) : !settled || !suggested ? (
          <EmptyState title={week.status === "unsettled" ? copy.unsettled : copy.unavailable} />
        ) : (
          <>
            <div className={styles.tableWrap} tabIndex={0} role="region" aria-label={copy.title}>
              <table className={styles.scores}>
                <thead>
                  <tr>
                    <th scope="col">{copy.gameweek(week.gameweek)}</th>
                    <th scope="col">{copy.suggested}</th>
                    <th scope="col">{copy.actual}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <th scope="row">{copy.net}</th>
                    <td>
                      <strong>{format(suggested.net_points)}</strong>
                    </td>
                    <td>
                      <strong>{format(actual?.net_points)}</strong>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p className={styles.difference}>
              {copy.difference}:{" "}
              <strong>
                {week.net_difference === null ? "—" : signedPoints(week.net_difference, 1, locale)}
              </strong>
            </p>
          </>
        )}
      </Card>
      <SuggestedMove week={week} />
      {settled && week.players.length > 0 && (
        <ClosedSection title={copy.players}>
          <div className={styles.tableWrap} tabIndex={0} role="region" aria-label={copy.players}>
            <table className={styles.players}>
              <thead>
                <tr>
                  {[copy.player, copy.role, copy.realized].map((label) => (
                    <th scope="col" key={label}>
                      {label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {week.players.map((player) => (
                  <tr key={player.player_id}>
                    <th scope="row">
                      {player.name}
                      <span className={styles.position}>{player.position}</span>
                    </th>
                    <td>
                      {player.role === "starter" ? copy.starter : copy.bench}
                      {player.captain
                        ? ` · ${copy.captain}`
                        : player.vice_captain
                          ? ` · ${copy.vice}`
                          : ""}
                      {(player.captain || player.vice_captain) && player.multiplier > 1
                        ? ` (x${player.multiplier})`
                        : ""}
                    </td>
                    <td>{format(player.realized_points)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ClosedSection>
      )}
    </>
  );
}

/** The week's plain one-week plan: no rival, no Top 100 setting, no manager's word, no chip. */
function SuggestedMove({ week }: { week: WeekReview }) {
  const { messages } = useLanguage();
  const copy = messages.suggestionHistory;
  const plan = week.recorded_plans?.find(
    (row) =>
      row.strategy === "saf-puan" &&
      row.rival_entry_id === null &&
      row.top100_weight === undefined &&
      row.managers_word === undefined &&
      row.chip === null,
  );
  if (!plan) return null;
  const moves = plan.moves.filter((move) => move.player_out !== null && move.player_in !== null);
  return (
    <ClosedSection title={copy.recordedPlans}>
      <p>
        <strong>
          {messages.leagueMembers.strategies["saf-puan"].name},{" "}
          {messages.decision.week(plan.window)}
        </strong>
      </p>
      {plan.captain !== null && (
        <p>
          {copy.captain}: {plan.captain}
        </p>
      )}
      {plan.moves.length === 0 && <p>{copy.noRecordedMoves}</p>}
      {moves.length > 0 && (
        <ul>
          {moves.map((move, index) => (
            <li key={index}>
              {messages.leagueMembers.out}: {move.player_out}; {messages.leagueMembers.in}:{" "}
              {move.player_in}
            </li>
          ))}
        </ul>
      )}
    </ClosedSection>
  );
}
