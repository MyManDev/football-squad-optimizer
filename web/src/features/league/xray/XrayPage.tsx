/**
 * Lig Röntgeni: who holds whom in the league. The page stands only for a league that has it
 * (`XRAY_LEAGUES`), behind the league's two steps, so its viewer is the claimed member. A
 * week stepper over small tabs: Sahiplik (the most-held players), Favoriler (the favourites
 * as shirts and the favourite eleven's points) and Niş (the picks few hold, and who holds
 * the most of them). It opens on the latest gameweek whose deadline has passed, with that
 * week's locked squads; the arrows step back to earlier weeks. A fourth tab, Tahmin, is the
 * season's forecasts beside what every player of the game scored; it is of no one gameweek,
 * so it has no stepper and reads no squads.
 */

import { useState } from "react";
import { useSearchParams } from "react-router";

import { EmptyState } from "../../../design/components/EmptyState";
import { useLanguage } from "../../../i18n/context";
import { hasXray } from "../../../lib/leagueAddresses";
import { FixtureChoice } from "../../fixtures/FixtureChoice";
import { DisclosureIcon } from "../components/memberIcons";
import { useLeagueIdentity } from "../identity/useLeagueIdentity";
import { useLeagueId } from "../useLeague";
import { FavouritesTab } from "./FavouritesTab";
import { ForecastTab } from "./ForecastTab";
import { NicheTab } from "./NicheTab";
import { OwnershipTab } from "./OwnershipTab";
import { useXrayWeek, type XrayDependencies } from "./useXrayWeek";
import { XRAY_COPY } from "./xrayCopy";
import { ownershipRows, teamCount, unheldPlayers } from "./xrayModel";
import styles from "./XrayPage.module.css";

const TABS = ["ownership", "favourites", "niche", "forecast"] as const;
type Tab = (typeof TABS)[number];

function tabIn(value: string | null): Tab {
  return (TABS as readonly (string | null)[]).includes(value) ? (value as Tab) : "ownership";
}

export function XrayPage({ dependencies }: { dependencies?: XrayDependencies } = {}) {
  const { messages } = useLanguage();
  // A league without the page has nothing at this address.
  if (!hasXray(useLeagueId())) return <EmptyState page title={messages.shell.notFound} />;
  return <XrayView dependencies={dependencies} />;
}

function XrayView({ dependencies }: { dependencies?: XrayDependencies }) {
  const { language, messages } = useLanguage();
  const copy = XRAY_COPY[language];
  const viewer = useLeagueIdentity(useLeagueId()).member?.entryId ?? null;
  const [search, setSearch] = useSearchParams();
  const tab = tabIn(search.get("tab"));
  const [asked, setAsked] = useState<number | null>(null);
  const data = useXrayWeek(asked, dependencies, tab !== "forecast");
  const { week, latest } = data;

  const chooseTab = (next: Tab) => {
    const params = new URLSearchParams(search);
    if (next === "ownership") params.delete("tab");
    else params.set("tab", next);
    setSearch(params, { replace: true });
  };

  const rows =
    data.status === "ready"
      ? ownershipRows({
          members: data.members,
          squads: data.squads,
          previous: data.previous,
          players: data.players,
          viewer,
          weekPoints: data.weekPoints,
          figures: data.figures,
        })
      : [];
  const total = teamCount(data.members, data.squads);

  return (
    <div className={styles.page}>
      <header className={styles.header} data-zone="xray-header">
        <h1 className={styles.title}>{copy.title}</h1>
        {week !== null && latest !== null && tab !== "forecast" ? (
          <div className={styles.weeks}>
            <button
              type="button"
              className={styles.step}
              aria-label={copy.previousWeek}
              disabled={week <= 1}
              onClick={() => setAsked(week - 1)}
            >
              <DisclosureIcon className={styles.back} />
            </button>
            <span className={`${styles.week} num`} aria-live="polite">
              {messages.common.gameweekShort(week)}
            </span>
            <button
              type="button"
              className={styles.step}
              aria-label={copy.nextWeek}
              disabled={week >= latest}
              onClick={() => setAsked(week + 1)}
            >
              <DisclosureIcon />
            </button>
          </div>
        ) : null}
      </header>

      <FixtureChoice<Tab>
        legend={copy.tabsLegend}
        name="xray-tab"
        options={TABS.map((value) => ({ value, label: copy[value] }))}
        value={tab}
        onChange={chooseTab}
        zone="xray-tabs"
      />

      {tab === "forecast" ? (
        <ForecastTab viewer={viewer} dependencies={dependencies} />
      ) : data.status === "loading" ? (
        <EmptyState title={messages.common.loading} />
      ) : data.status === "unreadable" ? (
        <EmptyState title={copy.unreadable}>
          <button type="button" onClick={data.retry}>
            {messages.leagueMembers.retryPublishedRead}
          </button>
        </EmptyState>
      ) : data.status === "unavailable" || week === null ? (
        <EmptyState title={copy.unreadable} />
      ) : tab === "ownership" ? (
        <OwnershipTab rows={rows} total={total} week={week} codes={data.clubCodes} />
      ) : tab === "favourites" ? (
        <FavouritesTab
          rows={rows}
          total={total}
          rules={data.rules}
          codes={data.clubCodes}
          unheld={unheldPlayers(data.players, data.squads, data.figures)}
        />
      ) : (
        <NicheTab
          rows={rows}
          total={total}
          members={data.members}
          squads={data.squads}
          viewer={viewer}
          codes={data.clubCodes}
        />
      )}
    </div>
  );
}
