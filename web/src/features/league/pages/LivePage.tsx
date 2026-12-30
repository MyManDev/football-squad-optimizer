/**
 * LIVE: the member's live week beside one rival (the synthesis of 2026-11-11, sections 3.1
 * to 3.6, and the owner's decisions of that day). Its own address under the member's, as
 * the history and VS SQUADOPT have, behind the same gates, and `/entry/<id>/live` for one
 * team on its own, which has no rival.
 *
 * The week is always the bundle's current week, the latest whose deadline has passed, never
 * the squad's own week: once the next week is published the page still shows the week being
 * played. Its reads are the member's live week's (`useMemberLiveScore`): on open, on Yenile,
 * and once a minute while one of the member's matches is played and the page is in view,
 * wired as the member page wires them, with the GOL board and `?replay=1` of its own. The
 * member and the rival are scored from the read the live week shows. The rival's bundle is read
 * when the rival is chosen, again on Yenile, and again by itself while it is refused or names
 * another week (`useReadAgain`: after 1, 2, 4 and 8 minutes, then no more until Yenile); a
 * head-to-head league's pairings are read once, and a published classic league's total gap
 * comes from the members table the page holds.
 *
 * In a league the page has two sides: the member's own week, and the league's, every member's
 * week so far as a race from the same live read (`LiveLeague`, under `?view=league`). The
 * league's picks and seasons are read only once its side is opened.
 *
 * The heading stands first in every state, so the one the shell focuses on arrival stays.
 * Canlı puan takes the GOL board's points as each moment lands, as the member page's card
 * does, and the rows and the recap take a read once its moments have landed.
 */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  memo,
  useCallback,
  useEffect,
  useMemo,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import { useParams, useSearchParams } from "react-router";
import { recordUsage } from "../../../data/usage";
import { useLanguage } from "../../../i18n/context";
import { useMinuteClock } from "../../../lib/useMinuteClock";
import { availableWeek, type WeekEvent } from "../../../lib/weekState";
import type { FixturesPayload } from "../../fixtures/types";
import { useFixtures } from "../../fixtures/useFixtures";
import { GoalMomentLayer } from "../../liveScore/GoalMoment";
import {
  FOLLOW_INTERVAL_MS,
  SLOW_FOLLOW_MS,
  type LiveWindowFilter,
} from "../../liveScore/liveWindow";
import type { DevicePlanDocument } from "../device/types";
import { useForwardedLeague } from "../forwarded/ForwardedLeagueContext";
import { defaultRivalOf } from "../forwarded/forwardedTree";
import { forwarder as siteForwarder } from "../forwarder/client";
import { useClaimedEntry } from "../identity/useLeagueIdentity";
import { TopWeek } from "./MemberTopBar";
import { memberTopBar } from "./memberWeekPolicy";
import { LEAGUE_READ, leagueKeys } from "../queries";
import type { EntrySquad, LeagueViewEnvelope } from "../types";
import { useLeague } from "../useLeague";
import { useEntrySquad, useLeagueScoreboard } from "../useLeagueReads";
import { liveBoard } from "../live/liveBoard";
import { leagueTotalsBefore, liveDuel } from "../live/liveDuel";
import { createLiveLight, type LiveLight } from "../live/liveLight";
import styles from "../live/LivePage.module.css";
import { addressedRival, chooseRival, h2hOpponent, rivalChoices } from "../live/liveRival";
import { LiveLeague, LiveSides, type LiveSide } from "../live/LiveLeague";
import { LiveShown } from "../live/LiveShown";
import {
  bundleQuery,
  createLiveRecord,
  liveSources,
  newestReading,
  readingAt,
  sharedTable,
  tableQuery,
  type LiveForwarder,
} from "../live/liveSources";
import {
  LiveHeader,
  LiveState,
  LiveWaiting,
  type HeldDuel,
  type LiveRivalView,
} from "../live/LiveView";
import { useBoardHold, useBoardMoments } from "../live/useBoardMoments";
import { useGoalReplay } from "../live/useGoalReplay";
import { useLivePhase } from "../live/useLivePhase";
import type { LeagueWeekForwarder } from "../live/useLeagueWeeks";
import { useLiveWindow } from "../live/useLiveWindow";
import { useMemberLiveScore } from "../live/useMemberLiveScore";
import { useReadAgain } from "../live/useReadAgain";
import { useWide } from "../live/useWide";

/** The GOL board, drawn again only when its batch, source or wiring changes. */
const GoalLayer = memo(GoalMomentLayer);

/** The reads the page makes; the site's own unless a test injects them. */
export interface LiveDependencies {
  forwarder?: LiveForwarder & LeagueWeekForwarder;
  loadTable?: (signal: AbortSignal) => Promise<LeagueViewEnvelope<DevicePlanDocument>>;
}

/** What the heading says of a member's week, once the page below it knows. */
interface LiveHead {
  entryId: number;
  gameweek: number | null;
}

export function LivePage({ dependencies }: { dependencies?: LiveDependencies } = {}) {
  useEffect(() => recordUsage({ step: "tool" }), []);
  const { messages } = useLanguage();
  const parameter = useParams().entryId ?? "";
  const entryId = Number(parameter);
  const valid = /^[1-9]\d*$/.test(parameter) && Number.isSafeInteger(entryId);
  const squad = useEntrySquad(entryId, valid);
  const fixtures = useFixtures();
  const { league } = useLeague();
  // Only join a scoreboard already held by a page; LIVE does not fetch a league's seasons.
  const scoreboard = useLeagueScoreboard(false);
  const held = scoreboard.data?.payload;
  const events =
    held !== undefined &&
    held.league_id === league.leagueId &&
    held.season === squad.data?.payload.season &&
    held.season === fixtures.data?.season
      ? held.gameweeks
      : [];
  const phase = useLivePhase(fixtures.data ?? null, events);
  const replaying = useSearchParams()[0].get("replay") === "1";
  const wide = useWide();
  const [head, setHead] = useState<LiveHead | null>(null);
  const [light] = useState(createLiveLight);
  const known = head !== null && head.entryId === entryId ? head : null;
  const unnamed = messages.leagueMembers.unknownTeam;
  // A squad held is drawn from, though a later read of it fails.
  const entry = squad.data;
  const now = useMinuteClock();
  const publishedWeek =
    entry &&
    !phase.on &&
    !replaying &&
    phase.nextGameweek !== null &&
    phase.nextGameweek > entry.payload.gameweek
      ? memberTopBar(entry.payload, fixtures.data, held, null, now).week
      : null;
  const gap = publishedWeek?.deadlineGameweek !== undefined ? publishedWeek : null;
  let body: ReactNode;
  if (entry === undefined) {
    body = <LiveState kind={valid && !squad.isError ? "loading" : "empty"} />;
  } else if (fixtures.isPending) {
    body = <LiveState kind="loading" />;
  } else if (!phase.on && !replaying) {
    // LIVE follows a played week only; outside one it names the week it waits for.
    body = <LiveWaiting gameweek={phase.nextGameweek} kickoff={phase.nextKickoff} />;
  } else {
    body = (
      <LiveMember
        key={entryId}
        squad={entry}
        fixtures={fixtures.data ?? null}
        events={events}
        dependencies={dependencies}
        wide={wide}
        unnamed={unnamed}
        onHead={setHead}
        light={light}
      />
    );
  }
  return (
    <div className={styles.page} data-live-page data-wide={wide || undefined}>
      <LiveHeader
        team={entry === undefined ? "" : (entry.payload.entry.team_name ?? unnamed)}
        gameweek={
          entry === undefined || gap
            ? null
            : phase.on || replaying
              ? (known?.gameweek ?? null)
              : phase.nextGameweek
        }
        entryId={entryId}
        light={light}
        weekHeading={gap ? <TopWeek {...gap} now={now} /> : undefined}
      />
      {body}
    </div>
  );
}

function LiveMember({
  squad,
  fixtures,
  events,
  dependencies = {},
  wide,
  unnamed,
  onHead,
  light,
}: {
  squad: LeagueViewEnvelope<EntrySquad>;
  fixtures: FixturesPayload | null;
  events: readonly WeekEvent[];
  dependencies?: LiveDependencies;
  wide: boolean;
  unnamed: string;
  onHead: (head: LiveHead) => void;
  light: LiveLight;
}) {
  const view = squad.payload;
  const entryId = view.entry.entry_id;
  const { league, tree } = useLeague();
  // Where the site published the member's suggestions, the rival is the one its index names;
  // elsewhere the index would be built on the device from the table, so LIVE takes the rival
  // from the table itself.
  const { suggestions } = tree.holds;
  const leagueId = league.leagueId;
  const standalone = leagueId <= 0;
  const headToHead = useForwardedLeague()?.scoring === "h2h";
  // A head-to-head league plays for match points, so only a classic table has a total gap.
  const classic = !standalone && !headToHead;
  const [searchParams, setSearchParams] = useSearchParams();
  const replaying = searchParams.get("replay") === "1";
  const client = useQueryClient();
  const forwarder = dependencies.forwarder ?? siteForwarder;
  const capture = view.source_snapshot_id ?? null;
  const injectedTable = dependencies.loadTable;
  const loadTable = useMemo(
    () =>
      injectedTable ??
      sharedTable(client, tree.league, capture, (signal) => tree.devicePlan(capture, { signal })),
    [injectedTable, client, tree, capture],
  );
  const [record] = useState(createLiveRecord);
  const sources = useMemo(
    () => liveSources({ forwarder, record, client, loadTable, leagueId, capture }),
    [forwarder, record, client, loadTable, leagueId, capture],
  );
  const ready = fixtures !== null && view.league_id === leagueId;

  // The member's live week, wired as the member page wires it: the window follows only the
  // member's matches once a read has named them, and the replay stands in for the page's
  // own reads while it plays.
  const [matchFilter, setMatchFilter] = useState<LiveWindowFilter>({});
  const liveMatch = useLiveWindow(fixtures, matchFilter, events);
  const live = useMemberLiveScore(
    view,
    fixtures,
    sources,
    ready,
    replaying || !(liveMatch.open || liveMatch.slow) ? null : liveMatch.gameweek,
    liveMatch.open ? FOLLOW_INTERVAL_MS : SLOW_FOLLOW_MS,
  );
  if (live.matches !== null && live.matches !== matchFilter) setMatchFilter(live.matches);
  const replay = useGoalReplay(view, fixtures, sources, replaying && ready);
  // The board's batches, numbered as the member page numbers them: the replay and the real
  // reads are two streams, so one never swallows or replays the other's moment.
  const stream = useBoardMoments(live, entryId);
  // While the board plays, LIVE stays on the read from before its first moment, the points
  // that have landed added to Canlı puan, as the member page's card does; the replay brings no
  // real points, so nothing waits for it.
  const hold = useBoardHold(replaying ? null : stream);
  // The same batch while nothing new comes, so a landing does not draw the board again.
  const goalBatch = useMemo(
    () =>
      replaying
        ? replay === null
          ? null
          : { id: `replay:${replay.id}`, items: replay.items }
        : stream === null
          ? null
          : { id: `live:${stream.id}`, items: stream.items },
    [replaying, replay, stream],
  );

  const snapshot = useSyncExternalStore(record.subscribe, record.snapshot, record.snapshot);
  const memberBundle = useQuery({
    ...bundleQuery(forwarder, entryId, view.gameweek),
    ...LEAGUE_READ,
    enabled: ready,
  });
  const memberWeek = memberBundle.data?.ok ? memberBundle.data.document.current_week : null;
  const table = useQuery({
    ...tableQuery(loadTable, leagueId, capture),
    ...LEAGUE_READ,
    enabled: ready,
  });
  const week = availableWeek(
    liveMatch.gameweek,
    memberWeek?.gameweek ?? null,
    memberWeek === null ? [] : [memberWeek.gameweek],
  );
  // The board is scored from the read the live week shows, so its total changes in the same
  // render as the moments that read brought and the hold on them. Until the live week shows
  // one (a first read brings no moments), the newest read is drawn.
  const shownTime = live.shown?.score.source_time ?? null;
  const [lastShown, setLastShown] = useState<string | null>(null);
  if (shownTime !== null && shownTime !== lastShown) setLastShown(shownTime);
  const time = shownTime ?? lastShown;
  const reading =
    week === null
      ? null
      : ((time === null ? null : readingAt(snapshot, week, time)) ?? newestReading(snapshot, week));
  const board = useMemo(
    () =>
      reading !== null && memberWeek !== null && table.data !== undefined && fixtures !== null
        ? liveBoard({
            live: reading.week,
            activity: reading.activity,
            matches: reading.matches,
            member: memberWeek,
            table: table.data.payload,
            fixtures,
          })
        : null,
    [reading, memberWeek, table.data, fixtures],
  );

  // The rival: the members the page holds, the live week's opponent in a head-to-head
  // league, and a listed league's default from its index, each read only where needed.
  const members = useQuery({
    queryKey: leagueKeys.members(leagueId),
    queryFn: () => tree.members(),
    enabled: !standalone,
    ...LEAGUE_READ,
  });
  const held = useMemo(() => members.data?.payload.members ?? [], [members.data]);
  const opponent = useQuery({
    queryKey: ["fpl-h2h-opponent", leagueId, week, entryId] as const,
    queryFn: () => h2hOpponent((page) => forwarder.h2hMatches(leagueId, week!, page), entryId),
    enabled: headToHead && week !== null,
    ...LEAGUE_READ,
  });
  const choices = useMemo(
    () => rivalChoices(held, entryId, opponent.data ?? null, unnamed),
    [held, entryId, opponent.data, unnamed],
  );
  const byAddress =
    addressedRival(searchParams, "duel", choices) ?? addressedRival(searchParams, "rival", choices);
  const index = useQuery({
    queryKey: leagueKeys.adviceIndex(leagueId, entryId),
    queryFn: () => tree.entryAdviceIndex(entryId),
    enabled: !standalone && suggestions && byAddress === null,
    ...LEAGUE_READ,
  });
  const waiting =
    members.isPending ||
    (headToHead &&
      addressedRival(searchParams, "duel", choices) === null &&
      (week === null || opponent.isPending)) ||
    (suggestions && byAddress === null && index.isPending);
  const rivalId =
    standalone || waiting
      ? null
      : chooseRival({
          search: searchParams,
          opponent: opponent.data?.entryId ?? null,
          fallback: suggestions
            ? (index.data?.payload.default_rival_entry_id ?? null)
            : defaultRivalOf(held, entryId),
          choices,
        });
  const rivalBundle = useQuery({
    ...bundleQuery(forwarder, rivalId ?? 0, view.gameweek),
    ...LEAGUE_READ,
    enabled: ready && rivalId !== null,
  });
  const rivalWeek = rivalBundle.data?.ok ? rivalBundle.data.document.current_week : null;
  // A rival read before a deadline names the week before, and a refused read names none: it is
  // read again by itself, less and less often, and on Yenile.
  const rivalBehind =
    rivalId !== null &&
    (rivalBundle.isError || (rivalWeek !== null && week !== null && rivalWeek.gameweek !== week));
  const readRival = rivalBundle.refetch;
  const countRivalAfresh = useReadAgain(rivalBehind, readRival, rivalBundle.isFetching, rivalId);
  const memberRefresh = live.refresh;
  const refreshBoth = useCallback(() => {
    memberRefresh();
    if (rivalId === null) return;
    countRivalAfresh();
    void readRival();
  }, [memberRefresh, rivalId, countRivalAfresh, readRival]);
  const rivalBoard = useMemo(
    () =>
      reading !== null &&
      rivalWeek !== null &&
      rivalWeek.gameweek === reading.week.gameweek &&
      table.data !== undefined &&
      fixtures !== null
        ? liveBoard({
            live: reading.week,
            activity: reading.activity,
            matches: reading.matches,
            member: rivalWeek,
            table: table.data.payload,
            fixtures,
          })
        : null,
    [reading, rivalWeek, table.data, fixtures],
  );
  // A classic league's totals before the week, from its own published table.
  const totals = useMemo(
    () =>
      classic && week !== null && rivalId !== null
        ? leagueTotalsBefore(members.data?.payload ?? null, week, entryId, rivalId)
        : null,
    [classic, week, rivalId, members.data, entryId],
  );
  const duel = useMemo(
    () =>
      board !== null && rivalBoard !== null
        ? liveDuel(board, rivalBoard, classic ? totals : null)
        : null,
    [board, rivalBoard, classic, totals],
  );
  // The last duel drawn holds its place, out of sight, while the next rival's bundle is read
  // for the first time. The first rival's, read after the member's board, holds the room of a
  // level duel, so its arrival moves nothing below it. A read made again (Yenile, a refused or
  // late rival) holds no room: an empty room would come and go with each try.
  const [kept, setKept] = useState<HeldDuel | null>(null);
  if (duel !== null && rivalBoard !== null && kept?.duel !== duel) {
    setKept({ duel, rivalNet: rivalBoard.net });
  }
  // The first read of this rival: nothing answered yet, neither a bundle nor a refusal (a read
  // made again after a refusal is pending once more, but has been answered before).
  const rivalReading =
    duel === null &&
    rivalId !== null &&
    rivalBundle.isPending &&
    rivalBundle.dataUpdatedAt === 0 &&
    rivalBundle.errorUpdateCount === 0;
  const pending = useMemo(
    () =>
      !rivalReading
        ? null
        : (kept ??
          (board === null
            ? null
            : { duel: liveDuel(board, board, classic ? totals : null), rivalNet: board.net })),
    [rivalReading, kept, board, classic, totals],
  );
  const choose = useCallback(
    (next: number) =>
      setSearchParams(
        (current) => {
          const params = new URLSearchParams(current);
          params.set("duel", String(next));
          return params;
        },
        { replace: true },
      ),
    [setSearchParams],
  );
  // Drawn once the rival is chosen, so the picker never shows an empty choice first; the same
  // object until something in it changes, so the rival's side is not drawn again for nothing.
  const showRival = !(standalone || waiting || choices.length === 0);
  const opponentId = opponent.data?.entryId ?? null;
  const rivalView = useMemo<LiveRivalView | null>(
    () =>
      showRival
        ? {
            choices,
            entryId: rivalId,
            name: choices.find((choice) => choice.entryId === rivalId)?.name ?? null,
            board: rivalBoard,
            duel,
            pending,
            opponent: rivalId !== null && rivalId === opponentId,
            onSelect: choose,
          }
        : null,
    [showRival, choices, rivalId, rivalBoard, duel, pending, opponentId, choose],
  );

  // The league's side, where there is a league: every member's week, from the same read.
  const side: LiveSide = !standalone && searchParams.get("view") === "league" ? "league" : "mine";
  const showSide = useCallback(
    (next: LiveSide) =>
      setSearchParams(
        (current) => {
          const params = new URLSearchParams(current);
          if (next === "league") params.set("view", "league");
          else params.delete("view");
          return params;
        },
        { replace: true },
      ),
    [setSearchParams],
  );
  const claimed = useClaimedEntry(leagueId);
  const gameweek = board?.gameweek ?? week;
  useEffect(() => onHead({ entryId, gameweek }), [onHead, entryId, gameweek]);
  const loading =
    ready &&
    board === null &&
    (memberBundle.isPending ||
      (memberWeek !== null &&
        (table.isPending || (reading === null && !snapshot.settled.has(memberWeek.gameweek)))));
  return (
    <>
      <GoalLayer
        batch={goalBatch}
        source={replaying ? "replay" : "live"}
        scoring={!replaying}
        onLanded={hold.landed}
      />
      {standalone ? null : <LiveSides side={side} onSelect={showSide} />}
      {side === "league" ? (
        <LiveLeague
          forwarder={forwarder}
          members={held}
          membersPending={members.isPending}
          season={view.season}
          gameweek={week}
          reading={reading}
          table={table.data?.payload ?? null}
          fixtures={fixtures}
          board={board}
          viewerEntry={entryId}
          own={claimed === entryId}
          unnamed={unnamed}
          refreshing={live.refreshing}
          refresh={live.refresh}
          classic={classic}
          holding={hold.waiting}
          pageLoading={loading}
          light={light}
          windowOpen={liveMatch.open}
        />
      ) : board === null ? (
        <LiveState kind={loading ? "loading" : "empty"} />
      ) : (
        <LiveShown
          board={board}
          brought={hold.brought}
          waiting={hold.waiting}
          team={view.entry.team_name ?? unnamed}
          own={!standalone && claimed === entryId}
          rival={rivalView}
          entryId={entryId}
          refreshing={live.refreshing}
          reading={live.reading}
          refresh={refreshBoth}
          wide={wide}
          windowOpen={liveMatch.open}
          windowKnown={live.matches !== null}
          light={light}
        />
      )}
    </>
  );
}
