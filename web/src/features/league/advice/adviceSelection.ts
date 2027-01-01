/** Raw URL parsing and the single index-authoritative member advice resolver. */

import { preferencesFromUrl, preferencesKey } from "../types/decisionPreferences";
import type { WindowSize } from "../../../lib/decisionVocabulary";
import {
  isMemberStrategy,
  type AdviceStrategy,
  type EntryAdviceIndex,
  type EntryView,
  type MemberStrategy,
} from "../types";
import type { AdviceCapabilities } from "./adviceCapabilities";
import type { AdviceRequest } from "./adviceClient";
import { CARRIED_PARAMETER, parseCarried } from "./carriedValue";
import { CHIP_NAMES } from "../chipShape";
import {
  AUTOMATIC_CHIP_OFFERED,
  chipPath,
  parseChip,
  type ChipSelection,
  type MemberChip,
} from "../types/chipChoice";
import {
  TOP100_WEIGHTS,
  parseTop100,
  top100TargetPath,
  type Top100Target,
  type Top100Weight,
} from "../types/top100";

/**
 * The windows the producer published for a strategy, from the index. A tree from
 * before the windows existed names its explicit `window`; no index names no windows.
 */
export function availableWindows(
  index: EntryAdviceIndex | null | undefined,
  strategy: AdviceStrategy,
): WindowSize[] {
  if (!index?.strategies?.includes(strategy)) return [];
  const windows = index.windows === undefined ? [index.window] : (index.windows[strategy] ?? []);
  return [
    ...new Set(
      windows.filter(
        (window) =>
          [1, 3, 5].includes(window) &&
          !index.unavailable?.some(
            (row) =>
              row.strategy === strategy &&
              row.rival_entry_id === null &&
              (row.window ?? index.window) === window,
          ),
      ),
    ),
  ];
}

/** The members a rival can be chosen from: the league's other human entries (the duel's). */
export function rivalCandidates(members: EntryView[], entryId: number): EntryView[] {
  return members.filter((member) => member.member_kind === "human" && member.entry_id !== entryId);
}

/** The window the URL asks for, before the index has had a say. */
export function requestedWindow(searchParams: URLSearchParams): WindowSize {
  const raw = Number(searchParams.get("window"));
  return raw === 3 ? 3 : raw === 5 ? 5 : 1;
}

/**
 * The plan the URL asks for. The member page plans for the most expected points only, so the
 * strategy is always pure points and no rival is named; a `mode` or `rival` an older link
 * carries is not read.
 */
export function selectedAdviceRequest(
  searchParams: URLSearchParams,
  leagueId: number,
  entryId: number,
  context?: { season: string; gameweek: number },
): AdviceRequest {
  return {
    leagueId,
    entryId,
    strategy: "saf-puan",
    window: requestedWindow(searchParams),
    rivalEntryId: null,
    ...context,
    ...(preferencesFromUrl(searchParams).value
      ? { preferences: preferencesFromUrl(searchParams).value }
      : {}),
    ...(searchParams.get("model") === "football" ? { model: "football" as const } : {}),
    ...carriedChoice(searchParams),
  };
}

/** The kept-transfer value a link names, where it names one the menu offers. */
function carriedChoice(searchParams: URLSearchParams): Pick<AdviceRequest, "carriedValue"> {
  const asked = parseCarried(searchParams);
  return searchParams.has(CARRIED_PARAMETER) && asked.offered ? { carriedValue: asked.choice } : {};
}

export type PublishedAdviceStatus =
  "ready" | "index-missing" | "index-error" | "not-listed" | "declared-unavailable";

export interface PublishedAdviceSelection {
  request: AdviceRequest;
  status: PublishedAdviceStatus;
  path: string | null;
  reason: string | null;
  windows: WindowSize[];
  /**
   * The manager's word: whether this publish solved the switched-on plan for the member
   * (`available`), whether the URL asked for it and the selection can honour it (`on`,
   * true only on the one-week pure-points plan), and what the words came from. A switch
   * the index cannot honour is reported with the producer's reason, never flipped silently.
   */
  evidence: {
    available: boolean;
    on: boolean;
    reason: string | null;
    sourceKind: string | null;
    appliedCount: number | null;
  };
  /**
   * The Top 100 influence: whether this publish solved any weight for the member
   * (`available`), the weights that can be shown with the manager's word as it stands
   * (`weights`, zero always among them), the weight the page is showing (`weight`, zero
   * unless its file exists for this selection), whether the URL asked for something the
   * page cannot show (`notOffered`), and the producer's reason when nothing was solved.
   */
  top100: {
    available: boolean;
    weights: Top100Weight[];
    /** The settings solved for this plan with the manager's word off. */
    offered: Top100Weight[];
    weight: Top100Weight;
    notOffered: boolean;
    reason: string | null;
  };
  /**
   * A chip the member chooses to play: whether this publish solved any chip for the member
   * (`available`), the chips the producer says they still hold (`held`), the chips whose
   * file the index names at the one path it may name (`options`), the chip the page is
   * showing (`chip`, null unless the selection is the plain one-week plan: manager's word
   * off, Top 100 influence at 0), whether the link asked for a chip this member cannot be
   * shown (`notOffered`), the producer's reason when there is none at all, and its reason
   * for each chip it did not solve (`reasons`).
   */
  chip: {
    available: boolean;
    held: MemberChip[];
    options: MemberChip[];
    chip: ChipSelection | null;
    notOffered: boolean;
    reason: string | null;
    reasons: Partial<Record<MemberChip, string>>;
  };
  /**
   * What the compute service can answer, present only when the page has its capabilities
   * in hand; a static build never carries it. Everything above stays a statement about
   * the published tree. With this facet the switches in `request`, `evidence.on` and
   * `top100.weight` are the ones the link asks for wherever either side can honour them,
   * and `status` is "ready" only when the published tree answers exactly that.
   */
  computable?: ComputableAdvice;
  /**
   * What the member's own device can compute from the published inputs, present only
   * where the publish wrote them: a statement beside the service's, read by the controls
   * the same way. It changes no status; a selection the publish did not solve stays
   * "not-listed" until the device answers it.
   */
  onDevice?: DeviceComputable;
}

export interface DeviceComputable {
  strategies: MemberStrategy[];
  windows: WindowSize[];
  /** The Top 100 weights the device solves over `top100Windows`; zero always. */
  top100Weights: Top100Weight[];
  /** The windows the device solves under a weight: one week where the list is absent. */
  top100Windows?: WindowSize[];
  /** Chips playable this week according to the entry's captured chip states. */
  chips?: MemberChip[];
  /** The windows the device plays a chip in the first week of: one week where absent. */
  chipWindows?: WindowSize[];
}

/** Whether the device solves a Top 100 weight over this window. */
export function deviceWeightWindow(device: DeviceComputable | undefined, window: number): boolean {
  return (
    device !== undefined &&
    (device.top100Windows ?? [1]).some((offered) => offered === window) &&
    device.windows.some((offered) => offered === window)
  );
}

/** Whether the device solves this window with a chip played in its first week. */
export function deviceChipWindow(device: DeviceComputable | undefined, window: number): boolean {
  return (
    device !== undefined &&
    (device.chipWindows ?? [1]).some((offered) => offered === window) &&
    device.windows.some((offered) => offered === window)
  );
}

export interface ComputableAdvice {
  /** This exact selection, switches included, can be asked of the service now. */
  selection: boolean;
  /** The windows it computes for the strategy on screen. */
  windows: WindowSize[];
  /** The Top 100 settings it would accept for this strategy and window; zero always. */
  top100Weights: Top100Weight[];
  /** Whether it would apply the manager's word to this strategy and window. */
  word: boolean;
  /** Held chips the service can compute for this strategy and window. */
  chips: MemberChip[];
  chipStrategy?: boolean;
}

/** The URL parameter that switches the manager's word on: `llm=on`. */
export const EVIDENCE_PARAMETER = "llm";
const EVIDENCE_OFF = {
  available: false,
  on: false,
  reason: null,
  sourceKind: null,
  appliedCount: null,
} as const;

const TOP100_OFF = {
  available: false,
  weights: [0],
  offered: [0],
  weight: 0,
  notOffered: false,
  reason: null,
} as const satisfies PublishedAdviceSelection["top100"];

const CHIP_OFF = {
  available: false,
  held: [],
  options: [],
  chip: null,
  notOffered: false,
  reason: null,
  reasons: {},
} as const satisfies PublishedAdviceSelection["chip"];

/**
 * What the index says about the member's chips. A chip is an option only when the index
 * names its file at the one path a chip document may live at; a path anywhere else is
 * not a file this page reads.
 */
function chipMenu(
  index: EntryAdviceIndex,
  entryId: number,
): Pick<PublishedAdviceSelection["chip"], "available" | "held" | "options" | "reason" | "reasons"> {
  const menu = index.chips;
  if (!menu || typeof menu !== "object") return { ...CHIP_OFF, held: [], options: [] };
  const paths = menu.available === true ? menu.paths : null;
  const options = CHIP_NAMES.filter(
    (chip) => !!paths && typeof paths === "object" && paths[chip] === chipPath(entryId, chip),
  );
  const held = CHIP_NAMES.filter((chip) => Array.isArray(menu.held) && menu.held.includes(chip));
  const reasons: Partial<Record<MemberChip, string>> = {};
  for (const row of Array.isArray(menu.unavailable) ? menu.unavailable : []) {
    const chip = CHIP_NAMES.find((name) => name === row?.chip);
    if (chip && typeof row.reason === "string") reasons[chip] = row.reason;
  }
  return {
    available: options.length > 0,
    held,
    options,
    reason: menu.available === false && typeof menu.reason === "string" ? menu.reason : null,
    reasons,
  };
}

/**
 * The weights whose file the index names at the one path it may name, for this member,
 * with or without the manager's word. A path anywhere else is not a file this page reads.
 */
function top100Weights(
  index: EntryAdviceIndex,
  entryId: number,
  word: boolean,
  target: Top100Target = BASELINE_TARGET,
): Top100Weight[] {
  const menu = index.top100;
  if (!menu || menu.available !== true) return [0];
  const baseline = target.strategy === "saf-puan" && target.window === 1;
  const paths = word ? menu.word_paths : menu.paths;
  const documents = Array.isArray(menu.documents) ? menu.documents : [];
  return TOP100_WEIGHTS.filter((weight) => {
    if (weight === 0) return true;
    const expected = top100TargetPath(entryId, target, weight, word);
    if (expected === null) return false;
    if (baseline) return !!paths && typeof paths === "object" && paths[String(weight)] === expected;
    return documents.some(
      (row) =>
        row &&
        row.strategy === target.strategy &&
        row.window === target.window &&
        (row.rival_entry_id ?? null) === target.rivalEntryId &&
        row.weight === weight &&
        row.path === expected,
    );
  });
}

const BASELINE_TARGET: Top100Target = { strategy: "saf-puan", window: 1, rivalEntryId: null };

/** The setting for one plan: which weights can be shown, which one is, and whether the link asked for more. */
function top100For(
  base: PublishedAdviceSelection["top100"],
  index: EntryAdviceIndex,
  entryId: number,
  target: Top100Target,
  word: boolean,
  asked: Top100Weight,
): PublishedAdviceSelection["top100"] & { path: string | null } {
  const weights = top100Weights(index, entryId, word, target);
  const weight = weights.includes(asked) ? asked : 0;
  // "Not offered" is about the menu itself; a weight solved without the word but not with
  // it is offered.
  const offered = top100Weights(index, entryId, false, target);
  return {
    ...base,
    weights,
    offered,
    weight,
    notOffered: base.notOffered || (asked !== 0 && !offered.includes(asked)),
    path: weight === 0 ? null : top100TargetPath(entryId, target, weight, word),
  };
}

/**
 * One authority for the controls, the static reads and the compute button.
 *
 * Without capabilities (every static build) this is the published tree's answer and
 * nothing else. With them, the same answer gains the `computable` facet, and a selection
 * the tree does not list but the service computes is no longer a dead end.
 */
export function resolvePublishedAdvice(
  searchParams: URLSearchParams,
  leagueId: number,
  entryId: number,
  index: EntryAdviceIndex | null | undefined,
  context?: { season: string; gameweek: number },
  capabilities?: AdviceCapabilities | null,
  onDevice?: DeviceComputable,
): PublishedAdviceSelection {
  const preferences = preferencesFromUrl(searchParams);
  const published = withDeviceChoices(
    resolveFromIndex(searchParams, leagueId, entryId, index, context, onDevice),
    searchParams,
  );
  if (
    !capabilities ||
    capabilities.leagueId !== leagueId ||
    (context &&
      (capabilities.season !== context.season || capabilities.gameweek !== context.gameweek))
  ) {
    // A rejected index stays rejected beside the model or preferences, so the page still
    // says it cannot be read and offers the retry.
    return !preferences.valid || preferences.value || searchParams.get("model") === "football"
      ? {
          ...published,
          status: published.status === "index-error" ? "index-error" : "not-listed",
          path: null,
          windows: [],
        }
      : published;
  }
  const result = withComputable(published, searchParams, entryId, index, capabilities);
  if (!preferences.valid || preferences.value) {
    const compatible =
      preferences.valid &&
      capabilities.preferences === true &&
      result.request.strategy === "saf-puan" &&
      searchParams.get("llm") !== "on" &&
      !(preferences.value?.save_chips && searchParams.has("chip"));
    return {
      ...result,
      status: result.status === "index-error" ? "index-error" : "not-listed",
      path: null,
      computable: result.computable && {
        ...result.computable,
        selection: result.computable.selection && compatible,
      },
    };
  }
  return result;
}

/** Device choices need no published answer, and never acquire a fabricated file path. */
function withDeviceChoices(
  published: PublishedAdviceSelection,
  searchParams: URLSearchParams,
): PublishedAdviceSelection {
  const device = published.onDevice;
  const weightWindow = deviceWeightWindow(device, published.request.window);
  const chipWindow = deviceChipWindow(device, published.request.window);
  if (
    !device ||
    published.status === "declared-unavailable" ||
    (!weightWindow && !chipWindow) ||
    !isMemberStrategy(published.request.strategy) ||
    !device.strategies.includes(published.request.strategy) ||
    !linkKeepsDeviceChoices(searchParams)
  )
    return published;

  const askedWeight = parseTop100(searchParams).weight;
  const weight =
    weightWindow && device.top100Weights.includes(askedWeight)
      ? askedWeight
      : published.top100.weight;
  const askedChip = parseChip(searchParams);
  // A chip is the device's over the windows it names, and never beside a weight.
  const chip =
    published.request.strategy === "saf-puan" &&
    chipWindow &&
    weight === 0 &&
    askedChip.chip !== null &&
    askedChip.chip !== "auto" &&
    device.chips?.includes(askedChip.chip)
      ? askedChip.chip
      : published.chip.chip;
  // A kept-transfer value is the device's alone: a published answer was solved on the
  // capture's own values, so a link naming one is not listed until the device answers.
  const carried =
    published.request.window === 1 &&
    published.request.carriedValue !== undefined &&
    published.path !== null;
  if (weight === published.top100.weight && chip === published.chip.chip && !carried)
    return published;
  return {
    ...published,
    // A rejected index stays rejected, so the page still says it cannot be read and offers
    // the retry. The device needs no index, so the choice is kept: the controls, which are
    // given no index then, show the same choice the device is asked for.
    status: published.status === "index-error" ? "index-error" : "not-listed",
    path: null,
    top100: { ...published.top100, weight, notOffered: false },
    chip: { ...published.chip, chip, notOffered: chip === null && published.chip.notOffered },
  };
}

/**
 * Whether a link leaves room for the device's own choices: it asks for no manager's word,
 * no football model and no decision preferences, none of which the device solves.
 */
function linkKeepsDeviceChoices(searchParams: URLSearchParams): boolean {
  const preferences = preferencesFromUrl(searchParams);
  return (
    searchParams.get("model") !== "football" &&
    searchParams.get(EVIDENCE_PARAMETER) !== "on" &&
    preferences.valid &&
    !preferences.value
  );
}

function notComputable(): ComputableAdvice {
  return {
    selection: false,
    windows: [],
    top100Weights: [0],
    word: false,
    chips: [],
  };
}

/**
 * The published answer, widened by what the service computes.
 *
 * The index still has to be readable: it is where the member's declared failures come
 * from. A combination the producer tried and declared impossible stays impossible; asking
 * the same solver again would only make the member wait for the same answer. Held chips
 * are offered only when the service confirms them for this member.
 */
function withComputable(
  published: PublishedAdviceSelection,
  searchParams: URLSearchParams,
  entryId: number,
  index: EntryAdviceIndex | null | undefined,
  capabilities: AdviceCapabilities,
): PublishedAdviceSelection {
  if (!index || published.status === "index-missing" || published.status === "index-error") {
    return { ...published, computable: notComputable() };
  }
  const { strategy, window } = published.request;
  const rawWindow = searchParams.get("window");
  const capability = isMemberStrategy(strategy) ? capabilities.strategies[strategy] : undefined;
  if (!capability || (rawWindow !== null && !["1", "3", "5"].includes(rawWindow))) {
    return { ...published, computable: notComputable() };
  }
  const football = published.request.model === "football";
  const declaredFor = (size: WindowSize) =>
    football
      ? undefined
      : index.unavailable.find(
          (row) =>
            row.strategy === strategy &&
            (row.rival_entry_id ?? null) === null &&
            (row.window ?? index.window) === size,
        );
  const windows = capability.windows.filter((size) => !declaredFor(size));
  const windowComputable = windows.includes(window);
  const baseline = strategy === "saf-puan" && window === 1;
  const word = capabilities.managersWord && baseline && windowComputable;
  const settings: Top100Weight[] = windowComputable ? capabilities.top100Weights : [0];
  const chipStrategy =
    strategy === "saf-puan" &&
    windowComputable &&
    capabilities.chipStrategyWindows?.includes(window) === true &&
    capabilities.chipsByEntry?.[entryId] !== undefined;
  // A link naming automatic timing falls back like any chip the page does not offer.
  const automaticChip = AUTOMATIC_CHIP_OFFERED && chipStrategy;
  const chips =
    (baseline || chipStrategy) && windowComputable
      ? (capabilities.chipsByEntry?.[entryId] ?? [])
      : [];
  const computable = {
    windows,
    top100Weights: settings,
    word,
    chips,
    chipStrategy,
  };

  // The switches as asked, wherever the published tree or the service can honour them.
  const wordOn =
    searchParams.get(EVIDENCE_PARAMETER) === "on" &&
    baseline &&
    (published.evidence.available || word);
  const asked = parseTop100(searchParams).weight;
  const target: Top100Target = { strategy, window, rivalEntryId: null };
  // A weight the device computes for the selected strategy and window stands even where the
  // service does not offer it; the selection then stays not listed until the device answers.
  const onDeviceWeight =
    isMemberStrategy(strategy) &&
    published.onDevice?.strategies.includes(strategy) === true &&
    deviceWeightWindow(published.onDevice, window) &&
    !wordOn &&
    published.onDevice?.top100Weights.includes(asked) === true;
  const weight =
    asked !== 0 &&
    (settings.includes(asked) ||
      top100Weights(index, entryId, wordOn, target).includes(asked) ||
      onDeviceWeight)
      ? asked
      : 0;
  const switched = wordOn || (weight !== 0 && !chipStrategy);
  const askedChip = parseChip(searchParams).chip;
  const chip = switched
    ? null
    : (baseline || chipStrategy) &&
        askedChip !== null &&
        (askedChip === "auto" ? automaticChip : chips.includes(askedChip))
      ? askedChip
      : published.chip.chip;
  const request: AdviceRequest = {
    ...published.request,
    top100Weight: weight,
    managersWord: wordOn,
    chip,
  };
  const declared = declaredFor(window);
  if (declared) {
    return {
      ...published,
      request,
      status: "declared-unavailable",
      reason: declared.reason,
      path: null,
      computable: { ...computable, selection: false },
    };
  }
  const sameAsPublished =
    !preferencesKey(published.request.preferences) &&
    !football &&
    published.status === "ready" &&
    published.evidence.on === wordOn &&
    published.top100.weight === weight &&
    published.chip.chip === chip;
  const canAsk =
    (!football || capabilities.models?.includes("football") === true) &&
    windowComputable &&
    (chip === null || (chip === "auto" ? automaticChip : chips.includes(chip))) &&
    (weight === 0 || settings.includes(weight)) &&
    (!wordOn || word);
  if (sameAsPublished) {
    return { ...published, request, computable: { ...computable, selection: canAsk } };
  }
  // Asked for, not in the tree: nothing published is shown in its place, and the page
  // offers the computation when the service can do it.
  return {
    ...published,
    request,
    status: "not-listed",
    path: null,
    reason: null,
    evidence: { ...published.evidence, on: wordOn },
    top100: {
      ...published.top100,
      weight,
      notOffered: weight === 0 && published.top100.notOffered,
    },
    chip: { ...published.chip, chip, notOffered: chip === null && published.chip.notOffered },
    computable: { ...computable, selection: canAsk },
  };
}

/** The published tree's own answer: what a static build shows, and all it shows. */
function resolveFromIndex(
  searchParams: URLSearchParams,
  leagueId: number,
  entryId: number,
  index: EntryAdviceIndex | null | undefined,
  context?: { season: string; gameweek: number },
  onDevice?: DeviceComputable,
): PublishedAdviceSelection {
  const request = selectedAdviceRequest(searchParams, leagueId, entryId, context);
  const result: PublishedAdviceSelection = {
    request,
    status: "index-missing",
    path: null,
    reason: null,
    windows: [],
    evidence: { ...EVIDENCE_OFF },
    top100: { ...TOP100_OFF, weights: [0], offered: [0] },
    chip: { ...CHIP_OFF, held: [], options: [], reasons: {} },
    ...(onDevice ? { onDevice } : {}),
  };
  if (!index) return result;
  if (
    index.league_id !== leagueId ||
    index.entry_id !== entryId ||
    (context && (index.season !== context.season || index.gameweek !== context.gameweek)) ||
    !Array.isArray(index.strategies) ||
    !Array.isArray(index.rival_entry_ids) ||
    !Array.isArray(index.computed) ||
    !Array.isArray(index.unavailable) ||
    (index.windows !== undefined &&
      (index.windows === null ||
        typeof index.windows !== "object" ||
        Object.values(index.windows).some((windows) => !Array.isArray(windows)))) ||
    index.computed.some(
      (row) => !row || typeof row.strategy !== "string" || typeof row.path !== "string",
    ) ||
    index.unavailable.some(
      (row) => !row || typeof row.strategy !== "string" || typeof row.reason !== "string",
    )
  ) {
    return { ...result, status: "index-error" };
  }
  result.status = "not-listed";
  const evidenceIndex = index.evidence;
  const evidencePath =
    evidenceIndex && evidenceIndex.available === true && typeof evidenceIndex.path === "string"
      ? evidenceIndex.path
      : null;
  const evidenceAsked = searchParams.get(EVIDENCE_PARAMETER) === "on";
  result.evidence =
    evidencePath !== null && evidenceIndex && evidenceIndex.available === true
      ? {
          available: true,
          on: false,
          reason: null,
          sourceKind: evidenceIndex.source_kind ?? null,
          appliedCount: evidenceIndex.applied_count ?? null,
        }
      : {
          ...EVIDENCE_OFF,
          reason: evidenceIndex && evidenceIndex.available === false ? evidenceIndex.reason : null,
        };
  const top100Index = index.top100;
  const top100Asked = parseTop100(searchParams);
  result.top100 = {
    ...TOP100_OFF,
    weights: [0],
    offered: [0],
    available: top100Index?.available === true && top100Weights(index, entryId, false).length > 1,
    notOffered: !top100Asked.offered,
    reason: top100Index && top100Index.available === false ? top100Index.reason : null,
  };
  const chipAsked = parseChip(searchParams);
  const chips = chipMenu(index, entryId);
  result.chip = {
    ...chips,
    chip: null,
    notOffered:
      !chipAsked.known ||
      chipAsked.chip === "auto" ||
      (chipAsked.chip !== null && !chips.options.includes(chipAsked.chip)),
  };
  result.windows = availableWindows(index, request.strategy);
  const { strategy, window } = request;
  const rawWindow = searchParams.get("window");
  if (
    !isMemberStrategy(strategy) ||
    !index.strategies.includes(strategy) ||
    (rawWindow !== null && !["1", "3", "5"].includes(rawWindow))
  )
    return result;
  const declared = index.unavailable.find(
    (row) =>
      row.strategy === strategy &&
      row.rival_entry_id === null &&
      (row.window ?? index.window) === window,
  );
  if (declared) return { ...result, status: "declared-unavailable", reason: declared.reason };
  if (!result.windows.includes(window)) return result;
  // The word is solved for the one-week pure-points plan only; asked for anywhere
  // else, the switch stays off and the controls name that plan.
  const switched = evidenceAsked && evidencePath !== null && window === 1;
  // The Top 100 menu is the same plan at another setting. A setting whose file this
  // selection cannot read shows the plan at 0.
  const { path: weightedPath, ...published100 } = top100For(
    result.top100,
    index,
    entryId,
    { strategy, window, rivalEntryId: null },
    switched,
    top100Asked.weight,
  );
  // A weight the publish did not solve but the device computes stays the asked one:
  // the selection is then not listed until the device answers it.
  const onDeviceWeight =
    published100.weight === 0 &&
    top100Asked.weight !== 0 &&
    deviceWeightWindow(onDevice, window) &&
    !switched &&
    onDevice?.top100Weights.includes(top100Asked.weight) === true;
  const top100 = onDeviceWeight
    ? { ...published100, weight: top100Asked.weight, notOffered: false }
    : published100;
  if (onDeviceWeight) {
    return { ...result, status: "not-listed", path: null, top100 };
  }
  // A chosen chip is the plain one-week plan with that chip forced, and combines with
  // nothing: with the word on or a setting above 0 the chip is left out and the
  // controls say what to change.
  const chip =
    window === 1 &&
    !switched &&
    top100.weight === 0 &&
    chipAsked.chip !== null &&
    chipAsked.chip !== "auto" &&
    result.chip.options.includes(chipAsked.chip)
      ? chipAsked.chip
      : null;
  return {
    ...result,
    status: "ready",
    path:
      chip !== null
        ? chipPath(entryId, chip)
        : (weightedPath ?? (switched ? evidencePath : `advice/${entryId}/saf-puan/${window}.json`)),
    evidence: { ...result.evidence, on: switched },
    top100,
    chip: { ...result.chip, chip },
  };
}
