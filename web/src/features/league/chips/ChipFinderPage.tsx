/**
 * The chip calendar's own address: one question and one field. Whoever types an FPL team
 * number, or pastes the team's link from the game, gets that team's calendar, with no league.
 */

import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";

import { crossfade } from "../../../design/viewTransition";
import { useLanguage } from "../../../i18n/context";
import { memberToolAddress } from "../../../lib/leagueAddresses";
import { FplIdHelp } from "../components/FplIdHelp";
import { useLeagueIdentity } from "../identity/useLeagueIdentity";
import { idIn } from "../components/fplId";
import { CHIP_CALENDAR_COPY } from "./chipCalendarCopy";
import styles from "./ChipFinderPage.module.css";

export function ChipFinderPage() {
  const { language, messages } = useLanguage();
  const copy = CHIP_CALENDAR_COPY[language];
  const navigate = useNavigate();
  const own = useLeagueIdentity().member;
  const [value, setValue] = useState(own === null ? "" : String(own.entryId));
  const [invalid, setInvalid] = useState(false);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const entryId = idIn(value, "entry");
    if (entryId === null) {
      setInvalid(true);
      return;
    }
    crossfade(() => navigate(memberToolAddress(0, entryId, "chips")));
  }

  return (
    <div className={styles.page}>
      <h1 className={styles.title}>{copy.question}</h1>
      <form className={styles.form} onSubmit={submit} data-zone="entry-form">
        <label className="visually-hidden" htmlFor="chip-entry-id">
          {copy.number}
        </label>
        <input
          id="chip-entry-id"
          name="entryId"
          inputMode="numeric"
          enterKeyHint="go"
          autoComplete="off"
          placeholder={copy.number}
          value={value}
          onChange={(event) => {
            setValue(event.target.value);
            setInvalid(false);
          }}
          aria-invalid={invalid}
          aria-describedby="chip-entry-id-status"
        />
        <button type="submit">{copy.show}</button>
      </form>
      <p id="chip-entry-id-status" className={styles.status} role="status">
        {invalid ? messages.leagueEntry.entryInvalid : ""}
      </p>
      <FplIdHelp kind="entry" />
    </div>
  );
}
