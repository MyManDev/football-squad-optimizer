import { useState, type FormEvent } from "react";

import {
  clubCountKey,
  isHitBudget,
  isPlanWeek,
  type PlanWeekNumber,
} from "../advice/decisionPreferences";
import { foldedName } from "../pages/memberSearch";

import { ruleLabel, type LLMOptCopy } from "./copy";
import { ruleIdentity, type DraftChanges, type RuleMark } from "./planChanges";
import {
  CONSTRAINT_KINDS,
  constraintKey,
  isPreferenceCost,
  isPlayerKind,
  MAX_CONSTRAINTS,
  needsThreeWeeks,
  type CatalogPlayer,
  type Constraint,
  type PlanDraft,
} from "./intent";
import styles from "./LLMOptPage.module.css";

type Strength = "hard" | "soft" | "comparison";

/** The small word beside a rule the model's last answer added, changed or removed. */
export function ChangeMark({ mark, copy }: { mark: RuleMark | "removed"; copy: LLMOptCopy }) {
  return <span className={styles.changeMark}>{copy.changes[mark]}</span>;
}

/** A rule the model's last answer removed, shown struck through where it was. */
export function RemovedRule({ label, copy }: { label: string; copy: LLMOptCopy }) {
  return (
    <li data-change="removed">
      <span>
        <del>{label}</del> <ChangeMark mark="removed" copy={copy} />
      </span>
    </li>
  );
}

export function RuleEditor({
  draft,
  players,
  copy,
  disabled,
  change,
  changes,
  priorities = false,
}: {
  priorities?: boolean;
  draft: PlanDraft;
  players: CatalogPlayer[];
  copy: LLMOptCopy;
  disabled: boolean;
  change: (draft: PlanDraft) => void;
  /** What the model's last answer changed, marked until the next edit or Compute. */
  changes?: DraftChanges | null;
}) {
  const [kind, setKind] = useState<Constraint["kind"]>("hold_transfers");
  const [strength, setStrength] = useState<Strength>("hard");
  const [playerId, setPlayerId] = useState("");
  const [playerSearch, setPlayerSearch] = useState("");
  const [club, setClub] = useState("");
  const [clubCount, setClubCount] = useState(1);
  const [clubScope, setClubScope] = useState<"squad" | "transfers_in">("squad");
  const [week, setWeek] = useState<PlanWeekNumber>();
  const [points, setPoints] = useState("4");
  const [cost, setCost] = useState("");
  const [priority, setPriority] = useState<Constraint["priority"]>();
  const [both, setBoth] = useState(false);
  const availablePlayers = kind === "keep_player" ? players.filter(({ held }) => held) : players;
  const player = availablePlayers.find(({ id }) => String(id) === playerId);
  // The typed text finds a player by name or club, without case or accents.
  const playersFound = (typed: string) => {
    const sought = foldedName(typed);
    return sought === ""
      ? availablePlayers
      : availablePlayers.filter(({ name, team }) => foldedName(`${name} ${team}`).includes(sought));
  };
  const listedPlayers = playersFound(playerSearch);
  const clubs = [...new Set(players.map(({ team }) => team).filter(Boolean))].sort();
  const selectedClub = clubs.find((name) => name === club);
  const listFull = draft.hard.length + draft.soft.length >= MAX_CONSTRAINTS;
  const selectedWeek = week ?? (kind === "buy_player" ? 1 : undefined);
  const hitBudget = points.trim() ? Number(points) : null;
  const costInput = cost.trim();
  const maxCost = /^\d+(?:[.,]\d)?$/.test(costInput)
    ? Math.round(Number(costInput.replace(",", ".")) * 10)
    : null;
  const invalidCost = strength === "soft" && costInput !== "" && !isPreferenceCost(maxCost);

  function apply(next: PlanDraft) {
    change(needsThreeWeeks(next) ? { ...next, window: 3 } : next);
  }

  function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (disabled || invalidCost || (strength !== "comparison" && listFull)) return;
    let rule: Constraint;
    const timing = selectedWeek === undefined ? {} : { week: selectedWeek };
    if (kind === "hit_budget") {
      if (!isHitBudget(hitBudget)) return;
      rule = { kind, points: hitBudget };
    } else if (isPlayerKind(kind)) {
      if (!player) return;
      rule =
        kind === "buy_player"
          ? { kind, player_id: player.id, week: selectedWeek ?? 1 }
          : { kind, player_id: player.id, ...timing };
    } else if (kind === "club_count") {
      if (!selectedClub) return;
      rule = {
        kind,
        club: selectedClub,
        count: clubCount,
        ...(clubScope === "transfers_in" ? { scope: clubScope } : {}),
        ...timing,
      };
    } else {
      rule = { kind, ...timing };
    }
    if (strength === "soft" && isPreferenceCost(maxCost)) {
      rule = { ...rule, max_cost_tenths: maxCost };
      setCost("");
    }
    if (priorities && strength === "soft" && priority !== undefined) rule = { ...rule, priority };
    if (strength === "comparison") {
      apply({
        ...draft,
        comparison: both && kind === "include_player" ? { ...rule, both: true } : rule,
      });
    } else {
      const key = constraintKey(rule);
      const replaces = (row: Constraint, inGroup: Strength) =>
        constraintKey(row) === key ||
        (strength === inGroup &&
          ((row.kind === "club_count" &&
            rule.kind === "club_count" &&
            row.week === rule.week &&
            clubCountKey(row) === clubCountKey(rule)) ||
            (row.kind === "hit_budget" && rule.kind === "hit_budget")));
      const hard = draft.hard.filter((row) => !replaces(row, "hard"));
      const soft = draft.soft.filter((row) => !replaces(row, "soft"));
      (strength === "hard" ? hard : soft).push(rule);
      apply({ ...draft, hard, soft });
    }
  }

  const label = (rule: Constraint) => {
    const description = ruleLabel(rule, players, copy);
    return rule.max_cost_tenths === undefined
      ? description
      : `${description} · ${copy.preferenceLimitLabel(rule.max_cost_tenths)}`;
  };

  const columns = [
    { strength: "hard", rules: draft.hard },
    { strength: "soft", rules: draft.soft },
    { strength: "comparison", rules: draft.comparison ? [draft.comparison] : [] },
  ] as const;

  return (
    <>
      <div className={styles.rules} data-zone="llmopt-rule-list">
        {columns.map(({ strength, rules }) => {
          const removed = (changes?.removed ?? []).flatMap((item) =>
            item.group === strength && "rule" in item ? [item.rule] : [],
          );
          return (
            <section key={strength} className={styles.ruleGroup}>
              <h3>{copy[strength]}</h3>
              {rules.length || removed.length ? (
                <ul>
                  {rules.map((rule, index) => {
                    const mark = changes?.marks.get(ruleIdentity(strength, rule));
                    return (
                      <li key={constraintKey(rule)} data-change={mark}>
                        <span>
                          {label(rule)}
                          {"both" in rule && rule.both ? ` · ${copy.both}` : ""}
                          {mark && (
                            <>
                              {" "}
                              <ChangeMark mark={mark} copy={copy} />
                            </>
                          )}
                        </span>
                        {priorities && strength === "soft" && (
                          <label>
                            {copy.priority}
                            <select
                              aria-label={`${copy.priority} · ${label(rule)}`}
                              value={rule.priority ?? ""}
                              disabled={disabled}
                              onChange={(event) =>
                                change({
                                  ...draft,
                                  soft: draft.soft.map((item, i) =>
                                    i === index
                                      ? {
                                          ...item,
                                          priority: event.target.value
                                            ? (Number(event.target.value) as Constraint["priority"])
                                            : undefined,
                                        }
                                      : item,
                                  ),
                                })
                              }
                            >
                              <option value="">{copy.noPriority}</option>
                              {([1, 2, 3] as const).map((level) => (
                                <option key={level} value={level}>
                                  {copy.priorityLevels[level]}
                                </option>
                              ))}
                            </select>
                          </label>
                        )}
                        <button
                          type="button"
                          className={styles.remove}
                          aria-label={`${copy.remove} · ${label(rule)}`}
                          disabled={disabled}
                          onClick={() => {
                            if (strength === "comparison")
                              change({ ...draft, comparison: undefined });
                            else
                              change({ ...draft, [strength]: rules.filter((_, i) => i !== index) });
                          }}
                        >
                          ×
                        </button>
                      </li>
                    );
                  })}
                  {removed.map((rule) => (
                    <RemovedRule
                      key={`removed:${constraintKey(rule)}`}
                      label={label(rule)}
                      copy={copy}
                    />
                  ))}
                </ul>
              ) : (
                <p className={styles.muted}>{copy.empty}</p>
              )}
            </section>
          );
        })}
      </div>
      {priorities && (draft.soft.length > 0 || draft.max_total_cost_tenths !== undefined) && (
        <div className={styles.editor}>
          <label>
            {copy.totalLimit}
            <input
              type="number"
              inputMode="decimal"
              min="0"
              max="100"
              step="0.1"
              disabled={disabled}
              value={
                draft.max_total_cost_tenths === undefined ? "" : draft.max_total_cost_tenths / 10
              }
              onChange={(event) => {
                const value = event.target.value;
                if (!value) change({ ...draft, max_total_cost_tenths: undefined });
                else if (/^\d+(?:\.\d)?$/.test(value)) {
                  const tenths = Math.round(Number(value) * 10);
                  if (isPreferenceCost(tenths)) change({ ...draft, max_total_cost_tenths: tenths });
                }
              }}
            />
          </label>
        </div>
      )}
      <form onSubmit={add} className={styles.editor} data-zone="llmopt-rules">
        <label>
          {copy.rule}
          <select
            value={kind}
            onChange={(event) => {
              setKind(event.target.value as Constraint["kind"]);
              setPlayerId("");
              setPlayerSearch("");
              setClub("");
              setBoth(false);
              setWeek(undefined);
            }}
          >
            {CONSTRAINT_KINDS.map((key) => (
              <option key={key} value={key}>
                {copy.rules[key]}
              </option>
            ))}
          </select>
        </label>
        {isPlayerKind(kind) && (
          <label>
            {copy.findPlayer}
            <input
              type="search"
              autoComplete="off"
              value={playerSearch}
              onChange={(event) => {
                // One player left is the one meant; a choice the text no longer finds is dropped.
                const typed = event.target.value;
                const found = playersFound(typed);
                setPlayerSearch(typed);
                if (found.length === 1) setPlayerId(String(found[0]!.id));
                else if (!found.some(({ id }) => String(id) === playerId)) setPlayerId("");
              }}
            />
          </label>
        )}
        {isPlayerKind(kind) && (
          <label>
            {copy.player}
            <select value={playerId} onChange={(event) => setPlayerId(event.target.value)}>
              <option value="">{copy.selectPlayer}</option>
              {listedPlayers.map(({ id, name, team }) => (
                <option key={id} value={id}>
                  {name}
                  {team ? ` · ${team}` : ""}
                </option>
              ))}
            </select>
          </label>
        )}
        {kind === "club_count" && (
          <>
            <label>
              {copy.club}
              <select value={club} onChange={(event) => setClub(event.target.value)}>
                <option value="">{copy.selectClub}</option>
                {clubs.map((club) => (
                  <option key={club}>{club}</option>
                ))}
              </select>
            </label>
            <label>
              {copy.clubCount}
              <select
                value={clubCount}
                onChange={(event) => setClubCount(Number(event.target.value))}
              >
                {[1, 2, 3].map((count) => (
                  <option key={count}>{count}</option>
                ))}
              </select>
            </label>
            <label>
              {copy.clubCountScope}
              <select
                value={clubScope}
                onChange={(event) =>
                  setClubScope(event.target.value === "transfers_in" ? "transfers_in" : "squad")
                }
              >
                <option value="squad">{copy.clubSquad}</option>
                <option value="transfers_in">{copy.clubTransfers}</option>
              </select>
            </label>
          </>
        )}
        {kind === "hit_budget" ? (
          <label>
            {copy.hitBudget}
            <input
              type="number"
              min={0}
              max={60}
              step={1}
              value={points}
              onChange={(event) => setPoints(event.target.value)}
            />
          </label>
        ) : (
          <label>
            {copy.ruleWeek}
            <select
              value={selectedWeek ?? ""}
              onChange={(event) => {
                const value = Number(event.target.value);
                setWeek(isPlanWeek(value) ? value : undefined);
              }}
            >
              {kind !== "buy_player" && (
                <option value="">{kind === "wildcard" ? copy.thisWeek : copy.everyWeek}</option>
              )}
              {([1, 2, 3] as const)
                .filter((week) => kind !== "wildcard" || week !== 1)
                .map((week) => (
                  <option key={week} value={week}>
                    {week === 1 ? copy.thisWeek : copy.relativeWeek(week)}
                  </option>
                ))}
            </select>
          </label>
        )}
        <label>
          {copy.strength}
          <select
            value={strength}
            onChange={(event) => setStrength(event.target.value as Strength)}
          >
            {columns.map(({ strength }) => (
              <option key={strength} value={strength}>
                {copy[strength]}
              </option>
            ))}
          </select>
        </label>
        {priorities && strength === "soft" && (
          <label>
            {copy.priority}
            <select
              value={priority ?? ""}
              onChange={(event) =>
                setPriority(
                  event.target.value
                    ? (Number(event.target.value) as Constraint["priority"])
                    : undefined,
                )
              }
            >
              <option value="">{copy.noPriority}</option>
              {([1, 2, 3] as const).map((level) => (
                <option key={level} value={level}>
                  {copy.priorityLevels[level]}
                </option>
              ))}
            </select>
          </label>
        )}
        {strength === "soft" && (
          <label>
            {copy.preferenceLimit}
            <input
              inputMode="decimal"
              value={cost}
              onChange={(event) => setCost(event.target.value)}
            />
          </label>
        )}
        {strength === "comparison" && kind === "include_player" && (
          <label className={styles.checkbox}>
            <input
              type="checkbox"
              checked={both}
              onChange={(event) => setBoth(event.target.checked)}
            />
            {copy.both}
          </label>
        )}
        <button
          className={styles.secondary}
          disabled={
            disabled ||
            invalidCost ||
            (strength !== "comparison" && listFull) ||
            (isPlayerKind(kind) && !player) ||
            (kind === "club_count" && !selectedClub) ||
            (kind === "hit_budget" && !isHitBudget(hitBudget))
          }
          type="submit"
        >
          {copy.add}
        </button>
      </form>
    </>
  );
}
