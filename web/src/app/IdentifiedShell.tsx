import { useQuery } from "@tanstack/react-query";
import { useCallback, useMemo, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router";

import { PageShell } from "../design/components/PageShell";
import { useShellLayout } from "../design/shell/layout";
import { NO_IDENTITY, type ShellIdentity } from "../design/shell/nav";
import { findLeague, loadLeagueDirectory } from "../features/league/directory";
import { useLeagueIdentity } from "../features/league/identity/useLeagueIdentity";
import { LEAGUE_READ, leagueKeys } from "../features/league/queries";
import {
  useLivePill,
  useLiveWeekOn,
  type LivePillTarget,
} from "../features/league/live/useLivePill";
import { ReminderSwitch } from "../features/reminder/ReminderSwitch";
import { useLanguage } from "../i18n/context";
import {
  entryLiveAddress,
  FIND_YOURSELF,
  leagueIdInAddress,
  memberLiveAddress,
  membersAddress,
} from "../lib/leagueAddresses";

/**
 * The app shell with the visitor's identity handed in. The shell lives in design/, which
 * reads nothing of the league feature, so the league and the claimed member reach it here
 * as plain props: the sidebar's links, the identity block and its Değiştir, whether the live
 * week is being played (the sidebar lists LIVE only then), and the phone bar's LIVE pill, the
 * address it opens while one of the member's matches is in its window.
 */
export function IdentifiedShell({ children }: { children: ReactNode }) {
  const { messages, language } = useLanguage();
  const location = useLocation();
  const navigate = useNavigate();
  const { leagueId, member, change } = useLeagueIdentity(leagueIdInAddress(location.pathname));
  const standalone = location.pathname.startsWith("/entry/");
  // The directory the league gate reads, under the same key: a league it lists keeps the site's
  // weekly suggestions, one it does not list keeps none. Until it is read the league is taken
  // to keep them, as before.
  const directory = useQuery({
    queryKey: leagueKeys.directory(),
    queryFn: () => loadLeagueDirectory(),
    enabled: leagueId !== null && !standalone,
    ...LEAGUE_READ,
  });
  const records =
    leagueId === null || directory.data === undefined
      ? true
      : findLeague(directory.data, leagueId) !== null;

  const identity = useMemo<ShellIdentity>(
    () =>
      standalone
        ? NO_IDENTITY
        : {
            leagueId,
            records,
            member:
              member === null
                ? null
                : {
                    entryId: member.entryId,
                    league:
                      member.leagueName ?? messages.leagueMembers.leagueNumber(member.leagueId),
                    name:
                      member.managerName ?? member.teamName ?? messages.leagueMembers.unknownMember,
                    team: member.managerName !== null ? member.teamName : null,
                  },
          },
    [leagueId, member, messages, standalone, records],
  );

  // Değiştir drops the claim and asks again in the same league; the next pick opens that
  // member's own page.
  const onChangeMember = useCallback(() => {
    if (leagueId === null) return;
    change();
    navigate(membersAddress(leagueId), { state: FIND_YOURSELF });
  }, [leagueId, change, navigate]);

  // The pill opens the claimed member's LIVE page, or on /entry/<id> that team's own.
  const entry = /^\/entry\/(\d+)(?:\/|$)/.exec(location.pathname)?.[1];
  const pillTarget = useMemo<LivePillTarget | null>(
    () =>
      standalone
        ? entry === undefined
          ? null
          : { entryId: Number(entry), to: entryLiveAddress(entry) }
        : member === null || leagueId === null
          ? null
          : { entryId: member.entryId, to: memberLiveAddress(leagueId, member.entryId) },
    [standalone, entry, member, leagueId],
  );
  // Only the phone bar has the pill, so nothing is read for it on a wider screen.
  const phone = useShellLayout() === "phone";
  const live = useLivePill(pillTarget, phone);
  // The sidebar lists LIVE only while the live week is played, on every screen.
  const liveWeek = useLiveWeekOn(pillTarget);

  const reminder = useMemo(
    () =>
      member === null || leagueId === null
        ? null
        : { leagueId: member.leagueId, entryId: member.entryId, language },
    [member, leagueId, language],
  );

  return (
    <PageShell
      identity={identity}
      onChangeMember={onChangeMember}
      whoExtra={<ReminderSwitch target={reminder} />}
      live={live}
      liveWeek={liveWeek}
    >
      {children}
    </PageShell>
  );
}
