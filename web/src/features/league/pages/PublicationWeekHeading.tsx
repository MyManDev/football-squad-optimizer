import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useMinuteClock } from "../../../lib/useMinuteClock";
import { FIXTURES_QUERY } from "../../fixtures/data";
import type { SuggestionHistory } from "../history/historyData";
import { LEAGUE_READ } from "../queries";
import { useLeagueScoreboard } from "../useLeagueReads";
import { useLeague } from "../useLeague";
import { memberTopBar } from "./memberWeekPolicy";
import { TopWeek } from "./MemberTopBar";

export function PublicationWeekHeading({ history }: { history: SuggestionHistory }) {
  const { league } = useLeague();
  const { season, league_id, weeks } = history.payload;
  const gameweek = league.gameweek;
  const deadline = weeks.find((row) => row.gameweek === gameweek)?.deadline_utc;
  const start = deadline ? Date.parse(deadline) : null;
  const [boundary, setBoundary] = useState(start);
  const now = useMinuteClock(Date.now, boundary);
  const sameTree = season === league.season && league_id === league.leagueId;
  const fixtures = useQuery({
    ...FIXTURES_QUERY,
    ...LEAGUE_READ,
    enabled: sameTree && start !== null && now >= start,
  });
  const scoreboard = useLeagueScoreboard(false);
  const { state, week } = memberTopBar(
    { gameweek, season, league_id },
    fixtures.data,
    scoreboard.data?.payload,
    null,
    now,
  );
  const nextBoundary =
    state.changesIn === null
      ? start !== null && now < start
        ? start
        : null
      : state.clock + state.changesIn;
  if (boundary !== nextBoundary) setBoundary(nextBoundary);
  return sameTree && week.deadlineGameweek !== undefined ? <TopWeek {...week} now={now} /> : null;
}
