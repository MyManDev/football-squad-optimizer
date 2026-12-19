import {
  memberHistoryAddress,
  memberToolAddress,
  type MemberTool,
} from "../../../lib/leagueAddresses";
import { useLeague } from "../useLeague";
import { NewInformationNotice } from "../advice/OfficialInformationCard";
import { QueryClientContext } from "@tanstack/react-query";
import { useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Link, useSearchParams } from "react-router";

import { recordUsage } from "../../../data/usage";
import type { UsageZone } from "../../../data/usageBehaviour";
import { EmptyState } from "../../../design/components/EmptyState";
import { useShellLayout } from "../../../design/shell/layout";
import { useShell } from "../../../design/shell/ShellContext";
import { useLanguage } from "../../../i18n/context";
import { clubCodesFromFixtures } from "../../../lib/clubs";
import { AdviceRequestPanel } from "../advice/AdviceRequestPanel";
import { COMPUTE_COPY, jobStanding, type ComputeCopy } from "../advice/computeCopy";
import { gameweekDeadline } from "../advice/deadline";
import { MemberDecisionControls } from "../advice/MemberDecisionControls";
import { deviceEndedWithoutPlan } from "../device/useDevicePlan";
import { MemberLiveWeekView } from "../live/MemberLiveWeek";
import { useLiveCardPlace } from "../live/liveCardPlace";
import { cachedBundle } from "../live/liveSources";
import { useMemberLiveScore, type MemberLiveDependencies } from "../live/useMemberLiveScore";
import { forwarder as siteForwarder } from "../forwarder/client";
import { useLiveWindow } from "../live/useLiveWindow";
import { useGoalReplay } from "../live/useGoalReplay";
import { useBoardHold, useBoardMoments, useSettledRead } from "../live/useBoardMoments";
import {
  FOLLOW_INTERVAL_MS,
  SLOW_FOLLOW_MS,
  type LiveWindowFilter,
} from "../../liveScore/liveWindow";
import { GoalMomentLayer } from "../../liveScore/GoalMoment";
import { chipsWithPlayedWeek, squadWithPlayedWeek } from "../live/memberLineup";
import { usePlayedLineup } from "../live/usePlayedLineup";
import { DecisionPreferencesPanel } from "../advice/DecisionPreferencesPanel";
import { EVIDENCE_COPY } from "../advice/evidenceCopy";
import { coachAbsences } from "../advice/coachAbsences";
import type { AdviceJob } from "../advice/useAdviceJob";
import { ChipCalendarPage } from "../chips/ChipCalendarPage";
import { WeekChipLine } from "../chips/WeekChipLine";
import { MemberFixtureRail, type RailPlacement } from "../components/MemberFixtureRail";
import { DisclosureIcon } from "../components/memberIcons";
import { AdviceDecision, AdviceDetails, MissingAdviceCard, PlanLineup } from "./MemberAdviceCard";
import { ApplyOnFpl } from "./ApplyOnFpl";
import { MemberSquad } from "./MemberSquad";
import { useLivePlayers } from "../livePlayers/livePlayers";
import { hasLineup, squadOnPitch } from "./squadOnPitch";
import { MemberTopBar } from "./MemberTopBar";
import { MemberSections } from "./MemberSections";
import type { LeagueMemberViewProps } from "./memberPageTypes";
import { useMemberAdviceView } from "./useMemberAdviceView";
import { rivalCandidates } from "../advice/adviceSelection";
import { canDuel, duelRivalId } from "./duelSides";
import { RivalDuel } from "./RivalDuel";
import { LastWeekCard } from "./LastWeekCard";
import { lastWeekResult, playedWeekResult } from "./lastWeekResult";
import { betweenDeadlines } from "./betweenDeadlines";
import { memberTopBar, memberWeekPolicy } from "./memberWeekPolicy";
import { useWeekArrival } from "./weekArrival";
import styles from "./LeagueMemberPage.module.css";

export function LeagueMemberView(props: LeagueMemberViewProps) {
  const { squad } = props;
  const contextKey = [
    squad.payload.league_id,
    squad.payload.entry.entry_id,
    squad.payload.season,
    squad.payload.gameweek,
    squad.payload.source_snapshot_id,
    squad.generated_at_utc,
  ].join(":");
  // A new published squad invalidates both an old result and its in-flight request.
  return <LeagueMemberContent key={contextKey} {...props} />;
}

/** The page's compute button on the decision, while the decision has no plan to show. */
function DecisionCompute({
  label,
  onDevice,
  busy,
  onPress,
}: {
  label: string;
  onDevice: boolean;
  busy: boolean;
  onPress: () => void;
}) {
  return (
    <div className={styles.decisionCompute} data-decision-compute>
      <button
        type="button"
        className={`${styles.applyLink} ${styles.decisionComputeButton}`}
        data-device-compute={onDevice || undefined}
        disabled={busy}
        onClick={onPress}
      >
        {label}
      </button>
    </div>
  );
}

type MemberCopy = ReturnType<typeof useLanguage>["messages"]["leagueMembers"];

/**
 * The state of a request for this page's plan as one quiet line, for the decision heading:
 * it stays beside the result, while the settings sit further down the page. A waiting job's
 * place in line or count of stages goes with its word. Nothing while no request was made, nor
 * when the service could not be reached: the panel says that.
 */
function computeEcho(
  copy: MemberCopy,
  computeCopy: ComputeCopy,
  state: AdviceJob["state"],
): string | null {
  const states = copy.computeEchoStates;
  const word =
    state.phase === "requesting"
      ? states.requesting
      : state.phase === "waiting"
        ? state.status === null
          ? null
          : states[state.status]
        : state.phase === "done" && state.source !== "static-fallback"
          ? states.done
          : state.phase === "failed"
            ? states.failed
            : state.phase === "unavailable"
              ? states.unavailable
              : null;
  if (word === null) return null;
  const standing = state.phase === "waiting" ? jobStanding(computeCopy, state) : null;
  return copy.computeEcho(standing === null ? word : `${word}, ${standing}`);
}

/** The usage record's zone for each tool's page (ADR 0015); the chips page is the resources. */
const TOOL_ZONES: Record<MemberTool, UsageZone> = {
  duel: "duel",
  chips: "resources",
};

/** An address that names no setting: the plain plan for the week. */
const PLAIN_PLAN = new URLSearchParams();

/** A closed section of the page's secondary tools, read one click away. */
function Tool({ title, children }: { title: string; children: ReactNode }) {
  return (
    <details className={styles.tool}>
      <summary className={styles.toolSummary}>
        <DisclosureIcon className={styles.toolIcon} />
        <span>{title}</span>
      </summary>
      <div className={styles.toolBody}>{children}</div>
    </details>
  );
}

function LeagueMemberContent({
  squad,
  advice,
  weekPlan = null,
  coachNews = null,
  adviceIssue,
  adviceLoading = false,
  onRetryAdvice,
  onRetryIndex,
  members = [],
  index = null,
  client,
  capabilities = null,
  computeService = "static",
  computePending = false,
  deviceDependencies,
  liveDependencies,
  duelSquad = null,
  duelIssue,
  windowControl = null,
  deadlinePassed = null,
  now,
  fixtures = null,
  fixturesPending = false,
  scoreboard = null,
  tableNow = null,
  playedFunds,
  history = null,
  tool,
}: LeagueMemberViewProps) {
  useEffect(() => recordUsage({ step: "tool" }), [tool]);
  const { language, messages } = useLanguage();
  const { leagueId, devicePlan } = useLeague().league;
  const copy = messages.leagueMembers;
  const layout = useShellLayout();
  const shell = useShell();
  const view = squad.payload;
  const news = useMemo(() => coachAbsences(coachNews ?? advice, squad), [coachNews, advice, squad]);
  const [searchParams, setSearchParams] = useSearchParams();
  const {
    entryId,
    selection,
    selectionAvailable,
    computeAvailable,
    job,
    device,
    onDevice,
    request,
    shown,
    rejectedContext,
    rejectedUnreadable,
  } = useMemberAdviceView(
    {
      squad,
      advice,
      adviceIssue,
      adviceLoading,
      index,
      client,
      capabilities,
      computeService,
      deviceDependencies,
      fixtures,
    },
    // The chip calendar comes with the plain plan, whatever plan the address carries.
    tool === "chips" ? PLAIN_PLAN : searchParams,
  );
  // Past its deadline the week is closed: nothing is computed for it and none of its plans
  // can be applied, so the page leaves out what only changes or recomputes the plan.
  const closed = deadlinePassed !== null;
  const [initialNow] = useState(Date.now);
  const state = memberWeekPolicy(view, fixtures, scoreboard, now ?? initialNow);
  const deadline = state.planDeadline ?? gameweekDeadline(fixtures, view.season, view.gameweek);
  const canStart = () =>
    !closed && memberWeekPolicy(view, fixtures, scoreboard, Date.now()).planClosed !== true;
  // While one of the live week's matches is played the page follows it, whichever week it
  // shows: a goal by the member's players plays its moment on an open week's page too.
  // What the member's latest live read said (their clubs, the matches still unfinished), kept
  // while no read is made, so the window follows only their matches (the owner's decision 3).
  const [matchFilter, setMatchFilter] = useState<LiveWindowFilter>({});
  // The GOL replay opens from the address alone (`?replay=1`): it plays the member's live week's
  // goals, assists and automatic substitutions one by one, so the board can be seen when no
  // match is on.
  const replaying = searchParams.get("replay") === "1";
  // The member's bundle is read through the app's cache, under the forwarded gate's key, so
  // the phone bar's LIVE pill and LIVE itself read it no second time.
  const queryClient = useContext(QueryClientContext);
  const liveReads = useMemo<MemberLiveDependencies | undefined>(
    () =>
      liveDependencies ??
      (queryClient === undefined
        ? undefined
        : {
            forwarder: { ...siteForwarder, entryBundle: cachedBundle(siteForwarder, queryClient) },
          }),
    [liveDependencies, queryClient],
  );
  const liveEvents =
    scoreboard?.season === view.season && scoreboard.league_id === view.league_id
      ? scoreboard.gameweeks
      : [];
  const liveMatch = useLiveWindow(
    fixtures?.season === view.season ? fixtures : null,
    matchFilter,
    liveEvents,
  );
  const matchOn = closed && liveMatch.open;
  // A closed week's heading: the live mark while a match is on, the week's own name otherwise.
  const closedHeading = !closed
    ? undefined
    : matchOn
      ? copy.liveWeek
      : copy.weekLabel(view.gameweek);
  const liveWeek = useMemberLiveScore(
    view,
    fixtures,
    liveReads,
    (closed || liveMatch.open || liveMatch.slow) && view.league_id === leagueId && !tool,
    // The replay stands in for the page's own reads: nothing follows while it plays. A match
    // that may still be played (stalled) is read now and then until its limit.
    replaying || !(liveMatch.open || liveMatch.slow) ? null : liveMatch.gameweek,
    liveMatch.open ? FOLLOW_INTERVAL_MS : SLOW_FOLLOW_MS,
  );
  if (liveWeek.matches !== null && liveWeek.matches !== matchFilter) {
    setMatchFilter(liveWeek.matches);
  }
  // One GOL layer for the page and its tools, which share this mounted page: it stays as the
  // member moves between them, so a moment already played never plays again on the way back.
  const replay = useGoalReplay(view, fixtures, liveReads, replaying && view.league_id === leagueId);
  const board = useBoardMoments(liveWeek, view.entry.entry_id);
  // The live score holds the points of the board's queued moments until each one's run lands;
  // the replay brings no real points, so it holds nothing.
  const hold = useBoardHold(replaying ? null : board);
  const goalBatch = replaying
    ? replay === null
      ? null
      : { id: `replay:${replay.id}`, items: replay.items }
    : board === null
      ? null
      : { id: `live:${board.id}`, items: board.items };
  const goalMoments = (
    <GoalMomentLayer
      batch={goalBatch}
      source={replaying ? "replay" : "live"}
      scoring={!replaying}
      onLanded={hold.landed}
    />
  );
  // While the board plays, the page draws the read from before its first moment: the card and
  // the pitch take the newest one together once its last moment has landed.
  const drawnLive = useSettledRead(liveWeek.shown, hold.waiting, String(view.entry.entry_id));
  // Whether the live week's card is to be expected, by what the page holds before its first
  // read: the card's place is kept only then (liveCardPlace.ts).
  const livePlace = useLiveCardPlace(view, fixtures, now ?? initialNow);
  // One squad object for each read the page draws, so what is drawn from it is not taken for
  // new on the page's next render.
  // A bundle that still names the week before (the game has not moved on yet) is not this
  // week's squad, so it is not drawn as one.
  const playedLineup =
    drawnLive?.lineup != null && drawnLive.lineup.gameweek >= view.gameweek
      ? drawnLive.lineup
      : null;
  const displayedSquad = useMemo(
    () => (closed ? squadWithPlayedWeek(view, playedLineup) : view),
    [closed, view, playedLineup],
  );
  // With the service answering, a selection it computes and nobody published is not a
  // dead end: the panel offers the computation and no "not listed" card stands beside it.
  // The same holds for a selection the member's device solves, until a run ends without a
  // plan: the card then says what is published again. Both hold only while the week is
  // open; a closed week has no panel, so the card says what is published.
  const deviceComputes = device.available && !deviceEndedWithoutPlan(device.state);
  const computeOnly =
    selection.status === "not-listed" &&
    !closed &&
    ((computeAvailable && selection.computable !== undefined) || deviceComputes);
  // The page has one compute button. It stands in the decision while that has no plan to
  // show, and in the settings otherwise; a member who has just changed a setting finds it
  // there, under what they changed, until the plan they ask for is drawn. A change keeps the
  // address of the plan it was made over: the new address comes a moment later, and until
  // then that plan is still the one on the page.
  const address = searchParams.toString();
  const [changed, setChanged] = useState<{ over: string | null } | null>(null);
  if (changed !== null && shown && changed.over !== address) setChanged(null);
  const decisionComputes = computeOnly && !rejectedContext && !adviceLoading && !shown;
  const pressAtDecision = decisionComputes && changed === null;
  const decisionTitle = useRef<HTMLHeadingElement>(null);
  // The duel (#1133): the other human members, and the one `?duel=` names among them.
  const duelCandidates = rivalCandidates(members, view.entry.entry_id);
  const duelId = duelRivalId(searchParams, members, view.entry.entry_id);
  // Side by side after the deadline: the two published documents are from before it, so they
  // hold the squads from before the last transfers, armbands and chips. Each team's played
  // picks are read once and set in their place; until both are read nothing is drawn, and
  // picks that cannot be read are not replaced by the squads from before.
  const duelRival = duelSquad?.payload.entry.entry_id === duelId ? duelSquad : null;
  const toolPlayed = closed && tool !== undefined && view.league_id === leagueId;
  const duelPlayed = toolPlayed && tool === "duel";
  // The chips page reads the same bundle for the chip played at the deadline: the published
  // chip record is from before it and would still offer that chip.
  const ownPlayed = usePlayedLineup(
    view,
    tool === "chips" ? toolPlayed : duelPlayed && duelRival !== null,
    liveReads,
  );
  const chipsSquad = useMemo(
    () =>
      ownPlayed.week === null
        ? displayedSquad
        : { ...displayedSquad, ...chipsWithPlayedWeek(displayedSquad, ownPlayed.week) },
    [displayedSquad, ownPlayed.week],
  );
  const rivalPlayed = usePlayedLineup(duelRival?.payload ?? null, duelPlayed, liveReads);
  const duelSides = useMemo((): {
    squad: typeof squad;
    rival: typeof duelRival;
    issue: typeof duelIssue;
  } => {
    if (!duelPlayed || duelRival === null) return { squad, rival: duelRival, issue: duelIssue };
    if (ownPlayed.pending || rivalPlayed.pending) return { squad, rival: null, issue: "loading" };
    if (ownPlayed.lineup === null || rivalPlayed.lineup === null) {
      return { squad, rival: null, issue: "unreadable" };
    }
    return {
      squad: { ...squad, payload: squadWithPlayedWeek(view, ownPlayed.lineup) },
      rival: {
        ...duelRival,
        payload: squadWithPlayedWeek(duelRival.payload, rivalPlayed.lineup),
      },
      issue: undefined,
    };
  }, [
    duelPlayed,
    duelRival,
    duelIssue,
    squad,
    view,
    ownPlayed.pending,
    ownPlayed.lineup,
    rivalPlayed.pending,
    rivalPlayed.lineup,
  ]);
  const selectionSummary = [
    copy.strategies["saf-puan"].name,
    messages.decision.week(selection.request.window),
    selection.request.model === "football" ? copy.modelNames.football : null,
    selection.top100.weight !== 0 ? copy.top100Weight(selection.top100.weight) : null,
    selection.evidence.on ? EVIDENCE_COPY[language].legend : null,
    selection.chip.chip ? copy.chipNames[selection.chip.chip] : null,
  ]
    .filter(Boolean)
    .join(" · ");
  const echo = computeEcho(copy, COMPUTE_COPY[language], job.state);
  const codes = useMemo(() => clubCodesFromFixtures(fixtures), [fixtures]);
  // FPL's newest word on every player: the squad's flags and prices while the week is decided.
  const livePlayers = useLivePlayers();
  // The member's latest finished week, from the scoreboard and their history; null leaves
  // the page without the card. It is called last week against the week the top bar names.
  const settled = lastWeekResult(view, scoreboard, history);
  const played = useMemo(
    () =>
      closed &&
      scoreboard?.season === view.season &&
      scoreboard.league_id === view.league_id &&
      betweenDeadlines(view, fixtures, now ?? initialNow) &&
      settled?.gameweek !== view.gameweek
        ? playedWeekResult(view, drawnLive, tableNow, weekPlan, history)
        : null,
    [
      closed,
      view,
      fixtures,
      now,
      initialNow,
      settled?.gameweek,
      drawnLive,
      tableNow,
      weekPlan,
      history,
      scoreboard,
    ],
  );
  const lastWeek = played ?? settled;
  const barWeek = memberTopBar(view, fixtures, scoreboard, deadlinePassed, now).week.gameweek;
  const plan = !adviceLoading && shown ? shown.envelope.payload : null;
  const onPitch = squadOnPitch(closed ? null : plan, displayedSquad);
  // The week can still be changed only while the calendar states a deadline that is ahead:
  // an unknown deadline is not an open week, so nothing is offered to apply then.
  const weekOpen = !closed && deadline !== null;
  // The way to make the decision on the game's own page, in a new tab. It is placed in the
  // document where it is seen (the heading row, or the end of the decision on a phone), so
  // the tab order follows the screen.
  const apply =
    plan && weekOpen ? <ApplyOnFpl plan={plan} squad={view} canOpen={canStart} /> : null;
  // The page arrives once, and its decision once it is drawn (weekArrival.ts).
  const arrival = useRef<HTMLDivElement>(null);
  useWeekArrival(arrival, !adviceLoading && shown != null);
  // One fixture rail: its own column from 1180 px (and on a page rendered without the
  // shell), beside the squad on a tablet, and a sheet over the page on a phone.
  const railPlacement: RailPlacement = !shell
    ? "column"
    : layout === "phone"
      ? "sheet"
      : layout === "tablet"
        ? "flow"
        : "column";
  const railWeek = closed ? state.weeks.memberRail : state.weeks.plan;
  const rail = (
    <MemberFixtureRail
      placement={railPlacement}
      fixtures={railWeek === null ? null : fixtures}
      pending={railWeek !== null && fixturesPending}
      season={view.season}
      gameweek={railWeek ?? view.gameweek}
      moves={closed ? [] : (plan?.moves ?? [])}
      eleven={onPitch.eleven}
      codes={codes}
    />
  );
  const squadArea = (
    <div className={styles.squadArea}>
      <div className={styles.squadGrid}>
        <MemberSquad
          pointsKind={closed ? "actual" : "expected"}
          onPitch={onPitch}
          plan={closed ? null : plan}
          codes={codes}
          news={news}
          held={displayedSquad}
          fixtures={fixtures}
          live={livePlayers}
          list={
            !closed && plan && hasLineup(plan) ? <PlanLineup view={plan} codes={codes} /> : null
          }
        />
        {railPlacement === "flow" ? rail : null}
      </div>
    </div>
  );

  // The plan's settings sit under the decision they change. A member opens the page to
  // read this week's move; the controls that recompute it are one link away, not in front.
  const planSettings = (
    <section
      id="plan-settings"
      aria-labelledby="plan-settings-title"
      className={styles.planSettings}
      // The decision's "change settings" link lands here; focus follows it.
      tabIndex={-1}
      onChange={() => setChanged({ over: shown ? address : null })}
    >
      {/* The plan is the most points; the member chooses how many weeks it looks ahead. */}
      <MemberDecisionControls
        entryId={entryId}
        index={selection.status === "index-error" ? null : index}
        capabilities={capabilities}
        onDevice={onDevice}
        part="plan"
      />
      {/* The Top 100 influence stays in front, just after the plan: its options are useful
          enough not to fold away (#1248). */}
      <MemberDecisionControls
        entryId={entryId}
        index={selection.status === "index-error" ? null : index}
        capabilities={capabilities}
        onDevice={onDevice}
        part="top100"
      />
      {/* What a member changes rarely waits folded: the experimental model, beside the
          manager's word and the chips. */}
      <Tool title={copy.advancedSettings}>
        <MemberDecisionControls
          entryId={entryId}
          index={selection.status === "index-error" ? null : index}
          capabilities={capabilities}
          onDevice={onDevice}
          part="model"
        />
        <MemberDecisionControls
          entryId={entryId}
          index={selection.status === "index-error" ? null : index}
          capabilities={capabilities}
          onDevice={onDevice}
          part="advanced"
        />
        <DecisionPreferencesPanel squad={view} available={capabilities?.preferences === true} />
      </Tool>
      <AdviceRequestPanel
        dockClassName={styles.computeDock}
        request={request}
        job={job}
        device={device}
        button={!pressAtDecision}
        returnFocus={decisionTitle}
        canStart={canStart}
        selectionAvailable={
          selectionAvailable &&
          !selection.evidence.on &&
          selection.top100.weight === 0 &&
          selection.chip.chip === null
        }
        service={
          selection.computable ? "ready" : computeService === "ready" ? "static" : computeService
        }
        computable={computeAvailable}
        pending={computePending}
        chipChosen={selection.chip.chip !== null}
      />
    </section>
  );

  // The member's tools, each its own page that the sidebar links (lib/leagueAddresses.ts);
  // a duel this member's league has no rival for is null and its page says so.
  const tools: Record<MemberTool, ReactNode> = {
    duel: (
      <section
        aria-labelledby="member-tool-title"
        className={styles.toolBody}
        data-zone={TOOL_ZONES.duel}
      >
        <h2 className={styles.decisionTitle} id="member-tool-title">
          {copy.duelTitle}
        </h2>
        {canDuel(squad) && duelCandidates.length > 0 ? (
          <RivalDuel
            squad={duelSides.squad}
            candidates={duelCandidates}
            selected={duelId}
            rival={duelSides.rival}
            issue={duelSides.issue}
            onSelect={(rivalId) =>
              setSearchParams(
                (current) => {
                  const next = new URLSearchParams(current);
                  next.set("duel", String(rivalId));
                  return next;
                },
                { replace: true },
              )
            }
          />
        ) : (
          <EmptyState title={copy.toolEmpty} />
        )}
      </section>
    ),
    chips: (
      <section aria-labelledby="chip-calendar-title" data-zone={TOOL_ZONES.chips}>
        <ChipCalendarPage
          squad={chipsSquad}
          device={device}
          table={devicePlan}
          fixtures={fixtures}
          closed={closed}
        />
      </section>
    ),
  };

  if (tool !== undefined) {
    return (
      <>
        {goalMoments}
        <div className={styles.layout}>
          <div className={styles.page}>
            <MemberTopBar
              squad={squad}
              members={members}
              fixtures={fixtures}
              scoreboard={scoreboard}
              tableNow={tableNow}
              playedFunds={playedFunds}
              deadlinePassed={deadlinePassed}
              now={now}
            />
            {tools[tool]}
          </div>
        </div>
      </>
    );
  }

  return (
    <>
      {goalMoments}
      <div ref={arrival} className={styles.layout} data-rail={railPlacement}>
        <div className={styles.page} data-closed-week={closed ? view.gameweek : undefined}>
          <MemberTopBar
            squad={squad}
            members={members}
            fixtures={fixtures}
            scoreboard={scoreboard}
            tableNow={tableNow}
            playedFunds={playedFunds}
            deadlinePassed={deadlinePassed}
            now={now}
          />
          {/* A phone's one column is long: the strip keeps its two parts a tap away, pinned
            under the phone bar once the decision has been read past. Wider layouts pin the
            top bar instead and show more of the page at once. */}
          {layout === "phone" ? <MemberSections closedName={closedHeading} /> : null}

          {/* The week being played (#1008) opens a closed week's page: what the member's week
            has come to, before anything else. A closed week leaves the plan's settings out, so
            the card adds nothing to the open week's page. It needs the calendar for each
            club's id. */}
          {deadlinePassed !== null && fixtures !== null && view.league_id === leagueId ? (
            <MemberLiveWeekView
              squad={view}
              live={{ ...liveWeek, shown: drawnLive }}
              brought={drawnLive === liveWeek.shown ? 0 : hold.brought}
              place={livePlace}
            />
          ) : null}

          {/* What the member's last finished week came to, before what this week decides. A
            closed week's page is about the week being played, so a week before it stays out:
            two weeks' results on one page read as one. */}
          {lastWeek && !(closed && lastWeek.gameweek < view.gameweek) ? (
            <LastWeekCard
              result={lastWeek}
              barWeek={barWeek}
              historyHref={
                lastWeek.suggested !== null && view.league_id === leagueId && leagueId > 0
                  ? memberHistoryAddress(leagueId, entryId)
                  : null
              }
            />
          ) : null}

          <section aria-labelledby="entry-advice-title" className={styles.adviceSection}>
            <div className={`${styles.decision} board`} data-mark="decision" data-zone="decision">
              <div className={styles.headingRow}>
                <div className={styles.headingText}>
                  {/* Once the deadline has passed the page is the week being played, not a
                    plan, and the settings' summary goes with the plan. The heading is the
                    green mark with its pulsing light only while one of the member's matches
                    is played, as LIVE's own light is; between matches, before the first and
                    after the last it names the week. */}
                  <h2
                    ref={decisionTitle}
                    className={styles.decisionTitle}
                    id="entry-advice-title"
                    data-live={matchOn || undefined}
                    tabIndex={-1}
                  >
                    {matchOn ? <span className={styles.liveLight} aria-hidden="true" /> : null}
                    {closedHeading ?? copy.decisionTitle}
                  </h2>
                  {closed ? null : (
                    <p className={styles.selectionSummary} data-testid="member-selection-summary">
                      {selectionSummary}
                    </p>
                  )}
                  {/* The settings now sit under the decision, so the way to them is named
                    where the decision says which settings it was made under. A closed
                    week has no settings to go to. */}
                  {closed ? null : (
                    <a href="#plan-settings" className={styles.changePlan}>
                      {copy.changePlan}
                    </a>
                  )}
                  <p className={styles.echo} aria-live="polite">
                    {echo}
                  </p>
                </div>
                {layout === "phone" ? null : apply}
              </div>
              {/* Under LIVE WEEK nothing waits on the plan, which is not drawn there. */}
              {adviceLoading ? (
                closed ? null : (
                  <EmptyState title={copy.loadingAdvice} />
                )
              ) : shown ? (
                // Under LIVE WEEK the closed week's plan is not drawn: the week being played is.
                closed ? null : (
                  <AdviceDecision shown={shown} squad={squad} fixtures={fixtures} />
                )
              ) : decisionComputes ? (
                // Nothing published answers this selection, and the member's device or the
                // service computes it: the decision holds the button rather than standing
                // empty above the settings, and no card says a plan is missing.
                pressAtDecision ? (
                  <DecisionCompute
                    label={copy.computeButton}
                    onDevice={deviceComputes}
                    busy={
                      device.state.phase === "loading" ||
                      device.state.phase === "solving" ||
                      job.state.phase === "requesting" ||
                      job.state.phase === "waiting"
                    }
                    onPress={() => {
                      if (!canStart()) return;
                      if (deviceComputes) device.run();
                      else job.compute(request);
                    }}
                  />
                ) : null
              ) : closed ? null : (
                // Under LIVE WEEK no plan is drawn, so no card says one is missing or points at one.
                <MissingAdviceCard
                  issue={
                    rejectedContext
                      ? "context-mismatch"
                      : rejectedUnreadable
                        ? "unavailable"
                        : (adviceIssue ??
                          (selection.status !== "ready" ? selection.status : "not-computed"))
                  }
                  onRetry={
                    adviceIssue === "index-error"
                      ? onRetryIndex
                      : rejectedContext ||
                          rejectedUnreadable ||
                          adviceIssue === "published-missing" ||
                          adviceIssue === "unavailable"
                        ? onRetryAdvice
                        : undefined
                  }
                  // With no service to ask, Hesapla only reads this same document again, and a
                  // press being answered is not offered again.
                  canCompute={
                    computeAvailable &&
                    computeService !== "static" &&
                    job.state.phase !== "requesting" &&
                    job.state.phase !== "waiting"
                  }
                />
              )}
              {layout === "phone" ? apply : null}
            </div>
            {closed ? null : (
              <WeekChipLine
                entryId={entryId}
                solved={device.state.phase === "done" ? device.state.calendar : null}
                fixtures={fixtures}
                calendarAddress={memberToolAddress(leagueId, entryId, "chips")}
              />
            )}
            {squadArea}
            {/* One team on its own (league 0) has no league address for its history. */}
            {view.league_id === leagueId && leagueId > 0 ? (
              <p className={styles.historyLink}>
                <Link className="tap-target" to={memberHistoryAddress(leagueId, entryId)}>
                  {messages.suggestionHistory.title}
                </Link>
              </p>
            ) : null}
            {!adviceLoading && shown && !closed ? (
              <>
                {/* It names the compute button, which a closed week does not have. */}
                <NewInformationNotice
                  view={shown.envelope.payload}
                  latest={closed ? undefined : capabilities?.decisionInformation}
                />
                <AdviceDetails shown={shown} windowControl={windowControl} />
              </>
            ) : null}
          </section>

          {/* Every setting in it changes or recomputes a plan the closed week cannot apply. */}
          {closed ? null : planSettings}
        </div>
        {railPlacement === "column" ? rail : null}
        {railPlacement === "sheet" ? createPortal(rail, document.body) : null}
      </div>
    </>
  );
}
