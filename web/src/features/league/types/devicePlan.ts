/**
 * The published documents a member's device solves its own plan from: the capture's table
 * and one member's side of it, with the checks that read them. Shapes mirror
 * `squadopt.application.device_plan`.
 */

export const DEVICE_PLAN_CONTRACT_VERSION = "league_device_plan_v1";

/**
 * The capture's own table (#981 step 1): the same document once per capture, under
 * `data/device/<capture>/`, with no league in it and four fields more.
 */
export const DEVICE_PLAN_TABLE_CONTRACT_VERSION = "league_device_plan_v2";

/** The chips a member may play in the decided week, as the game names them. */
export const DEVICE_CHIPS = ["wildcard", "freehit", "bboost", "3xc"] as const;

export type DeviceChip = (typeof DEVICE_CHIPS)[number];

export function isDeviceChip(value: unknown): value is DeviceChip {
  return typeof value === "string" && (DEVICE_CHIPS as readonly string[]).includes(value);
}

/**
 * The strategies with a rival's eleven as a constraint, as the catalogue names them. The
 * device solves neither; the published document still carries their bands.
 */
export const RIVAL_STRATEGIES = ["ortak-koru", "fark-yarat"] as const;

export type RivalStrategy = (typeof RIVAL_STRATEGIES)[number];

export interface DevicePlanPlayer {
  id: number;
  name: string;
  short_name: string;
  team: string;
  position: string;
  buy_tenths: number;
  expected_points: number;
  /** (squad, starter, captain): the server's exact integer objective coefficients. */
  coefficients: [number, number, number];
  /** With `rules.top100`: how many of the cohort started him last gameweek. */
  top100_count?: number;
  /** With `rules.top100`: his weighted points on the integer scale, by weight as text. */
  top100_scaled?: Record<string, number>;
  /** On the capture's table: the game's per-season element id. */
  element_id?: number;
  /** On the capture's table: his price at the season's first deadline, in tenths. */
  start_tenths?: number;
  /**
   * For a player whose club has no match in the week being decided (his `expected_points` are
   * 0): what one match of the club's next gameweek is worth to him, decided as `expected_points`
   * are. The chip calendar reads such a club's later weeks from it.
   */
  next_match_expected_points?: number;
}

export interface DevicePlanRules {
  squad_size: number;
  starting_size: number;
  squad_position_limits: Record<string, number>;
  starting_position_min: Record<string, number>;
  starting_position_max: Record<string, number>;
  max_players_per_team: number;
  max_free_transfers: number;
  /** The planner's caution margin per paid transfer, on the objective's integer scale. */
  hit_cost_scaled: number;
  /** What the game charges per paid transfer, in points. */
  hit_points_charged: number;
  /** The same on the objective scale; absent on documents from before the field. */
  hit_charged_scaled?: number;
  /**
   * What the k-th free transfer carried into next week is worth on the objective scale,
   * k = 1..cap, for this week's decision: the one-week plan adds the first n of them when
   * the week leaves n in the bank. Absent on documents from before the field, which priced
   * a carried transfer at nothing.
   */
  banked_values_scaled?: number[];
  /**
   * The same values from the model's table, where the capture publishes them beside the
   * ones the plan is solved on: what a member who asks for the model's values is given.
   */
  banked_values_model_scaled?: number[];
  expected_points_scale: number;
  /** Each rival strategy's band on the decided week; absent on documents from before the field. */
  strategies?: Partial<
    Record<RivalStrategy, { overlap_floor: number | null; overlap_ceiling: number | null }>
  >;
  /** The Top 100 influence's inputs, where the week has them. */
  top100?: {
    weights: number[];
    cohort_size: number;
    cohort_snapshot_id: string;
    picks_snapshot_id: string;
    table_sha256: string;
    picks_gameweek: number;
  };
  /** On the capture's table: the season's chip windows as the rules state them. */
  chips?: unknown[];
  /** On the capture's table: the game's cap on transfers in one week, or null. */
  transfers_cap?: number | null;
}

/**
 * The capture's table in solver order, and the rules as numbers: the league tree's copy
 * (`device-plan.json`, v1, naming its league) or the capture's own table (v2, naming none).
 */
export interface DevicePlanDocument {
  contract_version: typeof DEVICE_PLAN_CONTRACT_VERSION | typeof DEVICE_PLAN_TABLE_CONTRACT_VERSION;
  /** The league the tree's copy belongs to; absent on the capture's table. */
  league_id?: number;
  season: string;
  gameweek: number;
  source_snapshot_id: string;
  policy_id: string;
  rules: DevicePlanRules;
  players: DevicePlanPlayer[];
  /**
   * What each club's coming gameweeks are worth to its players by position, in shares of their
   * forecast: one is an average match of the club's own, a blank week zero. Only the chip
   * calendar reads it. Absent where the season is too young to rate its clubs, and on documents
   * from before the field.
   */
  club_weeks?: { gameweeks: number[]; clubs: Record<string, Record<string, number[]>> };
}

/** One member's side of the problem, from `entries/<id>.json`. */
export interface DevicePlanEntry {
  held: number[];
  bank_tenths: number;
  free_transfers: number;
  /** Sale price of each held player, keyed by player id as text. */
  sell_tenths: Record<string, number>;
  /**
   * What was paid for each held player, keyed as `sell_tenths`, where the purchase prices were
   * rebuilt: a newer price gets the game's selling rule on it. Absent otherwise.
   */
  purchase_tenths?: Record<string, number>;
  /** The Top 100 weights the shared document carries; absent where the week has none. */
  top100_weights?: number[];
  /**
   * The longer windows whose inputs were published for this entry, and whether those weeks
   * state the points under each Top 100 weight too.
   */
  horizon?: { windows: number[]; top100?: boolean };
}

export function deviceHorizonWindows(entry: DevicePlanEntry | null | undefined): Array<3 | 5> {
  const windows = entry?.horizon?.windows;
  return Array.isArray(windows)
    ? ([3, 5] as const).filter((window) => windows.includes(window))
    : [];
}

function finite(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

/** A list of carried-transfer values, at most one per banked transfer, or none published. */
function isCarriedValues(values: unknown, cap: number): boolean {
  return (
    values === undefined ||
    (Array.isArray(values) &&
      values.length <= cap &&
      values.every((value) => finite(value) && value >= 0))
  );
}

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function numberMap(value: unknown): value is Record<string, number> {
  return record(value) && Object.values(value).every(finite);
}

function isPlayer(value: unknown, table: boolean): value is DevicePlanPlayer {
  if (!record(value)) return false;
  return (
    (!table || (finite(value.element_id) && finite(value.start_tenths))) &&
    finite(value.id) &&
    typeof value.name === "string" &&
    typeof value.short_name === "string" &&
    typeof value.team === "string" &&
    typeof value.position === "string" &&
    finite(value.buy_tenths) &&
    finite(value.expected_points) &&
    Array.isArray(value.coefficients) &&
    value.coefficients.length === 3 &&
    value.coefficients.every(finite) &&
    (value.top100_count === undefined || finite(value.top100_count)) &&
    (value.top100_scaled === undefined || numberMap(value.top100_scaled))
  );
}

function isTop100Rules(value: unknown): boolean {
  if (!record(value)) return false;
  return (
    Array.isArray(value.weights) &&
    value.weights.every(finite) &&
    finite(value.cohort_size) &&
    typeof value.cohort_snapshot_id === "string" &&
    typeof value.picks_snapshot_id === "string" &&
    typeof value.table_sha256 === "string" &&
    finite(value.picks_gameweek)
  );
}

function isBands(value: unknown): boolean {
  if (!record(value)) return false;
  return Object.values(value).every(
    (band) =>
      record(band) &&
      (band.overlap_floor === null || finite(band.overlap_floor)) &&
      (band.overlap_ceiling === null || finite(band.overlap_ceiling)),
  );
}

/**
 * The league tree's copy names its league; the capture's table names none, and carries
 * each player's element id and start price and the season's chip windows and transfer cap.
 */
export function isDevicePlanDocument(value: unknown): value is DevicePlanDocument {
  if (!record(value)) return false;
  const table = value.contract_version === DEVICE_PLAN_TABLE_CONTRACT_VERSION;
  if (!table && value.contract_version !== DEVICE_PLAN_CONTRACT_VERSION) return false;
  const rules = value.rules;
  if (!record(rules)) return false;
  return (
    (table
      ? value.league_id === undefined &&
        Array.isArray(rules.chips) &&
        (rules.transfers_cap === null || finite(rules.transfers_cap))
      : finite(value.league_id)) &&
    typeof value.season === "string" &&
    finite(value.gameweek) &&
    typeof value.source_snapshot_id === "string" &&
    typeof value.policy_id === "string" &&
    finite(rules.squad_size) &&
    finite(rules.starting_size) &&
    numberMap(rules.squad_position_limits) &&
    numberMap(rules.starting_position_min) &&
    numberMap(rules.starting_position_max) &&
    finite(rules.max_players_per_team) &&
    finite(rules.max_free_transfers) &&
    finite(rules.hit_cost_scaled) &&
    finite(rules.hit_points_charged) &&
    (rules.hit_charged_scaled === undefined || finite(rules.hit_charged_scaled)) &&
    isCarriedValues(rules.banked_values_scaled, rules.max_free_transfers) &&
    isCarriedValues(rules.banked_values_model_scaled, rules.max_free_transfers) &&
    (rules.strategies === undefined || isBands(rules.strategies)) &&
    (rules.top100 === undefined || isTop100Rules(rules.top100)) &&
    finite(rules.expected_points_scale) &&
    rules.expected_points_scale > 0 &&
    Array.isArray(value.players) &&
    value.players.length > 0 &&
    value.players.every((player) => isPlayer(player, table))
  );
}

export function isDevicePlanEntry(value: unknown): value is DevicePlanEntry {
  if (!record(value)) return false;
  return (
    Array.isArray(value.held) &&
    value.held.every(finite) &&
    finite(value.bank_tenths) &&
    finite(value.free_transfers) &&
    numberMap(value.sell_tenths) &&
    (value.purchase_tenths === undefined || numberMap(value.purchase_tenths)) &&
    (value.top100_weights === undefined ||
      (Array.isArray(value.top100_weights) && value.top100_weights.every(finite)))
  );
}

/** The server's bench coefficient from a scaled integer: round half up of a tenth. */
export function benchCoefficient(scaled: number): number {
  return scaled >= 0 ? Math.floor((scaled + 5) / 10) : -Math.floor((-scaled + 5) / 10);
}
