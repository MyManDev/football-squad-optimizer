import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { FIXTURES_QUERY } from "../../fixtures/data";
import { useMinuteClock } from "../../../lib/useMinuteClock";
import { gameweekDeadline } from "../advice/deadline";
import { eventsQuery } from "../forwarded/reads";
import { HELD_READ, LEAGUE_READ, leagueKeys } from "../queries";
import type { LeagueMembers, Scoreboard } from "../types";
import { useLeague } from "../useLeague";
import { betweenDeadlines } from "./betweenDeadlines";
import { playedBoard } from "./playedBoard";
import { useTableNow } from "./tableNow";

const NONE: LeagueMembers["members"] = [];

/** Join the member gate's list and the shell's calendar to the played week's scores. */
export function usePlayedBoard(board: Scoreboard | null) {
  const { league, tree } = useLeague();
  const { liveBoard } = tree.holds;
  const fixtures = useQuery({ ...FIXTURES_QUERY, ...HELD_READ, enabled: false }).data;
  const view = useQuery({
    queryKey: leagueKeys.members(league.leagueId),
    queryFn: () => tree.members(),
    ...HELD_READ,
    enabled: false,
  }).data?.payload;
  const deadlines = [league.gameweek, league.gameweek + 1].map((week) =>
    gameweekDeadline(fixtures, league.season, week),
  );
  const [boundary, setBoundary] = useState<number | null>(null);
  const now = useMinuteClock(Date.now, boundary);
  const next = deadlines.find((time) => time !== null && Date.parse(time) > now);
  const nextBoundary = next ? Date.parse(next) : null;
  if (nextBoundary !== boundary) setBoundary(nextBoundary);
  const active =
    view !== undefined &&
    view.gameweek === league.gameweek &&
    view.season === league.season &&
    view.league_id === league.leagueId &&
    board?.season === view.season &&
    board.league_id === view.league_id &&
    (board.cumulative.through_gameweek ?? 0) === view.gameweek - 1 &&
    betweenDeadlines(view, fixtures, now);
  const table = useTableNow(view?.members ?? NONE, view ?? null, active, fixtures, now);
  const played = view ? playedBoard(board, view, table, active, liveBoard) : null;
  const events = useQuery({
    ...eventsQuery(league.season),
    ...LEAGUE_READ,
    enabled: played !== null && !liveBoard,
  });
  const start = deadlines[0];
  const document = events.isError ? undefined : events.data?.document;
  if (
    !played ||
    liveBoard ||
    !start ||
    !document ||
    Date.parse(document.source_time) < Date.parse(start)
  )
    return played;
  const event = document.events.find((row) => row.id === played.week.gameweek);
  if (!event) return played;
  const previous = board?.cumulative.average_entry_score;
  return {
    ...played,
    week: {
      ...played.week,
      average_entry_score: event.average_entry_score,
      highest_score: event.highest_score ?? played.week.highest_score,
    },
    total: {
      ...played.total,
      average_entry_score: previous == null ? null : previous + event.average_entry_score,
    },
  };
}
