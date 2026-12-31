import { readHistoryBank, type HistoryBank } from "./historyBank";

/**
 * The shipped bank, checked. The file is its own chunk, asked for only when the game opens:
 * the games page and every other page of the site load without it.
 */
export async function loadHistoryBank(): Promise<HistoryBank> {
  const file: { default: unknown } = await import("./questions.json");
  return readHistoryBank(file.default);
}
