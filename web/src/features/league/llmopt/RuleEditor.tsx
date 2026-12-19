import {
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
  type MouseEvent,
  type Ref,
} from "react";

import {
  clubCountKey,
  isHitBudget,
  isPlanWeek,
  type PlanWeekNumber,
} from "../advice/decisionPreferences";
import { foldedName } from "../pages/memberSearch";

import { ruleLabel, type LLMOptCopy } from "./copy";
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
type Kind = Constraint["kind"];
type Rule = Constraint & { both?: boolean };

const STRENGTHS = ["hard", "soft", "comparison"] as const;
/** The rules a card adds at once, as a required rule: they need nothing more than their name. */
const PLAIN_KINDS: readonly Kind[] = ["hold_transfers", "no_hits", "save_chips", "wildcard"];

/** One chosen rule as its row shows it, and where it sits in the draft. */
interface Row {
  rule: Rule;
  strength: Strength;
  /** Its place in its strength's list. */
  index: number;
  key: string;
  /** Unique among the rows, and the same while the rule only changes strength. */
  id: string;
}

/** What a rule loses on leaving a strength, kept so that coming back to it restores it. */
interface Kept {
  soft?: Pick<Constraint, "max_cost_tenths" | "priority">;
  both?: boolean;
}

/** The rule without the fields only some strengths carry. */
function bare(rule: Rule): Constraint {
  const { max_cost_tenths: _cost, priority: _priority, both: _both, ...plain } = rule;
  return plain;
}

/** The rule for another week, or for every planned week when `week` is undefined. */
function inWeek(rule: Rule, week: PlanWeekNumber | undefined): Rule {
  const { week: _week, ...rest } = rule;
  return (week === undefined ? rest : { ...rest, week }) as Rule;
}

/** The weeks the week picker offers a rule of this kind. */
function weekChoices(kind: Kind, copy: LLMOptCopy, current?: PlanWeekNumber) {
  const weeks = ([1, 2, 3] as const)
    .filter((week) => kind !== "wildcard" || week !== 1 || current === 1)
    .map((week) => ({ week, label: week === 1 ? copy.thisWeek : copy.relativeWeek(week) }));
  // A purchase always has its week, and a Wildcard with none is played this week.
  return kind === "buy_player"
    ? weeks
    : [{ week: undefined, label: kind === "wildcard" ? copy.thisWeek : copy.everyWeek }, ...weeks];
}

function assignRef<T>(ref: Ref<T> | undefined, value: T | null) {
  if (typeof ref === "function") ref(value);
  else if (ref) ref.current = value;
}

const COMPLETE_LIMIT = /^\d+(?:[.,]\d)?$/;
const PARTIAL_LIMIT = /^\d*(?:[.,]\d?)?$/;
const limitText = (tenths: number | undefined) => (tenths === undefined ? "" : String(tenths / 10));
const limitTenths = (text: string) =>
  COMPLETE_LIMIT.test(text) ? Math.round(Number(text.replace(",", ".")) * 10) : null;

/** A preference's points limit, typed with a comma or a point and kept in tenths. */
function LimitField({
  value,
  label,
  name,
  change,
}: {
  value: number | undefined;
  label: string;
  name: string;
  change: (tenths: number | undefined) => void;
}) {
  const [typed, setTyped] = useState({ text: limitText(value), value });
  // A limit changed elsewhere, such as by a repair, shows as it now stands.
  if (typed.value !== value) setTyped({ text: limitText(value), value });
  const text = typed.text.trim();
  const tenths = limitTenths(text);
  const invalid = !PARTIAL_LIMIT.test(text) || (tenths !== null && !isPreferenceCost(tenths));
  return (
    <label>
      {label}
      <input
        inputMode="decimal"
        autoComplete="off"
        aria-label={name}
        aria-invalid={invalid || undefined}
        value={typed.text}
        onChange={(event) => {
          const typedText = event.target.value;
          const next = limitTenths(typedText.trim());
          if (typedText.trim() === "") {
            setTyped({ text: typedText, value: undefined });
            if (value !== undefined) change(undefined);
          } else if (isPreferenceCost(next)) {
            setTyped({ text: typedText, value: next });
            if (next !== value) change(next);
          } else setTyped({ text: typedText, value });
        }}
        onBlur={() => {
          // Text that is no limit, or only the start of one, goes back to the kept limit.
          if (text === "" ? value !== undefined : tenths !== value)
            setTyped({ text: limitText(value), value });
        }}
      />
    </label>
  );
}

export function RuleEditor({
  draft,
  players,
  copy,
  disabled,
  change,
  firstRuleRef,
  priorities = false,
}: {
  priorities?: boolean;
  draft: PlanDraft;
  players: CatalogPlayer[];
  copy: LLMOptCopy;
  disabled: boolean;
  change: (draft: PlanDraft) => void;
  /** The first ready rule, where the page sends the keyboard after Revise. */
  firstRuleRef?: Ref<HTMLButtonElement>;
}) {
  const id = useId();
  const [open, setOpen] = useState<Kind | null>(null);
  const [playerId, setPlayerId] = useState("");
  const [playerSearch, setPlayerSearch] = useState("");
  const [club, setClub] = useState("");
  const [clubCount, setClubCount] = useState(1);
  const [clubScope, setClubScope] = useState<"squad" | "transfers_in">("squad");
  const [week, setWeek] = useState<PlanWeekNumber>();
  const [points, setPoints] = useState("4");
  // The order the rows stood in at the last edit here: a rule keeps its place in the list
  // while it changes strength or week, and a new one joins at the end.
  const [order, setOrder] = useState<readonly string[]>([]);
  const kept = useRef(new Map<string, Kept>());
  const cards = useRef(new Map<Kind, HTMLButtonElement>());
  const controls = useRef(new Map<string, HTMLElement>());
  const panel = useRef<HTMLDivElement>(null);
  // The control the keyboard goes to once the edit is drawn: a control the edit removed
  // would otherwise leave it at the top of the page.
  const focusNext = useRef<(() => HTMLElement | null | undefined) | null>(null);

  useEffect(() => {
    const target = focusNext.current;
    if (!target) return;
    focusNext.current = null;
    target()?.focus();
  });

  const availablePlayers = open === "keep_player" ? players.filter(({ held }) => held) : players;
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
  const selectedWeek = week ?? (open === "buy_player" ? 1 : undefined);
  const hitBudget = points.trim() ? Number(points) : null;
  const planWindow = draft.window ?? (needsThreeWeeks(draft) ? 3 : 1);

  // Required and preferred rules never share a key; the compared rule can, in a draft saved
  // before, and its row then has an id of its own.
  const ruled = new Set([...draft.hard, ...draft.soft].map(constraintKey));
  const ids = new Set<string>();
  const listed: Row[] = [
    ...draft.hard.map((rule, index) => ({ rule, strength: "hard" as const, index })),
    ...draft.soft.map((rule, index) => ({ rule, strength: "soft" as const, index })),
    ...(draft.comparison
      ? [{ rule: draft.comparison, strength: "comparison" as const, index: 0 }]
      : []),
  ].map((row) => {
    const key = constraintKey(row.rule);
    let rowId = row.strength === "comparison" && ruled.has(key) ? `comparison:${key}` : key;
    for (let copyNumber = 2; ids.has(rowId); copyNumber += 1) rowId = `${key}#${copyNumber}`;
    ids.add(rowId);
    return { ...row, key, id: rowId };
  });
  const rank = (row: Row) => {
    const at = order.indexOf(row.id);
    return at === -1 ? order.length : at;
  };
  const rows = listed
    .map((row, at) => ({ row, at }))
    .sort((a, b) => rank(a.row) - rank(b.row) || a.at - b.at)
    .map(({ row }) => row);
  const taken = (key: string) => listed.some((row) => row.key === key);

  const description = (rule: Rule) => ruleLabel(rule, players, copy);
  const label = (rule: Rule) =>
    rule.max_cost_tenths === undefined
      ? description(rule)
      : `${description(rule)} · ${copy.preferenceLimitLabel(rule.max_cost_tenths)}`;
  const cardValue = (rule: Rule) => {
    if (rule.kind === "club_count") return rule.club;
    if (rule.kind === "hit_budget") return copy.hitBudgetPoints(rule.points);
    if (!("player_id" in rule)) return "";
    const named = players.find(({ id }) => id === rule.player_id);
    return named?.short_name ?? named?.name ?? String(rule.player_id);
  };

  function apply(next: PlanDraft) {
    change(needsThreeWeeks(next) ? { ...next, window: 3 } : next);
  }

  /** Keeps the rows where they stand, with one renamed, and any new ones after them. */
  function keepOrder(added: readonly string[] = [], renamed?: readonly [string, string]) {
    setOrder([
      ...rows.map((row) => (renamed && row.id === renamed[0] ? renamed[1] : row.id)),
      ...added,
    ]);
  }

  /** Adds a rule as required, unless the list is full or the rule is chosen already. */
  function add(rule: Constraint) {
    const key = constraintKey(rule);
    if (disabled || listFull || taken(key)) return false;
    // A new exact count for a club, or a new penalty limit, replaces the required one before it.
    const replaced = (row: Constraint) =>
      (row.kind === "club_count" &&
        rule.kind === "club_count" &&
        row.week === rule.week &&
        clubCountKey(row) === clubCountKey(rule)) ||
      (row.kind === "hit_budget" && rule.kind === "hit_budget");
    kept.current.delete(key);
    keepOrder([key]);
    apply({ ...draft, hard: [...draft.hard.filter((row) => !replaced(row)), rule] });
    return true;
  }

  function remove(row: Row, from: "row" | "card") {
    if (from === "row") {
      const at = rows.indexOf(row);
      const next = rows[at + 1] ?? rows[at - 1];
      focusNext.current = () =>
        next ? controls.current.get(`${next.id}:remove`) : cards.current.get(row.rule.kind);
    }
    kept.current.delete(row.key);
    if (row.strength === "comparison") change({ ...draft, comparison: undefined });
    else
      change({
        ...draft,
        [row.strength]: draft[row.strength].filter((_, index) => index !== row.index),
      });
  }

  function update(row: Row, rule: Rule) {
    if (row.strength === "comparison") change({ ...draft, comparison: rule });
    else
      change({
        ...draft,
        [row.strength]: draft[row.strength].map((item, index) =>
          index === row.index ? rule : item,
        ),
      });
  }

  function leave(row: Row) {
    const memory = kept.current.get(row.key) ?? {};
    if (row.strength === "soft") {
      const { max_cost_tenths, priority } = row.rule;
      memory.soft = { max_cost_tenths, priority };
    }
    if (row.strength === "comparison") memory.both = row.rule.both;
    kept.current.set(row.key, memory);
  }

  function arrive(row: Row, strength: Strength): Rule {
    const rule = bare(row.rule);
    const memory = kept.current.get(row.key);
    if (strength === "soft") {
      const { max_cost_tenths, priority } = memory?.soft ?? {};
      return {
        ...rule,
        ...(max_cost_tenths === undefined ? {} : { max_cost_tenths }),
        ...(priority === undefined ? {} : { priority }),
      };
    }
    return strength === "comparison" && rule.kind === "include_player" && memory?.both
      ? { ...rule, both: true }
      : rule;
  }

  /** Moves a rule to another strength. One rule is compared at a time, so the rule compared
   * until now takes the moved rule's place. */
  function move(row: Row, to: Strength) {
    if (row.strength === to) return;
    const next: PlanDraft = { ...draft, hard: [...draft.hard], soft: [...draft.soft] };
    leave(row);
    if (row.strength === "comparison") next.comparison = undefined;
    else next[row.strength].splice(row.index, 1);
    if (to === "comparison") {
      const previous = listed.find(({ strength }) => strength === "comparison");
      if (previous && row.strength !== "comparison") {
        leave(previous);
        const group = next[row.strength];
        if (!group.some((rule) => constraintKey(rule) === previous.key))
          group.splice(row.index, 0, arrive(previous, row.strength));
      }
      next.comparison = arrive(row, "comparison");
    } else next[to].push(arrive(row, to));
    keepOrder();
    change(next);
  }

  function retime(row: Row, week: PlanWeekNumber | undefined) {
    const rule = inWeek(row.rule, week);
    const key = constraintKey(rule);
    const next: PlanDraft = { ...draft, hard: [...draft.hard], soft: [...draft.soft] };
    if (row.strength === "comparison") next.comparison = rule;
    else next[row.strength][row.index] = rule;
    const memory = kept.current.get(row.key);
    kept.current.delete(row.key);
    if (memory) kept.current.set(key, memory);
    const renamed = row.strength === "comparison" && ruled.has(key) ? `comparison:${key}` : key;
    keepOrder([], [row.id, renamed]);
    focusNext.current = () => controls.current.get(`${renamed}:week`);
    apply(next);
  }

  function choose(kind: Kind, event: MouseEvent<HTMLButtonElement>) {
    if (open === kind) {
      setOpen(null);
      return;
    }
    setOpen(kind);
    setPlayerId("");
    setPlayerSearch("");
    setClub("");
    setWeek(undefined);
    // From the keyboard, the next key goes to the card's first field.
    if (event.detail === 0)
      focusNext.current = () => panel.current?.querySelector<HTMLElement>("input, select");
  }

  /** The rule the open card's fields describe, or null while one is missing. */
  function candidate(): Constraint | null {
    const timing = selectedWeek === undefined ? {} : { week: selectedWeek };
    if (open === "hit_budget")
      return isHitBudget(hitBudget) ? { kind: open, points: hitBudget } : null;
    if (open === "club_count")
      return selectedClub
        ? {
            kind: open,
            club: selectedClub,
            count: clubCount,
            ...(clubScope === "transfers_in" ? { scope: clubScope } : {}),
            ...timing,
          }
        : null;
    if (open === null || !isPlayerKind(open) || !player) return null;
    return open === "buy_player"
      ? { kind: open, player_id: player.id, week: selectedWeek ?? 1 }
      : { kind: open, player_id: player.id, ...timing };
  }
  const described = candidate();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (open === null || described === null || !add(described)) return;
    const kind = open;
    setOpen(null);
    focusNext.current = () => cards.current.get(kind);
  }

  const ruleWeek = (row: Row) => {
    const { rule } = row;
    const name = description(rule);
    return (
      <label>
        {copy.ruleWeek}
        <select
          ref={(node) => {
            if (node) controls.current.set(`${row.id}:week`, node);
            else controls.current.delete(`${row.id}:week`);
          }}
          aria-label={`${copy.ruleWeek} · ${name}`}
          value={rule.week ?? ""}
          onChange={(event) => {
            const value = Number(event.target.value);
            retime(row, isPlanWeek(value) ? value : undefined);
          }}
        >
          {weekChoices(rule.kind, copy, rule.week).map(({ week, label: weekLabel }) => (
            <option
              key={week ?? ""}
              value={week ?? ""}
              disabled={week !== rule.week && taken(constraintKey(inWeek(rule, week)))}
            >
              {weekLabel}
            </option>
          ))}
        </select>
      </label>
    );
  };

  return (
    <fieldset className={styles.ruleFields} disabled={disabled}>
      <form onSubmit={submit} className={styles.picker} data-zone="llmopt-rules">
        <h3>{copy.readyRules}</h3>
        <div className={styles.cards}>
          {CONSTRAINT_KINDS.map((kind, index) => {
            const plain = PLAIN_KINDS.includes(kind);
            // A plain card stands for its rule over the whole plan; a card with fields for
            // every rule of its kind.
            const mine = listed.filter((row) =>
              plain ? row.key === kind : row.rule.kind === kind,
            );
            const values = [...new Set(mine.map(({ rule }) => cardValue(rule)).filter(Boolean))];
            return (
              <button
                key={kind}
                ref={(node) => {
                  if (node) cards.current.set(kind, node);
                  else cards.current.delete(kind);
                  if (index === 0) assignRef(firstRuleRef, node);
                }}
                type="button"
                className={styles.card}
                data-chosen={mine.length > 0 || undefined}
                aria-pressed={plain ? mine.length > 0 : undefined}
                aria-expanded={plain ? undefined : open === kind}
                aria-controls={open === kind ? `${id}-inputs` : undefined}
                aria-describedby={values.length ? `${id}-${kind}` : undefined}
                disabled={listFull && !(plain && mine.length > 0)}
                onClick={(event) => {
                  if (!plain) choose(kind, event);
                  else if (mine[0]) remove(mine[0], "card");
                  else add({ kind } as Constraint);
                }}
              >
                <span>{copy.rules[kind]}</span>
                {values.length > 0 && (
                  <span id={`${id}-${kind}`} className={styles.cardValue} aria-hidden="true">
                    {values.join(", ")}
                  </span>
                )}
                {mine.length > 0 && <span className={styles.cardMark} aria-hidden="true" />}
              </button>
            );
          })}
        </div>
        {open !== null && (
          <div
            ref={panel}
            id={`${id}-inputs`}
            role="group"
            aria-label={copy.rules[open]}
            className={`${styles.editor} ${styles.cardInputs}`}
          >
            {isPlayerKind(open) && (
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
            {isPlayerKind(open) && (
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
            {open === "club_count" && (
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
            {open === "hit_budget" ? (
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
                  {weekChoices(open, copy).map(({ week, label: weekLabel }) => (
                    <option key={week ?? ""} value={week ?? ""}>
                      {weekLabel}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <button
              className={styles.secondary}
              disabled={
                disabled || described === null || listFull || taken(constraintKey(described))
              }
              type="submit"
            >
              {copy.add}
            </button>
          </div>
        )}
      </form>
      {rows.length > 0 && (
        <div className={styles.chosen} data-zone="llmopt-rule-list">
          <h3>{copy.yourRules}</h3>
          <ul>
            {rows.map((row) => {
              const { rule, strength } = row;
              const name = description(rule);
              const showWeek = planWindow === 3 && rule.kind !== "hit_budget";
              const showBoth = strength === "comparison" && rule.kind === "include_player";
              return (
                <li key={row.id} className={styles.rule}>
                  <div className={styles.ruleHead}>
                    <span>{name}</span>
                    <button
                      ref={(node) => {
                        if (node) controls.current.set(`${row.id}:remove`, node);
                        else controls.current.delete(`${row.id}:remove`);
                      }}
                      type="button"
                      className={styles.remove}
                      aria-label={`${copy.remove} · ${label(rule)}`}
                      onClick={() => remove(row, "row")}
                    >
                      ×
                    </button>
                  </div>
                  <div
                    className={styles.strengths}
                    role="group"
                    aria-label={`${copy.strength} · ${name}`}
                  >
                    {STRENGTHS.map((to) => (
                      <button
                        key={to}
                        type="button"
                        aria-pressed={strength === to}
                        // A compared rule joins the list only while it has room, and never twice.
                        disabled={
                          strength === "comparison" &&
                          to !== "comparison" &&
                          (listFull || ruled.has(row.key))
                        }
                        onClick={() => move(row, to)}
                      >
                        {copy[to]}
                      </button>
                    ))}
                  </div>
                  {(showWeek || strength === "soft" || showBoth) && (
                    <div className={styles.editor}>
                      {showWeek && ruleWeek(row)}
                      {strength === "soft" && priorities && (
                        <label>
                          {copy.priority}
                          <select
                            aria-label={`${copy.priority} · ${name}`}
                            value={rule.priority ?? ""}
                            onChange={(event) => {
                              const { priority: _priority, ...rest } = rule;
                              const level = Number(event.target.value);
                              update(
                                row,
                                level === 1 || level === 2 || level === 3
                                  ? { ...rest, priority: level }
                                  : rest,
                              );
                            }}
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
                        <LimitField
                          value={rule.max_cost_tenths}
                          label={copy.preferenceLimit}
                          name={`${copy.preferenceLimit} · ${name}`}
                          change={(tenths) => {
                            const { max_cost_tenths: _limit, ...rest } = rule;
                            update(
                              row,
                              tenths === undefined ? rest : { ...rest, max_cost_tenths: tenths },
                            );
                          }}
                        />
                      )}
                      {showBoth && (
                        <label className={styles.checkbox}>
                          <input
                            type="checkbox"
                            checked={rule.both === true}
                            onChange={(event) => {
                              const { both: _both, ...rest } = rule;
                              update(row, event.target.checked ? { ...rest, both: true } : rest);
                            }}
                          />
                          {copy.both}
                        </label>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      )}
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
    </fieldset>
  );
}
