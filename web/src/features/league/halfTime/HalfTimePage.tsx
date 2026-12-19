/**
 * The half-time report's own page, reached only by the address the league is given. With no
 * team in the address it asks whose half to open, over the league's awards; with one it is
 * that member's posters, and anybody may open anybody's.
 */

import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, useParams } from "react-router";

import { recordUsage } from "../../../data/usage";
import { EmptyState } from "../../../design/components/EmptyState";
import { useLanguage } from "../../../i18n/context";
import { signedPoints } from "../../../lib/format";
import { HALF_TIME_ADDRESS, halfTimeAddress } from "../../../lib/leagueAddresses";
import { LeagueDataMissing } from "../dataErrors";
import { useLeagueIdentity } from "../identity/useLeagueIdentity";
import { LEAGUE_READ } from "../queries";
import { HALF_TIME_COPY, type HalfTimeCopy } from "./copy";
import { HalfTimePosters } from "./HalfTimePosters";
import { PosterFigure } from "./PosterFigure";
import { loadHalfTimeReport, type AwardName, type HalfTimeHolder } from "./report";
import type { HalfTimeReport } from "./report";
import styles from "./HalfTime.module.css";

export function HalfTimePage() {
  useEffect(() => recordUsage({ step: "tool" }), []);
  const { language, messages } = useLanguage();
  const copy = HALF_TIME_COPY[language];
  const { entryId } = useParams();
  const query = useQuery({
    queryKey: ["half-time"],
    queryFn: ({ signal }) => loadHalfTimeReport({ signal }),
    ...LEAGUE_READ,
  });
  if (query.isPending) return <EmptyState title={messages.common.loading} />;
  if (query.isError) {
    const missing = query.error instanceof LeagueDataMissing;
    return (
      <EmptyState page title={missing ? copy.none : copy.unreadable}>
        {missing ? null : (
          <button type="button" onClick={() => void query.refetch()}>
            {copy.again}
          </button>
        )}
      </EmptyState>
    );
  }
  const report = query.data;
  if (entryId === undefined) return <HalfTimeLeague report={report} />;
  const member = report.members.find((one) => String(one.entry_id) === entryId);
  return member ? (
    <HalfTimePosters key={member.entry_id} member={member} report={report} />
  ) : (
    <EmptyState page title={copy.unknown}>
      <Link to={HALF_TIME_ADDRESS}>{copy.another}</Link>
    </EmptyState>
  );
}

function HalfTimeLeague({ report }: { report: HalfTimeReport }) {
  const { language, locale } = useLanguage();
  const copy = HALF_TIME_COPY[language];
  const own = useLeagueIdentity(report.league_id).member?.entryId;
  const mine = report.members.find((member) => member.entry_id === own);
  const teams = new Map(report.members.map((member) => [member.entry_id, member.team_name]));
  return (
    <div className={styles.league}>
      <section className={styles.names} aria-labelledby="half-time-title">
        <h1 className={styles.question} id="half-time-title">
          {copy.whose}
        </h1>
        {mine ? (
          <Link className={styles.mine} to={halfTimeAddress(mine.entry_id)}>
            {copy.mine}
          </Link>
        ) : null}
        <ol>
          {report.members.map((member) => (
            <li key={member.entry_id}>
              <Link to={halfTimeAddress(member.entry_id)}>
                <span className="num">{copy.place(member.place)}</span>
                <span>
                  <b>{member.team_name}</b>
                  {member.manager_name}
                </span>
              </Link>
            </li>
          ))}
        </ol>
      </section>
      <section className={styles.awards} id="awards" aria-labelledby="awards-title">
        <PosterFigure pose="cheer" />
        <h2 className={styles.awardsTitle} id="awards-title">
          {copy.awards}
        </h2>
        <dl>
          {report.awards.map(({ award, holders }) => {
            // Those who share an award share its figure; its week or transfer is theirs alone.
            const won = holders.map((holder) => wonWith(award, holder, copy, locale));
            const [figure, unit] = won[0]!;
            const alone = won.every(([, other]) => other === unit);
            return (
              <div key={award}>
                <dt>{copy.award[award]}</dt>
                <dd>
                  <b>{holders.map((holder) => teams.get(holder.entry_id)).join(", ")}</b>
                  <span>
                    <strong>{figure}</strong>
                    {alone ? unit : null}
                  </span>
                </dd>
              </div>
            );
          })}
        </dl>
      </section>
    </div>
  );
}

/** What an award was won with: the figure, and the week, the places or the transfer of it. */
function wonWith(
  award: AwardName,
  holder: HalfTimeHolder,
  copy: HalfTimeCopy,
  locale: string,
): [figure: string, unit: string] {
  const { points = 0, gameweek = 0, from = 0, to = 0, sold, bought } = holder;
  if (award === "climb" || award === "fall") return [`${from} > ${to}`, copy.places];
  if (award === "week") return [String(points), copy.week(gameweek)];
  if (award === "best_transfer" || award === "worst_transfer")
    return [signedPoints(points, 0, locale), `${sold} > ${bought}`];
  return [String(points), copy.points];
}
