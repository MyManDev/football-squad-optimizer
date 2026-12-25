import { memberAddress } from "../../../lib/leagueAddresses";
import { useLeagueId } from "../useLeague";
import { Link } from "react-router";
import { Fragment, useEffect, useMemo, useState, type CSSProperties, type ReactNode } from "react";

import { EmptyState } from "../../../design/components/EmptyState";
import { useShellLayout } from "../../../design/shell/layout";
import { useLanguage } from "../../../i18n/context";
import { points } from "../../../lib/format";
import { useFixtures } from "../../fixtures/useFixtures";
import type { FixturesPayload } from "../../fixtures/types";
import { gameweekDeadline } from "../advice/deadline";
import { useMinuteClock } from "../../../lib/useMinuteClock";
import { ChipBoxes } from "../chips/ChipBoxes";
import { CHIP_CALENDAR_COPY } from "../chips/chipCalendarCopy";
import { useChipsLeft, type ChipsLeft } from "../chips/useChipsLeft";
import { SECOND_CHIPS_FROM } from "../chipShape";
import { MoveArrow } from "../components/memberIcons";
import { RowDetailsFigures, RowDetailsToggle } from "../components/RowDetails";
import { ScoreboardSection } from "../components/ScoreboardCard";
import { useOpenRows } from "../components/useOpenRows";
import { leagueRace } from "../race/leagueRace";
import { LeagueRaceCard } from "../race/LeagueRaceCard";
import { LeagueDataMissing } from "../data";
import { useLeagueIdentity } from "../identity/useLeagueIdentity";
import { useEntrySquad, useLeagueMembers, useLeagueScoreboard } from "../useLeagueReads";
import { follower, gapToLeader, leaderTotal, netWeekPoints } from "../standing";
import type {
  EntrySquad,
  HumanEntryView,
  LeagueMembers,
  LeagueViewEnvelope,
  RankMovement,
  Scoreboard,
} from "../types";
import { ScoreBug, TopWeek } from "./MemberTopBar";
import { scoreBugCells, weekFigureLabel } from "./scoreBug";
import { memberWeekPolicy, topBarWeek } from "./memberWeekPolicy";
import { useTableNow, type TableNow } from "./tableNow";
import { betweenDeadlines } from "./betweenDeadlines";
import { playedBoard } from "./playedBoard";
import { usePlayedBoard } from "./usePlayedBoard";
import barStyles from "./LeagueMemberPage.module.css";
import styles from "./LeagueMembersPage.module.css";

const NO_MEMBERS: LeagueMembers["members"] = [];

export function LeagueMembersPage() {
  const { messages } = useLanguage();
  const copy = messages.leagueMembers;
  const viewer = useLeagueIdentity(useLeagueId()).member;
  const query = useLeagueMembers();
  // The viewer's own squad document, only once the visitor has said who they are: it holds
  // the bank and the free transfers. The member page shares the read.
  const viewerSquad = useEntrySquad(viewer?.entryId, viewer !== null);
  const fixtures = useFixtures();
  // The scoreboard the league race is drawn from; a missing or failed read draws no race. The
  // weekly scoreboard at the bottom of the page reads it too, with the week being played.
  const scoreboard = useLeagueScoreboard();
  const played = usePlayedBoard(scoreboard.data?.payload ?? null);
  // Re-read once a minute and at the week policy's next boundary (a deadline, a kickoff, the
  // end of a match's window), so an open page notices its deadline passing, and its top bar
  // moves on with LIVE, at the moment they come.
  const [boundary, setBoundary] = useState<number | null>(null);
  const now = useMinuteClock(Date.now, boundary);
  const state =
    query.data === undefined
      ? null
      : memberWeekPolicy(query.data.payload, fixtures.data, scoreboard.data?.payload, now);
  const nextBoundary = state?.changesIn == null ? null : state.clock + state.changesIn;
  useEffect(() => {
    if (boundary === nextBoundary) return undefined;
    const timer = window.setTimeout(() => setBoundary(nextBoundary), 0);
    return () => window.clearTimeout(timer);
  }, [boundary, nextBoundary]);
  const deadlinePassed = state?.planClosed === true ? state.planDeadline : null;
  // Who has which chips left for the next deadline, from each team's own season.
  const view = query.data?.payload;
  const teams = useMemo(
    () =>
      view === undefined || SECOND_CHIPS_FROM[view.season] === undefined
        ? []
        : view.members.flatMap((member) =>
            member.member_kind === "human" ? [member.entry_id!] : [],
          ),
    [view],
  );
  const chipsLeft = useChipsLeft(
    teams,
    view?.season ?? "",
    (view?.gameweek ?? 0) + (deadlinePassed === null ? 0 : 1),
    deadlinePassed,
  );
  // The published rows stop at the week before. While this one is played, the game's own
  // table is laid over them: one read, and none while the week is open.
  const tableNow = useTableNow(
    query.data?.payload.members ?? NO_MEMBERS,
    query.data?.payload ?? null,
    deadlinePassed !== null,
    fixtures.data,
    now,
  );
  if (query.isPending) return <EmptyState title={copy.loading} />;
  if (query.isError) {
    const missing = query.error instanceof LeagueDataMissing;
    return (
      <EmptyState page title={missing ? copy.notAvailable : copy.membersUnreadable}>
        {!missing ? (
          <button type="button" onClick={() => void query.refetch()}>
            {copy.retryPublishedRead}
          </button>
        ) : null}
      </EmptyState>
    );
  }
  return (
    <LeagueMembersView
      envelope={query.data}
      viewerSquad={viewer !== null ? (viewerSquad.data ?? null) : null}
      fixtures={fixtures.data ?? null}
      deadlinePassed={deadlinePassed !== null}
      now={now}
      chipsLeft={teams.length > 0 ? chipsLeft : null}
      scoreboard={scoreboard.isError ? null : (scoreboard.data?.payload ?? null)}
      tableNow={tableNow}
    >
      <ScoreboardSection played={played} />
    </LeagueMembersView>
  );
}

/**
 * The league table, as D-Lig draws it: the gameweek and its deadline in the top bar (with
 * the viewer's score bug), the league's name over the table as the page's one focal point,
 * the chips each team still has in it, and under it the member right behind the viewer, then
 * the league race and the weekly scoreboard.
 *
 * Every figure is a published one or arithmetic on published ones: the week net of that
 * week's hit, and the gap to the leader's total. An unknown number is a dash, never 0.
 * While the week is being played and the game's table has been read (`tableNow`), the rows,
 * their order and their figures are the table's, and the week's figure is the week so far.
 * Before the deadline a forwarded league's rows take the last week's net from its board, as
 * a published league's rows state it. The system's paper squad is never a row here, and
 * nothing here links to it.
 *
 * On a phone a row carries what a member looks for first: rank, movement, the team and the
 * manager, and the total. The week's net and the gap to the leader fold out under the row
 * from a chevron at its end, so no column shrinks its figures to fit the screen.
 */
/**
 * The first three on a podium over the table, as a broadcast shows a final standing: second,
 * first and third from the left, each with the team, the manager (a link to their page) and
 * the total. The table under it still lists every member, the three included.
 */
function Podium({
  rows,
  count,
}: {
  rows: readonly HumanEntryView[];
  count: (value: number) => string;
}) {
  const { language, messages } = useLanguage();
  const leagueId = useLeagueId();
  const copy = messages.leagueMembers;
  const top = [1, 2, 3].map((rank) => rows.find((member) => member.rank === rank) ?? null);
  if (top.some((member) => member === null)) return null;
  const order = [top[1]!, top[0]!, top[2]!];
  return (
    <ol className={styles.podium} aria-label={language === "tr" ? "İlk üç" : "Top three"}>
      {order.map((member) => (
        <li key={member.entry_id} className={styles.step} data-place={member.rank}>
          <span className={styles.place} aria-hidden="true">
            {member.rank}
          </span>
          <span className={styles.podiumTeam}>{member.team_name ?? copy.unknownTeam}</span>
          <Link
            className={`${styles.podiumManager} tap-target`}
            to={memberAddress(leagueId, member.entry_id!)}
          >
            {member.manager_name ?? copy.unknownMember}
          </Link>
          <span className={`${styles.podiumTotal} num`}>
            {member.total_points === null ? "-" : count(member.total_points)}
          </span>
        </li>
      ))}
    </ol>
  );
}

export function LeagueMembersView({
  envelope,
  viewerSquad = null,
  fixtures = null,
  deadlinePassed = false,
  chipsLeft = null,
  scoreboard = null,
  tableNow = null,
  now,
  children,
}: {
  envelope: LeagueViewEnvelope<LeagueMembers>;
  /**
   * The game's table laid over the published rows while the week is being played, or a
   * forwarded league's rows with the last week from its board before the deadline.
   */
  tableNow?: TableNow | null;
  /** The published scoreboard the league race is drawn from; none, no race. */
  scoreboard?: Scoreboard | null;
  /** The viewer's own squad document, for the bank and the free transfers. */
  viewerSquad?: LeagueViewEnvelope<EntrySquad> | null;
  fixtures?: FixturesPayload | null;
  /** The calendar's deadline for this gameweek has passed. */
  deadlinePassed?: boolean;
  now?: number;
  /** The chips each team has left, by entry id; null where the season's chips are not known. */
  chipsLeft?: ChipsLeft | null;
  /** What closes the page under the race: the weekly scoreboard, where the page reads it. */
  children?: ReactNode;
}) {
  const { language, locale, messages } = useLanguage();
  const leagueId = useLeagueId();
  const copy = messages.leagueMembers;
  const viewer = useLeagueIdentity(leagueId).member;
  const view = envelope.payload;
  // A published example can include our virtual team; the visitor list is for members.
  const rows = (tableNow?.members ?? view.members).filter(
    (member): member is HumanEntryView => member.member_kind === "human",
  );
  const scored = tableNow !== null ? tableNow.scored_gameweek : view.scored_gameweek;
  const viewerRow =
    viewer === null ? null : (rows.find((member) => member.entry_id === viewer.entryId) ?? null);
  const lead = leaderTotal(rows);
  const chaser = viewerRow ? follower(rows, viewerRow) : null;
  const squad =
    viewerRow && viewerSquad?.payload.entry.entry_id === viewerRow.entry_id
      ? viewerSquad.payload
      : null;
  const state = memberWeekPolicy(view, now === undefined ? null : fixtures, scoreboard, now ?? 0);
  const deadline = state.planDeadline ?? gameweekDeadline(fixtures, view.season, view.gameweek);
  // The heading and the coming deadline follow the same policy as the member page.
  const week = topBarWeek(state, fixtures, view.season, {
    gameweek: state.weeks.topBar ?? view.gameweek,
    deadline,
    passed: deadlinePassed,
  });
  // The members' week figures are the scored week's: last week only while that is the week
  // before the one the bar names, and otherwise named by its own week.
  const scoredLabel = weekFigureLabel(scored, week.gameweek, {
    lastWeek: copy.lastWeekLabel,
    gameweekShort: messages.common.gameweekShort,
  });
  // As on the member's page: past the deadline the bank and the free transfers are left out.
  const cells = viewerRow
    ? scoreBugCells(
        viewerRow,
        rows.length,
        deadlinePassed || state.weeks.resources === null ? null : squad,
        locale,
        copy,
        scoredLabel,
      )
    : [];
  const count = (value: number) => points(value, 0, locale);
  const played = playedBoard(
    scoreboard,
    view,
    tableNow,
    now !== undefined && betweenDeadlines(view, fixtures, now),
  );
  const race =
    scoreboard !== null ? leagueRace(scoreboard, view.members, view.scored_gameweek, played) : null;
  const phone = useShellLayout() === "phone";
  // Only a phone draws the fold.
  const fold = useOpenRows();
  // The header the week's figures stand under, in full: the view is labelled with the
  // coming gameweek, the scores are an earlier one's, and net of that week's hits.
  const weekHeading = scored === null ? copy.gameweekNetPoints : copy.gameweekNetPointsFor(scored);

  return (
    <div className={styles.page}>
      <header className={barStyles.topBar} data-zone="topbar">
        <TopWeek {...week} now={week.deadlineGameweek !== undefined ? now : undefined} />
        <ScoreBug cells={cells} />
      </header>

      <div className={styles.columns}>
        <section className={styles.tableColumn} aria-labelledby="league-table-title">
          <h1 className={styles.title} id="league-table-title">
            {view.league_name}
          </h1>

          <Podium rows={rows} count={count} />

          <table id="league-member-list" className={styles.table} data-zone="member-table">
            <caption className="visually-hidden">{copy.caption(view.league_name)}</caption>
            <thead>
              <tr>
                <th scope="col" className={styles.rank}>
                  {copy.rank}
                </th>
                <th scope="col" className={styles.move}>
                  <span className="visually-hidden">{copy.movement}</span>
                </th>
                <th scope="col">{copy.team}</th>
                {phone || chipsLeft === null ? null : (
                  <th scope="col" className={styles.chips}>
                    {CHIP_CALENDAR_COPY[language].left}
                  </th>
                )}
                {phone ? null : (
                  <th scope="col" className={styles.week}>
                    <span aria-hidden="true">{scoredLabel}</span>
                    <span className="visually-hidden">{weekHeading}</span>
                  </th>
                )}
                <th scope="col" className={styles.total}>
                  {copy.total}
                </th>
                {phone ? (
                  <th scope="col" className={styles.details}>
                    <span className="visually-hidden">{copy.storyDetail}</span>
                  </th>
                ) : (
                  <th scope="col" className={styles.gap}>
                    {copy.leaderGap}
                  </th>
                )}
              </tr>
            </thead>
            <tbody>
              {rows.map((member, index) => {
                const isViewer = member === viewerRow;
                const net = netWeekPoints(member);
                const gap = gapToLeader(lead, member);
                const left = chipsLeft?.get(member.entry_id!);
                const open = phone && fold.isOpen(member.entry_id!);
                const detailsId = `league-member-${member.entry_id}-details`;
                const gapCell =
                  gap === null ? (
                    "—"
                  ) : gap === 0 ? (
                    <span className={styles.leader}>{copy.leaderMark}</span>
                  ) : (
                    count(gap)
                  );
                return (
                  <Fragment key={member.entry_id}>
                    <tr
                      className={isViewer ? styles.viewerRow : undefined}
                      style={{ "--row": index } as CSSProperties}
                      aria-current={isViewer ? "true" : undefined}
                    >
                      <td className={styles.rank}>{member.rank > 0 ? member.rank : "—"}</td>
                      <td className={styles.move}>
                        <Movement movement={member.movement} places={member.movement_places} />
                      </td>
                      <td className={styles.teamColumn}>
                        <div className={styles.teamCell}>
                          <span className={styles.teamName}>
                            {member.team_name ?? copy.unknownTeam}
                          </span>
                          <span className={styles.manager}>
                            <Link
                              className={`${styles.memberLink} tap-target`}
                              to={memberAddress(leagueId, member.entry_id!)}
                            >
                              {member.manager_name ?? copy.unknownMember}
                            </Link>
                            {isViewer ? (
                              // The space, a word joiner and the mark: see .viewerMark.
                              <span className={styles.viewerMark}>
                                <span> </span>
                                {"\u2060"}
                                <span>· {copy.viewerYouBadge}</span>
                              </span>
                            ) : null}
                          </span>
                          {phone && left !== undefined ? (
                            <span className={styles.phoneChips}>
                              {left ? (
                                <ChipBoxes left={left} />
                              ) : (
                                `${CHIP_CALENDAR_COPY[language].left} —`
                              )}
                            </span>
                          ) : null}
                        </div>
                      </td>
                      {phone || chipsLeft === null ? null : (
                        <td className={styles.chips}>
                          {left ? <ChipBoxes left={left} places /> : left === null ? "—" : null}
                        </td>
                      )}
                      {phone ? null : (
                        <td className={`${styles.week} num`}>{net === null ? "—" : count(net)}</td>
                      )}
                      <td className={`${styles.total} num`}>
                        {member.total_points === null ? "—" : count(member.total_points)}
                      </td>
                      {phone ? (
                        <td className={styles.details}>
                          <RowDetailsToggle
                            open={open}
                            controls={detailsId}
                            label={`${copy.storyDetail}, ${member.team_name ?? copy.unknownTeam}`}
                            onToggle={() => fold.toggle(member.entry_id!)}
                          />
                        </td>
                      ) : (
                        <td className={`${styles.gap} num`}>{gapCell}</td>
                      )}
                    </tr>
                    {open ? (
                      <tr
                        id={detailsId}
                        className={`${styles.detailRow} ${isViewer ? styles.viewerRow : ""}`}
                      >
                        <td colSpan={5}>
                          <RowDetailsFigures
                            figures={[
                              { label: weekHeading, value: net === null ? "—" : count(net) },
                              { label: copy.leaderGap, value: gapCell },
                            ]}
                          />
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                );
              })}
            </tbody>
          </table>

          {chaser ? (
            <p className={styles.chaser}>
              {copy.followerLabel}{" "}
              <strong>
                {chaser.member.manager_name ?? chaser.member.team_name ?? copy.unknownMember}
              </strong>
              {/* Without both totals there is no distance to state, only the name. */}
              {chaser.behind === null ? (
                "."
              ) : (
                <>
                  ,{" "}
                  {chaser.behind === 0
                    ? copy.followerLevel
                    : copy.followerBehind(count(chaser.behind))}
                </>
              )}
            </p>
          ) : null}
        </section>

        {/* The league race, from the scoreboard the page reads for it. */}
        {race ? (
          <div className={styles.race}>
            <LeagueRaceCard
              race={race}
              members={view.members}
              viewerEntry={viewerRow?.entry_id ?? null}
            />
          </div>
        ) : null}

        {children}
      </div>
    </div>
  );
}

/**
 * The movement cell: an arrow and the places moved, '=' for no change, the word for a new
 * member, a dash for anything else. The glyphs are for the eye and a screen reader hears
 * the words; the dash it hears as it is, like the table's other unknown figures.
 */
function Movement({ movement, places }: { movement: RankMovement; places: number | null }) {
  const { messages } = useLanguage();
  const copy = messages.leagueMembers;
  // Up or down only with a positive whole number of places; anything else is not a count.
  const counted =
    (movement === "up" || movement === "down") &&
    typeof places === "number" &&
    Number.isSafeInteger(places) &&
    places > 0
      ? { direction: movement, places }
      : null;
  const words =
    movement === "new"
      ? copy.newMember
      : movement === "same" && places === 0
        ? copy.movementLabel("same", 0)
        : counted
          ? copy.movementLabel(counted.direction, counted.places)
          : null;
  return (
    <>
      <span
        className={styles.moveMark}
        aria-hidden={words === null ? undefined : "true"}
        data-movement={movement}
      >
        {counted ? (
          <>
            <MoveArrow direction={counted.direction} />
            {counted.places}
          </>
        ) : movement === "same" && places === 0 ? (
          "="
        ) : movement === "new" ? (
          copy.newMember
        ) : (
          "—"
        )}
      </span>
      {words === null ? null : <span className="visually-hidden">{words}</span>}
    </>
  );
}
