import {
  isMemberTool,
  membersAddress,
  OPTIMIZER_ADDRESS,
  retiredMemberToolAddress,
} from "../../../lib/leagueAddresses";
import { useLeague } from "../useLeague";
import { useQuery } from "@tanstack/react-query";
import { Link, Navigate, useLocation, useParams, useSearchParams } from "react-router";
import { useEffect, useState } from "react";

import { EmptyState } from "../../../design/components/EmptyState";
import { useLanguage } from "../../../i18n/context";
import { useMinuteClock } from "../../../lib/useMinuteClock";
import { useFixtures } from "../../fixtures/useFixtures";
import { LeagueDataMissing } from "../data";
import type { FplEntrySeason } from "../forwarder/documents";
import { entrySeasonQuery } from "../forwarded/reads";
import { LEAGUE_READ } from "../queries";
import { useLeagueScoreboard, useSuggestionHistory } from "../useLeagueReads";
import { FIRST_DRAW_WAIT_MS, unanswered } from "./firstDraw";
import { lastWeekResult } from "./lastWeekResult";
import { memberWeekPolicy } from "./memberWeekPolicy";
import { useTableNow } from "./tableNow";
import { betweenDeadlines } from "./betweenDeadlines";
import { useWeekPlan } from "./useWeekPlan";
import { LeagueMemberView } from "./LeagueMemberView";
import { MemberPageSkeleton } from "./MemberPageSkeleton";
import type { AdviceIssue } from "./memberPageTypes";
import { useLeagueMemberData } from "./useLeagueMemberData";

export { LeagueMemberView };
export type { AdviceIssue } from "./memberPageTypes";

export function LeagueMemberPage() {
  const { messages } = useLanguage();
  const {
    league: { leagueId, season },
    tree: {
      holds: { liveBoard },
    },
  } = useLeague();
  const copy = messages.leagueMembers;
  const params = useParams();
  const entryParam = params.entryId;
  const toolParam = params.tool;
  // A team opened on its own has no rival to stand beside, so only its chips page.
  const tool =
    isMemberTool(toolParam) && (leagueId > 0 || toolParam === "chips") ? toolParam : undefined;
  const [searchParams] = useSearchParams();
  const { search } = useLocation();
  const {
    validEntryId,
    squad,
    indexQuery,
    members,
    index,
    selection,
    adviceEnabled,
    advice,
    coachNews,
    duel,
    duelId,
    windowControl,
    client,
    capabilities,
    computeService,
    computePending,
  } = useLeagueMemberData(entryParam, searchParams);
  // The published calendar: the deadline, and the clubs' next gameweeks on the boards.
  const fixtures = useFixtures();
  // The card of the member's latest finished week reads the league's scoreboard, under the
  // key /league reads it by, and only once that holds a finished week for this member, the
  // member's history, under the key their history page reads it by. Missing or unreadable,
  // the card or its line is left out. Until each has answered once, the page's first draw
  // may wait for it (below).
  const ownSquad = squad.data?.payload;
  const scoreboard = useLeagueScoreboard(ownSquad !== undefined);
  const scoreboardView = scoreboard.isError ? null : (scoreboard.data?.payload ?? null);
  const [boundary, setBoundary] = useState<number | null>(null);
  // The deadline and the rail's later phase boundaries use the same clock.
  const now = useMinuteClock(Date.now, boundary);
  const state =
    ownSquad === undefined ? null : memberWeekPolicy(ownSquad, fixtures.data, scoreboardView, now);
  const nextBoundary = state?.changesIn == null ? null : state.clock + state.changesIn;
  useEffect(() => {
    if (boundary === nextBoundary) return undefined;
    const timer = window.setTimeout(() => setBoundary(nextBoundary), 0);
    return () => window.clearTimeout(timer);
  }, [boundary, nextBoundary]);
  const deadlinePassed = state?.planClosed === true ? state.planDeadline : null;
  // While the week is being played the bar's rank, total and week are the game's own table's.
  const tableNow = useTableNow(
    members,
    ownSquad ?? null,
    deadlinePassed !== null,
    fixtures.data,
    now,
  );
  const historyWanted =
    ownSquad !== undefined && lastWeekResult(ownSquad, scoreboardView, null) !== null;
  const history = useSuggestionHistory(ownSquad?.entry.entry_id ?? 0, historyWanted);
  const playing = ownSquad !== undefined && betweenDeadlines(ownSquad, fixtures.data, now);
  const fundsOf = (document?: FplEntrySeason) => {
    if (
      !ownSquad ||
      !document ||
      document.entry_id !== ownSquad.entry.entry_id ||
      !betweenDeadlines(ownSquad, fixtures.data, Date.parse(document.source_time))
    )
      return undefined;
    const row = document.weeks.find((row) => row.event === ownSquad.gameweek);
    return row?.bank != null && row.value != null ? row : undefined;
  };
  const entrySeason = useQuery({
    ...entrySeasonQuery(season, ownSquad?.entry.entry_id ?? 0),
    ...LEAGUE_READ,
    // A forwarded league's history or board may already hold both figures for this deadline.
    enabled: ({ state }) => playing && !(state.data?.ok && fundsOf(state.data.document)),
  });
  const weekFunds =
    playing && !entrySeason.isError && entrySeason.data?.ok
      ? fundsOf(entrySeason.data.document)
      : undefined;
  const lastSeasonRead = Math.max(entrySeason.dataUpdatedAt, entrySeason.errorUpdatedAt);
  const entryReadBeforeDeadline =
    playing &&
    !weekFunds &&
    deadlinePassed !== null &&
    lastSeasonRead > 0 &&
    lastSeasonRead < Date.parse(deadlinePassed)
      ? ownSquad.entry.entry_id
      : null;
  const refreshSeason = entrySeason.refetch;
  useEffect(() => {
    // The old week can still be within the normal cache minute at the deadline. Join a
    // read already in flight, or fetch the newly played row once when none has started.
    if (entryReadBeforeDeadline !== null) void refreshSeason({ cancelRefetch: false });
  }, [entryReadBeforeDeadline, refreshSeason]);
  const weekPlan = useWeekPlan(ownSquad, index, tool === undefined && playing);

  // The page's first draw for a member: once drawn, the page never goes back to its skeleton
  // for that member, whatever a later read, a read made again or a prefetch does.
  const pageKey = `${leagueId}:${entryParam ?? ""}`;
  const [drawnFor, setDrawnFor] = useState<ReadonlySet<string>>(() => new Set());
  const drawn = drawnFor.has(pageKey);
  // The first draw waits at most FIRST_DRAW_WAIT_MS once the squad is held.
  const [waitedFor, setWaitedFor] = useState<string | null>(null);
  const squadHeld = squad.data !== undefined;
  useEffect(() => {
    if (!squadHeld || drawn || waitedFor === pageKey) return undefined;
    const timer = window.setTimeout(() => setWaitedFor(pageKey), FIRST_DRAW_WAIT_MS);
    return () => window.clearTimeout(timer);
  }, [squadHeld, drawn, waitedFor, pageKey]);
  // What the first draw waits for, among the reads this page makes itself, each only until it
  // has answered once: the calendar, which tells a closed week from an open one; and on the
  // decision page of a published league, the scoreboard and, where the page reads it, the
  // history, which the latest week's card above the decision is drawn from. A board counted
  // as FPL counts it now is built from one season read per member of the standings page, and
  // the forwarder starts at most 25 reads in every ten seconds (requestBudget.ts); a tool page
  // draws no such card. Neither waits for them.
  const lastWeekWait = tool === undefined && !liveBoard;
  const firstReads =
    unanswered(fixtures) ||
    (lastWeekWait && (unanswered(scoreboard) || (historyWanted && unanswered(history))));
  const holding = !drawn && waitedFor !== pageKey && firstReads;

  // An address that names a tool page the member's page no longer has opens the page that
  // took its place for the same member.
  const retired =
    entryParam === undefined
      ? null
      : retiredMemberToolAddress(leagueId, entryParam, toolParam, search);
  if (retired !== null) return <Navigate replace to={retired} />;
  if (toolParam !== undefined && tool === undefined) {
    return <EmptyState page title={messages.shell.notFound} />;
  }
  if (!validEntryId) return <EmptyState page title={copy.invalidEntry} />;
  // The squad is the page's first read and its longest wait on a cold visit: the page's
  // shape stands in for it, its words read to a screen reader only. A squad that cannot be
  // read is said at once, whatever else is still on its way.
  if (squad.isPending) return <MemberPageSkeleton />;
  if (squad.isError) {
    const missing = squad.error instanceof LeagueDataMissing;
    return (
      <EmptyState page title={missing ? copy.entryNotAvailable : copy.entryUnreadable}>
        {missing ? <p>{copy.entryNotAvailableBody}</p> : null}
        <Link to={leagueId > 0 ? membersAddress(leagueId) : OPTIMIZER_ADDRESS}>
          {copy.backToMembers}
        </Link>{" "}
        {!missing ? (
          <button type="button" onClick={() => void squad.refetch()}>
            {copy.retryPublishedRead}
          </button>
        ) : null}
      </EmptyState>
    );
  }
  // On the first draw of a squad that has arrived, the page's shape also stands in while the
  // reads above are on their way, so the page is drawn once and nothing on it moves down when
  // they arrive.
  if (holding) return <MemberPageSkeleton />;
  // Published advice that is missing or unloadable does not close the page: the member
  // context is valid, so the squad and the compute control stay, and the advice card says
  // what is missing. Only this pair is solved per member, so an unpublished combination
  // is a normal outcome rather than a fault the reader should report.
  const adviceIssue: AdviceIssue | undefined = indexQuery.isError
    ? indexQuery.error instanceof LeagueDataMissing
      ? "index-missing"
      : "index-error"
    : selection.status !== "ready"
      ? selection.status
      : advice.isError
        ? advice.error instanceof LeagueDataMissing
          ? "published-missing"
          : "unavailable"
        : undefined;
  if (!drawn) setDrawnFor((current) => new Set(current).add(pageKey));
  return (
    <LeagueMemberView
      squad={squad.data}
      weekPlan={weekPlan}
      advice={adviceEnabled && !advice.isError ? (advice.data ?? null) : null}
      coachNews={coachNews.isError ? null : (coachNews.data ?? null)}
      duelSquad={duelId !== null && !duel.isError ? (duel.data ?? null) : null}
      duelIssue={
        duelId === null
          ? undefined
          : duel.isError
            ? "unreadable"
            : duel.isPending
              ? "loading"
              : undefined
      }
      windowControl={windowControl.isError ? null : (windowControl.data ?? null)}
      adviceIssue={adviceIssue}
      adviceLoading={indexQuery.isPending || (adviceEnabled && advice.isPending)}
      onRetryAdvice={() => void advice.refetch()}
      onRetryIndex={() => void indexQuery.refetch()}
      members={members}
      index={index}
      client={client}
      capabilities={capabilities}
      computeService={computeService}
      computePending={computePending}
      deadlinePassed={deadlinePassed}
      playedFunds={weekFunds}
      now={now}
      fixtures={fixtures.data ?? null}
      fixturesPending={fixtures.isPending}
      scoreboard={scoreboardView}
      tableNow={tableNow}
      history={history.isError ? null : (history.data ?? null)}
      tool={tool}
    />
  );
}
