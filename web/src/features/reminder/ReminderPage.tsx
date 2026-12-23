import { useId } from "react";
import { Link, useParams } from "react-router";

import { EmptyState } from "../../design/components/EmptyState";
import { useLanguage } from "../../i18n/context";
import { memberAddress } from "../../lib/leagueAddresses";
import type { ReminderBrowser, ReminderTarget } from "./deadlineReminder";
import { HomeScreenPicture, NotificationPicture, PermissionPicture } from "./ReminderIllustrations";
import styles from "./ReminderPage.module.css";
import { ReminderSwitch, SquadNewsSwitch } from "./ReminderSwitch";
import { useDeadlineReminder, useSquadNews } from "./useDeadlineReminder";

/**
 * How notifications are received (ADR 0013): the switch, where it stands, and three steps with
 * their pictures: allow the browser's question, on an iPhone add the site to the home screen
 * first, and what arrives three hours before the deadline. The owner asked for this page to
 * explain simply, with pictures, so it is the one page that does. `claimed` is the team the
 * visitor has said is theirs in the address's league: the squad news follows that squad, so it
 * is offered on that member's page only.
 */
export function ReminderPage({
  browser,
  claimed = null,
}: {
  browser?: ReminderBrowser;
  claimed?: number | null;
}) {
  const { messages, language } = useLanguage();
  const { leagueId: leagueParam, entryId: entryParam } = useParams();
  const leagueId = Number(leagueParam);
  const entryId = Number(entryParam);
  const valid =
    /^\d+$/.test(leagueParam ?? "") &&
    /^[1-9]\d*$/.test(entryParam ?? "") &&
    Number.isSafeInteger(entryId);
  if (!valid) return <EmptyState page title={messages.leagueMembers.invalidEntry} />;
  return (
    <ReminderPageView
      target={{ leagueId, entryId, language }}
      browser={browser}
      own={claimed === entryId}
    />
  );
}

export function ReminderPageView({
  target,
  browser,
  own,
}: {
  target: ReminderTarget;
  browser?: ReminderBrowser;
  own: boolean;
}) {
  const { messages } = useLanguage();
  const copy = messages.reminder;
  const { state } = useDeadlineReminder(target, browser);
  const { state: squadNews } = useSquadNews(target, browser);
  // Another member's page, a shared link say, offers no news of that member's squad.
  const news = own ? squadNews : "hidden";
  const newsWords = useId();
  const status =
    state === "on"
      ? copy.statusOn
      : state === "unsupported"
        ? copy.statusUnsupported
        : state === "denied"
          ? copy.statusDenied
          : copy.statusOff;
  return (
    <div className={styles.page}>
      <header data-zone="reminder-header">
        <Link to={memberAddress(target.leagueId, target.entryId)}>{copy.back}</Link>
        <h1>{copy.title}</h1>
      </header>
      <section
        className={styles.control}
        aria-labelledby="reminder-switch-title"
        data-zone="reminder-switch"
      >
        <h2 id="reminder-switch-title" className="visually-hidden">
          {copy.label}
        </h2>
        <ReminderSwitch target={target} browser={browser} inline />
        <p className={styles.status} role="status" data-reminder-status={state}>
          {status}
        </p>
        {news === "hidden" ? null : (
          <div className={styles.news}>
            <SquadNewsSwitch target={target} browser={browser} describedBy={newsWords} />
            <p id={newsWords} className={styles.status} data-squad-news-status={news}>
              {news === "on" ? copy.newsOn : copy.newsOff}
            </p>
          </div>
        )}
      </section>
      <ol className={styles.steps} data-zone="reminder-steps">
        <li className={styles.step}>
          <PermissionPicture allow={copy.allowWord} />
          <div>
            <h2>{copy.step1Title}</h2>
            <p>{copy.step1}</p>
          </div>
        </li>
        <li className={styles.step}>
          <HomeScreenPicture add={copy.addWord} />
          <div>
            <h2>{copy.step2Title}</h2>
            <p>{copy.step2}</p>
          </div>
        </li>
        <li className={styles.step}>
          <NotificationPicture title={copy.sampleTitle} body={copy.sampleBody} />
          <div>
            <h2>{copy.step3Title}</h2>
            <p>{news === "hidden" ? copy.step3 : copy.step3WithNews}</p>
          </div>
        </li>
        {news === "hidden" ? null : (
          <li className={styles.step}>
            <NotificationPicture title={copy.newsSampleTitle} body={copy.newsSampleBody} />
            <div>
              <h2>{copy.newsExampleTitle}</h2>
              <p>{copy.newsExample}</p>
            </div>
          </li>
        )}
      </ol>
    </div>
  );
}
