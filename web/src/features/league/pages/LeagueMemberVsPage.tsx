import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { PublicationWeekHeading } from "./PublicationWeekHeading";

import { recordUsage } from "../../../data/usage";
import { Card } from "../../../design/components/Card";
import { ClosedSection } from "../../../design/components/ClosedSection";
import { EmptyState } from "../../../design/components/EmptyState";
import { useLanguage } from "../../../i18n/context";
import { points, signedPoints } from "../../../lib/format";
import { memberAddress } from "../../../lib/leagueAddresses";
import { LeagueDataMissing } from "../dataErrors";
import {
  isNoAdvice,
  type ActualContribution,
  type SuggestionHistory,
  type WeekReview,
} from "../history/historyData";
import { summarizeHistory } from "../history/historySummary";
import { usePlayedReview } from "../history/usePlayedReview";
import { useSuggestionHistory } from "../useLeagueReads";
import { useLeague, useLeagueId } from "../useLeague";
import styles from "./LeagueMemberVsPage.module.css";
import { PlayedWeekMark } from "../components/PlayedWeekMark";
import memberStyles from "./LeagueMemberPage.module.css";
import { breakdown, movesOf, plainPlan } from "./vsBreakdown";
import { DifferenceBars, NetBars, WeekStrip } from "./VsCharts";

/**
 * VS SQUADOPT: one gameweek at a time, in detail. What the member would have scored with
 * SquadOpt's plan against what they scored; SquadOpt's choice (moves, captain) beside the
 * member's, with a chip or a transfer penalty named only where there was one; where the
 * difference came from; and SquadOpt's squad, the eleven's points as they counted, the bench
 * under a dashed line, and the total. The squad, and a member's list of more than three
 * transfers, stand closed until a tap opens them. The latest settled week opens first; a
 * selector moves between weeks. The owner asked for this page to analyse, so it is the one
 * page that says things in sentences.
 */
export function LeagueMemberVsPage() {
  useEffect(() => recordUsage({ step: "tool" }), []);
  const { messages } = useLanguage();
  const { league } = useLeague();
  const copy = messages.suggestionHistory;
  const parameter = useParams().entryId ?? "";
  const entryId = Number(parameter);
  const valid = /^[1-9]\d*$/.test(parameter) && Number.isSafeInteger(entryId);
  const query = useSuggestionHistory(entryId, valid);
  if (!valid) return <EmptyState page title={messages.leagueMembers.invalidEntry} />;
  if (query.isPending) return <EmptyState title={messages.common.loading} />;
  if (query.isError) {
    const missing = query.error instanceof LeagueDataMissing;
    return (
      <EmptyState page title={missing ? copy.empty : copy.unreadable}>
        {missing ? null : (
          <button type="button" onClick={() => void query.refetch()}>
            {copy.retry}
          </button>
        )}
        <p>
          <Link to={memberAddress(league.leagueId, entryId)} className={styles.back}>
            {copy.back}
          </Link>
        </p>
      </EmptyState>
    );
  }
  return <PlayedMemberVs key={entryId} history={query.data} />;
}

function PlayedMemberVs({ history }: { history: SuggestionHistory }) {
  const played = usePlayedReview(history);
  return <LeagueMemberVsView history={history} played={played} />;
}

export function LeagueMemberVsView({
  history,
  played = null,
}: {
  history: SuggestionHistory;
  played?: WeekReview | null;
}) {
  const { messages, locale } = useLanguage();
  const leagueId = useLeagueId();
  const copy = messages.vsSquadopt;
  const { entry_id: entryId, weeks } = history.payload;
  const summary = summarizeHistory(
    played ? [...weeks.filter((row) => row.gameweek !== played.gameweek), played] : weeks,
  );
  // Every settled week the member can look at: the compared ones, and the ones the system
  // gave no advice for, which say so. The latest of them opens first.
  const compared = summary.rows
    .filter((row) => row.comparable || (row.scored && isNoAdvice(row.week)))
    .map(({ week }) => week)
    .reverse();
  const [chosen, setChosen] = useState<number | null>(null);
  const week = compared.find((item) => item.gameweek === chosen) ?? compared[0] ?? null;
  const fmt = (value: number | null | undefined) =>
    value == null ? "—" : points(value, Number.isInteger(value) ? 0 : 1, locale);
  const signed = (value: number | null) =>
    value === null ? "—" : signedPoints(value, Number.isInteger(value) ? 0 : 1, locale);
  return (
    <div className={styles.page}>
      <header data-zone="vs-header">
        <Link to={memberAddress(leagueId, entryId)} className={styles.back}>
          {messages.suggestionHistory.back}
        </Link>
        <h1>{copy.title}</h1>
        <PublicationWeekHeading history={history} />
      </header>
      {week === null ? (
        <EmptyState title={messages.suggestionHistory.empty} />
      ) : (
        <>
          <WeekStrip
            weeks={compared.map((item) => ({
              gameweek: item.gameweek,
              difference: isNoAdvice(item) ? null : item.net_difference!,
              live: item === played ? messages.leagueMembers.liveWeek : undefined,
            }))}
            chosen={week.gameweek}
            onSelect={setChosen}
            label={messages.suggestionHistory.week}
            weekName={messages.suggestionHistory.gameweek}
            format={(value) => signed(value)}
            noAdvice={messages.suggestionHistory.noAdvice}
          />
          {/* Each week opens with its closed parts closed. */}
          {isNoAdvice(week) ? (
            <NoAdviceWeek week={week} fmt={fmt} />
          ) : (
            <WeekAnalysis
              key={week.gameweek}
              week={week}
              live={week === played}
              fmt={fmt}
              signed={signed}
            />
          )}
        </>
      )}
    </div>
  );
}

function NoAdviceWeek({
  week,
  fmt,
}: {
  week: WeekReview;
  fmt: (value: number | null | undefined) => string;
}) {
  const { messages } = useLanguage();
  const history = messages.suggestionHistory;
  return (
    <section
      className={styles.week}
      aria-labelledby={`vs-week-${week.gameweek}`}
      data-testid="vs-week"
    >
      <h2 id={`vs-week-${week.gameweek}`}>{history.gameweek(week.gameweek)}</h2>
      <p>{history.noAdvice}</p>
      <p>
        {history.memberNet}: {fmt(week.actual?.net_points)}
      </p>
    </section>
  );
}

function WeekAnalysis({
  week,
  live,
  fmt,
  signed,
}: {
  week: WeekReview;
  live: boolean;
  fmt: (value: number | null | undefined) => string;
  signed: (value: number | null) => string;
}) {
  const { messages } = useLanguage();
  const copy = messages.vsSquadopt;
  const history = messages.suggestionHistory;
  const suggested = week.suggested!;
  const actual = week.actual!;
  const detail = actual.details ?? null;
  const plan = plainPlan(week);
  const moves = movesOf(plan);
  // A move names its player only by the name the game gives him, and the game gives two
  // players one name at times (two Palmers): a name two of the plan's players share shows no
  // figure rather than the other player's.
  const byName = new Map<string, (typeof week.players)[number] | null>();
  for (const player of week.players) {
    byName.set(player.name, byName.has(player.name) ? null : player);
  }
  const captain = week.players.find((player) => player.captain) ?? null;
  const parts = breakdown(week);
  const suggestedChip =
    suggested.chip === null
      ? null
      : suggested.chip === "3xc"
        ? history.triple
        : history[suggested.chip];
  // The record names the member's chip only through the captain: a tripled captain is one.
  const actualChip = detail?.captain.multiplier === 3 ? history.triple : null;
  const starters = week.players.filter((player) => player.role === "starter");
  const bench = week.players.filter((player) => player.role === "bench");
  return (
    <section
      className={styles.week}
      aria-labelledby={`vs-week-${week.gameweek}`}
      data-testid="vs-week"
    >
      <h2 id={`vs-week-${week.gameweek}`} className={memberStyles.decisionTitle}>
        {history.gameweek(week.gameweek)}
        {live && (
          <>
            {" · "}
            <PlayedWeekMark />
          </>
        )}
      </h2>
      <figure className={styles.figure} data-zone="vs-score">
        <NetBars
          suggested={suggested.net_points}
          actual={actual.net_points}
          labels={{ squadopt: copy.squadopt, you: copy.you }}
          format={(value) => fmt(value)}
        />
      </figure>

      <div className={styles.sides} data-zone="vs-sides">
        <Card title={copy.said}>
          <dl className={styles.facts}>
            <dt>{copy.transfers}</dt>
            <dd>
              {moves.length === 0 ? (
                copy.none
              ) : (
                <ul className={styles.moves}>
                  {moves.map((move, index) => (
                    <li key={index}>
                      {move.out} → <strong>{move.in}</strong>
                      <span className={styles.movePoints}>
                        {copy.pointsOf(fmt(byName.get(move.in)?.realized_points ?? null))}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </dd>
            <dt>{copy.captain}</dt>
            <dd>{captain === null ? "—" : <strong>{captain.name}</strong>}</dd>
            {suggestedChip !== null ? (
              <>
                <dt>{copy.chip}</dt>
                <dd>{suggestedChip}</dd>
              </>
            ) : null}
            {suggested.transfer_hit_points !== 0 ? (
              <>
                <dt>{copy.hits}</dt>
                <dd>{fmt(suggested.transfer_hit_points)}</dd>
              </>
            ) : null}
            <dt>{copy.net}</dt>
            <dd className={styles.net}>{fmt(suggested.net_points)}</dd>
          </dl>
        </Card>

        <Card title={copy.did}>
          {detail === null ? <p className={styles.muted}>{copy.noDetails}</p> : null}
          <dl className={styles.facts}>
            {detail !== null ? (
              <>
                <dt>{copy.transfers}</dt>
                <dd>
                  {detail.transfers.length === 0 ? (
                    copy.none
                  ) : (
                    <MemberTransfers transfers={detail.transfers} fmt={fmt} />
                  )}
                </dd>
                <dt>{copy.captain}</dt>
                <dd>
                  <strong>{detail.captain.name}</strong>
                </dd>
              </>
            ) : null}
            {actualChip !== null ? (
              <>
                <dt>{copy.chip}</dt>
                <dd>{actualChip}</dd>
              </>
            ) : null}
            {actual.transfer_hit_points !== 0 ? (
              <>
                <dt>{copy.hits}</dt>
                <dd>{fmt(actual.transfer_hit_points)}</dd>
              </>
            ) : null}
            <dt>{copy.net}</dt>
            <dd className={styles.net}>{fmt(actual.net_points)}</dd>
          </dl>
        </Card>
      </div>

      {parts !== null ? (
        <Card title={copy.why} zone="vs-why">
          <DifferenceBars
            parts={parts}
            labels={{
              captain: copy.captain,
              transfers: copy.transfers,
              hits: copy.hits,
              lineup: copy.lineup,
            }}
            format={(value) => signed(value)}
          />
          {/* The same figures for a screen reader. The wrapper hides them: a table takes
              its own width and ignores overflow, so hidden on its own it widened the page. */}
          <div className="visually-hidden">
            <table className={styles.breakdown} data-testid="vs-breakdown">
              <tbody>
                {(
                  [
                    [copy.captain, parts.captain],
                    [copy.transfers, parts.transfers],
                    ...(parts.hits !== 0 ? ([[copy.hits, parts.hits]] as const) : []),
                    [copy.lineup, parts.lineup],
                  ] as const
                ).map(([label, value]) => (
                  <tr key={label}>
                    <th scope="row">{label}</th>
                    <td>{signed(value)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <th scope="row">{copy.difference}</th>
                  <td>{signed(week.net_difference)}</td>
                </tr>
              </tfoot>
            </table>
          </div>
        </Card>
      ) : null}

      {week.players.length > 0 ? (
        <ClosedSection title={copy.squad} zone="vs-squad">
          <div className={styles.tableWrap} tabIndex={0} role="region" aria-label={copy.squad}>
            <table className={styles.squad}>
              <thead>
                <tr>
                  <th scope="col">{copy.player}</th>
                  <th scope="col" className={styles.number}>
                    {copy.points}
                  </th>
                </tr>
              </thead>
              <tbody>
                {[...starters, ...bench].map((player) => (
                  <tr key={player.player_id} data-role={player.role}>
                    <th scope="row">
                      {player.name}
                      {player.captain ? <span className={styles.badge}> C</span> : null}
                      {player.role === "bench" ? (
                        <span className="visually-hidden"> {copy.bench}</span>
                      ) : null}
                    </th>
                    {/* The eleven's points as they counted, the captain's doubled; a benched
                        player's own points, which the total leaves out unless they counted. */}
                    <td className={styles.number}>
                      {fmt(
                        player.role === "bench" && player.counted_points === 0
                          ? player.realized_points
                          : player.counted_points,
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <th scope="row">{history.total}</th>
                  <td className={styles.number}>{fmt(suggested.gross_points)}</td>
                </tr>
              </tfoot>
            </table>
          </div>
        </ClosedSection>
      ) : null}
    </section>
  );
}

/** The most transfers the member's list shows open; a wildcard week's list is longer. */
const OPEN_TRANSFERS = 3;

/**
 * The member's transfers, each with the points the player brought in. A list longer than
 * OPEN_TRANSFERS stands closed under its count and opens on a tap; a shorter one is open.
 */
function MemberTransfers({
  transfers,
  fmt,
}: {
  transfers: readonly { player_out: string; player_in: ActualContribution }[];
  fmt: (value: number | null | undefined) => string;
}) {
  const { messages } = useLanguage();
  const copy = messages.vsSquadopt;
  const list = (
    <ul className={styles.moves}>
      {transfers.map((move, index) => (
        <li key={index}>
          {move.player_out} → <strong>{move.player_in.name}</strong>
          <span className={styles.movePoints}>{copy.pointsOf(fmt(move.player_in.points))}</span>
        </li>
      ))}
    </ul>
  );
  return transfers.length > OPEN_TRANSFERS ? (
    <ClosedSection title={copy.transferCount(transfers.length)}>{list}</ClosedSection>
  ) : (
    list
  );
}
