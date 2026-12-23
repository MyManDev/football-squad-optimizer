import { useNavigate } from "react-router";

import { useLanguage } from "../../i18n/context";
import { memberReminderAddress } from "../../lib/leagueAddresses";
import type { ReminderBrowser, ReminderTarget } from "./deadlineReminder";
import styles from "./ReminderSwitch.module.css";
import { useDeadlineReminder, useSquadNews, type ReminderState } from "./useDeadlineReminder";

/**
 * The reminder's switch (ADR 0013). Off to on starts the browser's permission question and
 * opens the page that shows how notifications are received; on to off drops the reminder in
 * place. Where the browser cannot hold a reminder, or has refused, the switch stays off and
 * opens the same page, which says what to do. In the sidebar it is a row of its own under the
 * member's name, and on the page itself it stands in the text (`inline`). Both show the word
 * beside the track: "Hatırlatma" while off, "Hatırlatma açık" once on, so a member who turned
 * it on sees that it is on without reading the track.
 */
export function ReminderSwitch({
  target,
  browser,
  inline = false,
}: {
  target: ReminderTarget | null;
  browser?: ReminderBrowser;
  inline?: boolean;
}) {
  const { messages } = useLanguage();
  const navigate = useNavigate();
  const { state, enable, disable } = useDeadlineReminder(target, browser);
  if (target === null || state === "unknown") return null;
  const on = state === "on";
  const busy = state === "busy";
  const open = () => navigate(memberReminderAddress(target.leagueId, target.entryId));
  const flip = () => {
    if (busy) return;
    if (on) {
      disable();
      return;
    }
    if (state === "off") enable();
    if (!inline) open();
  };
  const word = wordFor(state, messages.reminder);
  return (
    <button
      type="button"
      role="switch"
      className={inline ? styles.inlineSwitch : styles.sidebarSwitch}
      aria-checked={on}
      aria-busy={busy || undefined}
      disabled={busy}
      onClick={flip}
      data-reminder={state}
    >
      {inline ? null : <span className={styles.word}>{word}</span>}
      <span className={styles.track} aria-hidden="true">
        <span className={styles.knob} />
      </span>
      {inline ? <span className={styles.word}>{word}</span> : null}
    </button>
  );
}

function wordFor(state: ReminderState, copy: { label: string; on: string }): string {
  return state === "on" ? copy.on : copy.label;
}

/**
 * The squad news switch, on the reminder's page under the reminder's own: drawn only while the
 * reminder is on, and in the same form as its inline switch.
 */
export function SquadNewsSwitch({
  target,
  browser,
  describedBy,
}: {
  target: ReminderTarget | null;
  browser?: ReminderBrowser;
  /** The id of the sentence that says what the switch does, read with it. */
  describedBy?: string;
}) {
  const { messages } = useLanguage();
  const { state, toggle } = useSquadNews(target, browser);
  if (state === "hidden") return null;
  const busy = state === "busy";
  return (
    <button
      type="button"
      role="switch"
      className={styles.inlineSwitch}
      aria-checked={state === "on"}
      aria-busy={busy || undefined}
      aria-describedby={describedBy}
      disabled={busy}
      onClick={toggle}
      data-squad-news={state}
    >
      <span className={styles.track} aria-hidden="true">
        <span className={styles.knob} />
      </span>
      <span className={styles.word}>{messages.reminder.newsLabel}</span>
    </button>
  );
}
