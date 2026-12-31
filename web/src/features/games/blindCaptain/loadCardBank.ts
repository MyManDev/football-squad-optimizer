import { readCardBank, type CardBank } from "./cardBank";

/**
 * The shipped bank, checked. The file is its own chunk, asked for only when the game opens:
 * the games page and every other page of the site load without it.
 */
export async function loadCardBank(): Promise<CardBank> {
  const file: { default: unknown } = await import("./cards.json");
  return readCardBank(file.default);
}
