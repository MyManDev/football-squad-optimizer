/**
 * Which members' requested histories the site publishes, by tree.
 *
 * `data/requested-histories.json` lists each tree by its path under `data/`
 * (`leagues/<league>` for a listed league, `public/<league>` for public teams) with the
 * members whose `history/requested/<entry>.json` it holds. The weekly run writes it from the
 * files on disk, so a tree asks for a member's requested history only when the index lists
 * the member, and a member who never asked costs no request that fails. A site published
 * before the index has none; the tree then asks for the member's file as it did before. An
 * index that cannot be read is treated the same way, so it never fails a read the member's
 * own file would have answered.
 */

import type { RequestOptions } from "../../data/request";
import { fetchPublishedJson } from "./publishedJson";

export const REQUESTED_HISTORY_INDEX = "requested-histories.json";
export const REQUESTED_HISTORY_INDEX_CONTRACT = "requested_history_index_v1";

const ENTRY_DOCUMENT = /^history\/requested\/([1-9][0-9]*)\.json$/;
/** A tree's path under `data/`, in the characters the league directory allows for one. */
const TREE_PATH = /^[A-Za-z0-9_-]+(?:\/[A-Za-z0-9_-]+)*$/;

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** The member whose requested history a tree-relative path names; null for any other document. */
export function requestedHistoryEntry(relative: string): number | null {
  const match = ENTRY_DOCUMENT.exec(relative);
  if (match === null) return null;
  const entryId = Number(match[1]);
  return Number.isSafeInteger(entryId) ? entryId : null;
}

/** Each tree's members, by the tree's path; null when the document is not the index. */
export function parseRequestedHistoryIndex(
  value: unknown,
): ReadonlyMap<string, ReadonlySet<number>> | null {
  if (!record(value) || value.contract_version !== REQUESTED_HISTORY_INDEX_CONTRACT) return null;
  if (!record(value.payload) || !Array.isArray(value.payload.trees)) return null;
  const trees = new Map<string, ReadonlySet<number>>();
  for (const row of value.payload.trees) {
    if (
      !record(row) ||
      typeof row.path !== "string" ||
      !TREE_PATH.test(row.path) ||
      trees.has(row.path) ||
      !Array.isArray(row.entry_ids)
    ) {
      return null;
    }
    const entries = new Set<number>();
    for (const entryId of row.entry_ids) {
      if (typeof entryId !== "number" || !Number.isSafeInteger(entryId) || entryId <= 0) {
        return null;
      }
      entries.add(entryId);
    }
    trees.set(row.path, entries);
  }
  return trees;
}

/**
 * Whether the tree at `treePath` (its path under `data/`) publishes `entryId`'s requested
 * history: false only when the site's index is read and does not list the member; null when
 * there is no readable index, and the member's own file answers.
 */
export async function requestedHistoryListed(
  treePath: string,
  entryId: number,
  options?: RequestOptions,
): Promise<boolean | null> {
  let value: unknown;
  try {
    value = await fetchPublishedJson(
      `${import.meta.env.BASE_URL}data/`,
      REQUESTED_HISTORY_INDEX,
      options,
    );
  } catch (error) {
    // A read the page cancelled stays cancelled; any other failure leaves the file to answer.
    if (options?.signal?.aborted) throw error;
    return null;
  }
  const trees = parseRequestedHistoryIndex(value);
  if (trees === null) return null;
  return trees.get(treePath)?.has(entryId) ?? false;
}
