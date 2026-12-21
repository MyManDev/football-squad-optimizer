import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router";

import { useLanguage } from "../../../i18n/context";
import { crossfade } from "../../../design/viewTransition";
import {
  entryAddress,
  FIND_YOURSELF,
  leagueIdInAddress,
  legacyLeagueAddress,
  membersAddress,
  PICK_HERE,
} from "../../../lib/leagueAddresses";
import { idIn } from "./fplId";
import { FplIdHelp } from "../components/FplIdHelp";
import { LeagueDataMissing, lookupPublishedLeague } from "../data";
import type { PublishedLeague } from "../directory";
import type { LeagueRefusal } from "../forwarded/reads";
import { useLeagueIdentity } from "../identity/useLeagueIdentity";
import styles from "./LeagueEntryPage.module.css";

type State =
  | "idle"
  | "invalid"
  | "loading"
  | "unsupported"
  | "missing"
  | "failed"
  | "headToHead"
  | "unknownLeague"
  | "cannotOpen";

/** FPL's league of Turkey's players, linked beside the two modes and entered as any league is. */
const TURKEY = 239;

const REFUSAL_STATE: Record<LeagueRefusal, State> = {
  head_to_head: "headToHead",
  unknown: "unknownLeague",
  unavailable: "cannotOpen",
};

/** A positive whole number as the field holds it, or null. */

/**
 * The league number, the first of the two steps in front of every league page. Any league
 * opens its members list, where the second step asks who the visitor is and then opens
 * their own page: a connected league from the published tree, one the site does not
 * publish from the FPL forwarder, read by the league gate there (#983 step 4). Team mode
 * opens one team's page on its own.
 *
 * `inPlace`: the gate rendered this form at a league address. The league given then opens
 * the page the address named under that league (an address from before the number is
 * rewritten with it), or the members list where the address named another league.
 *
 * `unopened`: the gate read the league in the address from the forwarder and it did not
 * open. The form says why, offers the leagues the site lists (`listed`) when the forwarder
 * could not answer, and `onRetry` reads it again.
 */
export function LeagueEntryPage({
  inPlace = false,
  unpublishedLeagueId = null,
  unopened = null,
  listed = [],
  onRetry,
}: {
  inPlace?: boolean;
  unpublishedLeagueId?: number | null;
  unopened?: { leagueId: number; refusal: LeagueRefusal } | null;
  listed?: readonly PublishedLeague[];
  onRetry?: () => void;
}) {
  const { messages } = useLanguage();
  const copy = messages.leagueEntry;
  const [mode, setMode] = useState<"league" | "entry">("league");
  const navigate = useNavigate();
  const location = useLocation();
  const { leagueId: remembered, chooseLeague } = useLeagueIdentity();
  const initialLeague = unopened?.leagueId ?? unpublishedLeagueId ?? remembered;
  const [value, setValue] = useState(initialLeague === null ? "" : String(initialLeague));
  const [state, setState] = useState<State>(
    unopened !== null
      ? REFUSAL_STATE[unopened.refusal]
      : unpublishedLeagueId === null
        ? "idle"
        : "unsupported",
  );
  // The number the last lookup asked for, named in the answer about it.
  const [asked, setAsked] = useState(unopened?.leagueId ?? unpublishedLeagueId ?? 0);
  const [entry, setEntry] = useState("");
  const [entryInvalid, setEntryInvalid] = useState(false);
  const active = useRef(true);
  const arrived = useRef<(() => void) | null>(null);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      arrived.current?.();
    };
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (state === "loading") return;
    const leagueId = idIn(value);
    if (leagueId === null) {
      setState("invalid");
      return;
    }
    setState("loading");
    setAsked(leagueId);
    try {
      const result = await lookupPublishedLeague(leagueId);
      if (!active.current) return;
      const connected = result.status === "connected";
      if (
        !connected &&
        onRetry !== undefined &&
        leagueIdInAddress(location.pathname) === leagueId
      ) {
        // The league this address names, asked for again: the gate reads it once more.
        setState(unopened === null ? "idle" : REFUSAL_STATE[unopened.refusal]);
        onRetry();
        return;
      }
      // Published or not, the league takes the same two steps: its members list, where the
      // gate asks who the visitor is. One the site does not publish is read there from the
      // forwarder, and the gate says so in place if it cannot be opened.
      const arrival = new Promise<void>((resolve) => {
        arrived.current = resolve;
      });
      crossfade(
        () => {
          const here = inPlace ? legacyLeagueAddress(location.pathname, leagueId) : null;
          if (here !== null) {
            // An address from before the number, rewritten with it: the member step is asked
            // there, and its state puts focus on the picker as on the other path. The
            // gate at the new address chooses the league it names, as it does for any league
            // reached by its address. Choosing it here first would let the gate rewrite the
            // old address on its own before this navigation lands, without the step state.
            navigate(`${here}${location.search}${location.hash}`, {
              replace: true,
              state: PICK_HERE,
            });
            return;
          }
          // A league from the forwarder is chosen by its gate once FPL answers for it, so a
          // number FPL does not have is never remembered.
          if (connected) chooseLeague(leagueId);
          navigate(membersAddress(leagueId), { replace: inPlace, state: FIND_YOURSELF });
        },
        () => arrival,
      );
    } catch (error) {
      if (active.current) setState(error instanceof LeagueDataMissing ? "missing" : "failed");
    }
  }

  function submitEntry(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const entryId = idIn(entry, "entry");
    if (entryId === null) {
      setEntryInvalid(true);
      return;
    }
    crossfade(() => navigate(entryAddress(entryId)));
  }

  const status =
    state === "idle"
      ? ""
      : state === "unsupported"
        ? copy.unsupported(asked)
        : state === "headToHead"
          ? copy.headToHead(asked)
          : state === "unknownLeague"
            ? copy.unknownLeague(asked)
            : state === "cannotOpen"
              ? copy.cannotOpen(asked)
              : copy[state];
  const others = listed.filter((league) => league.leagueId !== asked);

  return (
    <div className={styles.page} data-no-match-scene="">
      <h1 className={styles.title}>{mode === "league" ? copy.title : copy.entryTitle}</h1>
      <div className={styles.modeSwitch}>
        <button type="button" aria-pressed={mode === "league"} onClick={() => setMode("league")}>
          {copy.leagueMode}
        </button>
        <button type="button" aria-pressed={mode === "entry"} onClick={() => setMode("entry")}>
          {copy.entryMode}
        </button>
        {!inPlace && unopened === null ? (
          <Link to={membersAddress(TURKEY)} state={FIND_YOURSELF}>
            {copy.turkey}
          </Link>
        ) : null}
      </div>
      {mode === "league" ? (
        <form
          onSubmit={submit}
          className={styles.form}
          aria-busy={state === "loading"}
          data-zone="entry-form"
        >
          <label htmlFor="league-id">{copy.label}</label>
          <p id="league-entry-hint" className={styles.hint}>
            {copy.hint}
          </p>
          <input
            id="league-id"
            name="leagueId"
            inputMode="numeric"
            enterKeyHint="go"
            autoComplete="off"
            value={value}
            onChange={(event) => {
              setValue(event.target.value);
              setState("idle");
            }}
            disabled={state === "loading"}
            aria-invalid={state === "invalid"}
            aria-describedby="league-entry-hint league-entry-status"
          />
          {/* Where the number is found, folded right under the field that asks for it, so a
              visitor who does not know it looks no further than the field. */}
          <FplIdHelp />
          <button type="submit" disabled={state === "loading"}>
            {copy.submit}
          </button>
          <p id="league-entry-status" className={styles.status} role="status">
            {status}
          </p>
          {/* A forwarder that could not answer: the same league again, or a listed one. */}
          {state === "cannotOpen" && onRetry !== undefined ? (
            <button type="button" className={styles.secondary} onClick={onRetry}>
              {copy.retry}
            </button>
          ) : null}
          {state === "cannotOpen" && others.length > 0 ? (
            <nav
              aria-labelledby="league-entry-listed"
              className={styles.listed}
              data-zone="league-list"
            >
              <h2 id="league-entry-listed" className={styles.listedTitle}>
                {copy.listedLeagues}
              </h2>
              <ul>
                {others.map((league) => (
                  <li key={league.leagueId}>
                    <Link to={membersAddress(league.leagueId)}>{league.leagueName}</Link>
                  </li>
                ))}
              </ul>
            </nav>
          ) : null}
        </form>
      ) : (
        <form onSubmit={submitEntry} className={styles.form} data-zone="entry-form">
          <label htmlFor="entry-id">{copy.entryLabel}</label>
          <input
            id="entry-id"
            name="entryId"
            inputMode="numeric"
            enterKeyHint="go"
            autoComplete="off"
            value={entry}
            onChange={(event) => {
              setEntry(event.target.value);
              setEntryInvalid(false);
            }}
            aria-invalid={entryInvalid}
            aria-describedby="entry-id-status"
          />
          <button type="submit">{copy.entrySubmit}</button>
          <p id="entry-id-status" className={styles.status} aria-live="polite">
            {entryInvalid ? copy.entryInvalid : ""}
          </p>
        </form>
      )}
    </div>
  );
}
