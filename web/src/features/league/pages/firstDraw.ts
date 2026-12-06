/**
 * How long the member page's first draw waits (LeagueMemberPage), kept apart from the page so
 * the end-to-end specs can read it.
 */

/**
 * The longest the page's first draw waits, once the squad has arrived, for the other reads
 * that decide what stands above the decision; it then draws with whatever has arrived.
 */
export const FIRST_DRAW_WAIT_MS = 2_000;

/** Whether a read has not answered once yet, with a document or without one. */
export function unanswered(read: { isLoading: boolean; isFetched: boolean }): boolean {
  return read.isLoading && !read.isFetched;
}
