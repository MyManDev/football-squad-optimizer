import { isTimeoutError, type RequestOptions } from "../../data/request";
import { LeagueDataError, LeagueDataMissing } from "./dataErrors";
import {
  findLeague,
  loadLeagueDirectory,
  type DevicePlanTableRef,
  type LeagueRef,
  type PublishedLeague,
} from "./directory";
import { fetchPublishedBytes, fetchPublishedJson } from "./publishedJson";
import { assertAdviceIndex, assertEnvelope, assertMembers, assertSquad } from "./publicationShape";
import { requestedHistoryEntry, requestedHistoryListed } from "./requestedHistoryIndex";
import { chipPath, isMemberChip } from "./types/chipChoice";
import {
  DEVICE_PLAN_CONTRACT_VERSION,
  DEVICE_PLAN_TABLE_CONTRACT_VERSION,
  isDevicePlanDocument,
  type DevicePlanDocument,
} from "./types/devicePlan";
import { isTop100Weight, top100TargetPath, type Top100Target } from "./types/top100";
import type { WindowSize } from "../../lib/decisionVocabulary";
import type {
  EntryAdvice,
  EntrySquad,
  LeagueMembers,
  LeagueViewEnvelope,
  AdviceStrategy,
  EntryAdviceIndex,
  Scoreboard,
} from "./types";

export { LeagueDataError, LeagueDataMissing } from "./dataErrors";

/**
 * What a league's tree holds beyond the documents every league has (its members, their
 * squads, its board). A page asks the tree what it holds, never where the league comes from:
 * the site's own tree holds the suggestions it published and a board published with each
 * capture; a tree the device builds from FPL's documents holds a board counted as FPL counts
 * it now, and the advice service knows its members as FPL's teams.
 */
export interface LeagueHoldings {
  /**
   * The site published each member's suggestions: the advice index, with the rival it names,
   * and the plans it lists. Where it did not, the index is built on the device from the
   * league's own table, and none of the advice is there to read.
   */
  readonly suggestions: boolean;
  /**
   * The board is built on the device from one season per member, as FPL counts them now: its
   * row of the week being played already holds that week's figures, and it is slow to arrive.
   * Otherwise the board is the one published with the capture, and the week's figures come
   * from the league's table read again after the deadline.
   */
  readonly liveBoard: boolean;
  /**
   * The advice service knows the league's members only as FPL's public teams: a compute
   * request names its member so, and the service reads that team's inputs itself.
   */
  readonly publicTeams: boolean;
}

/** What the site's own tree of a league it publishes holds. */
export const PUBLISHED_HOLDINGS: LeagueHoldings = {
  suggestions: true,
  liveBoard: false,
  publicTeams: false,
};

/**
 * One league's published tree, read through its own path. Every page reads through the
 * tree the league gate hands it, so no document of one league is ever read as another's.
 */
export interface LeagueTree {
  readonly league: LeagueRef;
  /** What the tree holds beyond the documents every league has. */
  readonly holds: LeagueHoldings;
  /**
   * The device's inputs for the capture the member's page shows (`source_snapshot_id`;
   * null, which names no table, where the page names none).
   */
  devicePlan(
    capture: string | null,
    options?: RequestOptions,
  ): Promise<LeagueViewEnvelope<DevicePlanDocument>>;
  members(): Promise<LeagueViewEnvelope<LeagueMembers>>;
  entrySquad(entryId: number): Promise<LeagueViewEnvelope<EntrySquad>>;
  entryAdvice(
    entryId: number,
    mode: AdviceStrategy,
    window: WindowSize,
    rivalEntryId?: number | null,
    options?: RequestOptions,
  ): Promise<LeagueViewEnvelope<EntryAdvice>>;
  entryAdviceEvidence(
    entryId: number,
    path: string,
    options?: RequestOptions,
  ): Promise<LeagueViewEnvelope<EntryAdvice>>;
  entryAdviceChip(
    entryId: number,
    path: string,
    chip: string,
    options?: RequestOptions,
  ): Promise<LeagueViewEnvelope<EntryAdvice>>;
  entryAdviceTop100(
    entryId: number,
    path: string,
    weight: number,
    word: boolean,
    options?: RequestOptions,
    target?: Top100Target,
  ): Promise<LeagueViewEnvelope<EntryAdvice>>;
  entryAdviceIndex(entryId: number): Promise<LeagueViewEnvelope<EntryAdviceIndex>>;
  scoreboard(): Promise<LeagueViewEnvelope<Scoreboard>>;
  /** A document outside the envelope shape, by its path under the tree: the history and the series. */
  raw(relative: string, options?: RequestOptions): Promise<unknown>;
}

/**
 * The example league is a development and test convenience. The guard is written so the
 * production build can prove the import unreachable: without it the fixture module was
 * emitted as a chunk no production page ever loads, and it still counted against the
 * bundle budget.
 */
async function mockModule() {
  if (!import.meta.env.DEV && import.meta.env.MODE !== "test") {
    throw new Error("Example league data is not bundled in production.");
  }
  return import("../../fixtures/league");
}

/**
 * The envelope, when the league its payload names is the tree's. A directory line that
 * points at another league's tree, or a tree that mixes leagues, would otherwise render
 * one league's table and advice under another league's address.
 */
function ownLeague<T>(envelope: LeagueViewEnvelope<T>, leagueId: number): LeagueViewEnvelope<T> {
  const payload: unknown = envelope.payload;
  if (payload && typeof payload === "object" && "league_id" in payload) {
    const named = (payload as { league_id?: unknown }).league_id;
    if (typeof named === "number" && named !== leagueId) {
      throw new LeagueDataError(`The document is league ${named}'s, not league ${leagueId}'s.`);
    }
  }
  return envelope;
}

/** The sha256 of the bytes as lower-case hex, or null where the browser offers no digest. */
async function sha256Hex(bytes: ArrayBuffer): Promise<string | null> {
  const subtle = globalThis.crypto?.subtle;
  if (!subtle) return null;
  const digest = new Uint8Array(await subtle.digest("SHA-256", bytes));
  return Array.from(digest, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/**
 * A capture's own table (`league_device_plan_v2`) as a directory line names it: read at its
 * digest as the version, held to that digest byte for byte, and to the table's contract.
 * Anything else (a missing or changed file, a browser without a digest, another shape)
 * reads as null, and a league's tree reads its own copy instead. An abort is not a
 * fallback, and neither is a read that ran out of time: the copy is on the same site, and a
 * second full deadline would double the member's wait.
 */
export async function loadDevicePlanTable(
  table: DevicePlanTableRef,
  options?: RequestOptions,
): Promise<LeagueViewEnvelope<DevicePlanDocument> | null> {
  try {
    const bytes = await fetchPublishedBytes(
      `${import.meta.env.BASE_URL}data/`,
      `${table.path}?v=${table.sha256}`,
      options,
    );
    if ((await sha256Hex(bytes)) !== table.sha256) return null;
    const envelope = assertEnvelope<unknown>(JSON.parse(new TextDecoder().decode(bytes)));
    const payload = envelope.payload;
    if (
      !isDevicePlanDocument(payload) ||
      payload.contract_version !== DEVICE_PLAN_TABLE_CONTRACT_VERSION
    ) {
      return null;
    }
    return envelope as LeagueViewEnvelope<DevicePlanDocument>;
  } catch (error) {
    options?.signal?.throwIfAborted();
    if (isTimeoutError(error)) throw error;
    return null;
  }
}

export function createLeagueTree(league: LeagueRef): LeagueTree {
  const base = `${import.meta.env.BASE_URL}data/${league.path}/`;
  async function read<T>(
    relative: string,
    options?: RequestOptions,
  ): Promise<LeagueViewEnvelope<T>> {
    const envelope = assertEnvelope<T>(await fetchPublishedJson(base, relative, options));
    return ownLeague(envelope, league.leagueId);
  }

  /**
   * Read the published document; fall back to the example one only in development, and only
   * when nothing is published.
   *
   * The gate used to be "development means examples", which was right while no league had
   * ever been published and wrong the day one was: a developer looking at the site saw a
   * league that does not exist, with players nobody owns, and had no way to reach the real
   * one short of a production build. Every disagreement between the producer and this side
   * (the file layout, the id space, our own missing row) survived because the surface a
   * developer actually looks at was showing fiction.
   *
   * Tests keep the examples unconditionally: they assert against fixture contents, and a
   * suite whose expectations depend on whether someone has run the producer locally is a
   * suite that fails for reasons unrelated to the change under test.
   */
  async function readOrExample<T>(
    relative: string,
    example: () => Promise<LeagueViewEnvelope<T>>,
    options?: RequestOptions,
  ): Promise<LeagueViewEnvelope<T>> {
    options?.signal?.throwIfAborted();
    if (import.meta.env.MODE === "test") return example();
    if (!import.meta.env.DEV) return read<T>(relative, options);
    try {
      return await read<T>(relative, options);
    } catch (error) {
      if (error instanceof LeagueDataMissing) return example();
      throw error;
    }
  }

  /**
   * The capture's own table, where the directory line names one for the member's capture
   * (`loadDevicePlanTable`). A table of another capture than the member's page reads as
   * null too: the directory was read before a later publish, and a browser may still keep
   * that table, while the copy is read as the tree is now.
   */
  async function loadCaptureTable(
    capture: string | null,
    options?: RequestOptions,
  ): Promise<LeagueViewEnvelope<DevicePlanDocument> | null> {
    const table = league.devicePlan;
    if (table === undefined || table.path.split("/")[1] !== capture) return null;
    return loadDevicePlanTable(table, options);
  }

  /**
   * The capture's table and rules for a solve on the member's own device: the capture's
   * own table where the directory names it for the member's capture, else the copy
   * published beside members.json by the same build; absent on a tree from before it,
   * which reads as `LeagueDataMissing`.
   * There is no example document: the page offers the device solve only where the
   * publisher wrote its inputs.
   */
  async function loadDevicePlan(
    capture: string | null,
    options?: RequestOptions,
  ): Promise<LeagueViewEnvelope<DevicePlanDocument>> {
    const shared = await loadCaptureTable(capture, options);
    if (shared !== null) return shared;
    const envelope = await read<unknown>("device-plan.json", options);
    if (
      !isDevicePlanDocument(envelope.payload) ||
      envelope.payload.contract_version !== DEVICE_PLAN_CONTRACT_VERSION
    ) {
      throw new LeagueDataError("The published device-plan document is not the expected shape.");
    }
    return envelope as LeagueViewEnvelope<DevicePlanDocument>;
  }

  async function loadLeagueMembers(): Promise<LeagueViewEnvelope<LeagueMembers>> {
    return assertMembers(
      await readOrExample<LeagueMembers>(
        "members.json",
        async () => (await mockModule()).mockLeagueMembersEnvelope,
      ),
    );
  }

  async function loadEntrySquad(entryId: number): Promise<LeagueViewEnvelope<EntrySquad>> {
    return assertSquad(
      await readOrExample<EntrySquad>(`entries/${entryId}.json`, async () => {
        const fixture = (await mockModule()).mockEntrySquadEnvelopes[entryId];
        if (!fixture) throw new LeagueDataError(`No example entry ${entryId}.`);
        return fixture;
      }),
      entryId,
    );
  }

  async function loadEntryAdvice(
    entryId: number,
    mode: AdviceStrategy,
    window: WindowSize,
    rivalEntryId: number | null = null,
    options?: RequestOptions,
  ): Promise<LeagueViewEnvelope<EntryAdvice>> {
    // A named rival reads the producer's per-rival file; without one, the plain path:
    // the baseline for saf-puan, the standings neighbour's copy for a rival strategy.
    const relative =
      rivalEntryId === null
        ? `advice/${entryId}/${mode}/${window}.json`
        : `advice/${entryId}/${mode}/${window}/vs-${rivalEntryId}.json`;
    return readOrExample<EntryAdvice>(
      relative,
      async () => (await mockModule()).mockEntryAdviceEnvelope(entryId, mode, window, rivalEntryId),
      options,
    );
  }

  /**
   * The manager's-word plan, read only at the path an index may name for this member: the
   * one-week pure-points plan with the club's word switched on. Any other path is refused
   * rather than fetched, so a malformed index cannot point the page at another document.
   */
  async function loadEntryAdviceEvidence(
    entryId: number,
    path: string,
    options?: RequestOptions,
  ): Promise<LeagueViewEnvelope<EntryAdvice>> {
    const expected = `advice/${entryId}/saf-puan/1/hoca-sozu.json`;
    if (path !== expected) {
      throw new LeagueDataError(`The manager's-word plan for ${entryId} is not at ${path}.`);
    }
    return readOrExample<EntryAdvice>(
      expected,
      async () => (await mockModule()).mockEntryAdviceEvidenceEnvelope(entryId),
      options,
    );
  }

  /**
   * A Top 100 weighted plan, read only at the one path the producer writes for this member,
   * weight and switch. Any other path is refused rather than fetched, so a malformed index
   * cannot point the page at another document.
   */
  /** A chosen chip's document, read only from the one path such a document may live at. */
  async function loadEntryAdviceChip(
    entryId: number,
    path: string,
    chip: string,
    options?: RequestOptions,
  ): Promise<LeagueViewEnvelope<EntryAdvice>> {
    if (!isMemberChip(chip)) {
      throw new LeagueDataError(`No chip document exists for ${chip}.`);
    }
    const expected = chipPath(entryId, chip);
    if (path !== expected) {
      throw new LeagueDataError(`The ${chip} plan for ${entryId} is not at ${path}.`);
    }
    return readOrExample<EntryAdvice>(
      expected,
      async () => (await mockModule()).mockEntryAdviceChipEnvelope(entryId, chip),
      options,
    );
  }

  async function loadEntryAdviceTop100(
    entryId: number,
    path: string,
    weight: number,
    word: boolean,
    options?: RequestOptions,
    target: Top100Target = { strategy: "saf-puan", window: 1, rivalEntryId: null },
  ): Promise<LeagueViewEnvelope<EntryAdvice>> {
    if (!isTop100Weight(weight) || weight === 0) {
      throw new LeagueDataError(`No Top 100 document exists for setting ${weight}.`);
    }
    if (![1, 3, 5].includes(target.window) || !/^[a-z][a-z0-9-]{0,63}$/.test(target.strategy)) {
      throw new LeagueDataError("No Top 100 document exists for that plan.");
    }
    const expected = top100TargetPath(entryId, target, weight, word);
    if (expected === null || path !== expected) {
      throw new LeagueDataError(`The Top 100 plan for ${entryId} is not at ${path}.`);
    }
    return readOrExample<EntryAdvice>(
      expected,
      async () => (await mockModule()).mockEntryAdviceTop100Envelope(entryId, weight, word, target),
      options,
    );
  }

  async function loadEntryAdviceIndex(
    entryId: number,
  ): Promise<LeagueViewEnvelope<EntryAdviceIndex>> {
    const envelope = await readOrExample<EntryAdviceIndex>(
      `advice/${entryId}/index.json`,
      async () => (await mockModule()).mockEntryAdviceIndex(entryId),
    );
    return assertAdviceIndex(envelope, entryId);
  }

  /**
   * The weekly scoreboard has no example: it is a real-data surface, and a page that showed
   * an invented league table while nothing was published would be the fiction the example
   * gate above was narrowed to avoid. Missing arrives as `LeagueDataMissing`, and the page
   * says "not published yet".
   */
  async function loadScoreboard(): Promise<LeagueViewEnvelope<Scoreboard>> {
    const envelope = await read<Scoreboard>("scoreboard.json");
    if (!Array.isArray(envelope.payload?.gameweeks))
      throw new LeagueDataError("Missing scoreboard weeks.");
    for (const week of envelope.payload.gameweeks) {
      const rows = [week.ours];
      for (const row of rows) {
        if (
          row?.net != null &&
          ![
            "named_eleven_no_autosubs",
            "official_autosub_captain_v2",
            "net",
            "source_average",
          ].includes(row.scoring_basis ?? "")
        ) {
          throw new LeagueDataError("A measured scoreboard row must name its scoring basis.");
        }
      }
    }
    return envelope;
  }

  /**
   * A document outside the envelope shape. A member's requested history is asked for only
   * when the site's index lists the member in this tree, or when the site has no index.
   */
  async function readRaw(relative: string, options?: RequestOptions): Promise<unknown> {
    const requested = requestedHistoryEntry(relative);
    if (
      requested !== null &&
      (await requestedHistoryListed(league.path, requested, options)) === false
    ) {
      throw new LeagueDataMissing(relative);
    }
    return fetchPublishedJson(base, relative, options);
  }

  return {
    league,
    holds: PUBLISHED_HOLDINGS,
    devicePlan: loadDevicePlan,
    members: loadLeagueMembers,
    entrySquad: loadEntrySquad,
    entryAdvice: loadEntryAdvice,
    entryAdviceEvidence: loadEntryAdviceEvidence,
    entryAdviceChip: loadEntryAdviceChip,
    entryAdviceTop100: loadEntryAdviceTop100,
    entryAdviceIndex: loadEntryAdviceIndex,
    scoreboard: loadScoreboard,
    raw: readRaw,
  };
}

/**
 * The league a visitor named, if the site publishes it: its directory entry, read as the
 * publication the pages will read. A number the directory does not list is unsupported.
 */
export async function lookupPublishedLeague(
  leagueId: number,
): Promise<{ status: "connected"; league: PublishedLeague } | { status: "unsupported" }> {
  if (!Number.isSafeInteger(leagueId) || leagueId <= 0) {
    throw new LeagueDataError("A positive league ID is required.");
  }
  const directory = await loadLeagueDirectory();
  const league = findLeague(directory, leagueId);
  if (league === null) return { status: "unsupported" };
  const envelope = assertMembers(
    assertEnvelope(
      (await fetchPublishedJson(
        `${import.meta.env.BASE_URL}data/${league.path}/`,
        "members.json",
      )) as LeagueViewEnvelope<LeagueMembers>,
    ),
  );
  const payload = envelope.payload;
  if (
    envelope.source_kind !== "live" ||
    !payload ||
    payload.league_id !== leagueId ||
    typeof payload.league_name !== "string" ||
    !payload.league_name.trim() ||
    typeof payload.season !== "string" ||
    !payload.season.trim() ||
    !Number.isSafeInteger(payload.gameweek) ||
    payload.gameweek <= 0 ||
    payload.public_after_deadline !== true ||
    !Array.isArray(payload.members) ||
    !payload.members.every(
      (member) =>
        member &&
        ((member.member_kind === "human" &&
          Number.isSafeInteger(member.entry_id) &&
          member.entry_id > 0) ||
          (member.member_kind === "system" && member.entry_id === null)),
    )
  ) {
    throw new LeagueDataError("The published public league record is invalid.");
  }
  return { status: "connected", league };
}
