import { readSquadBank, type SquadBank } from "./squadBank";

/**
 * The shipped bank, checked. The file is its own chunk, asked for only when the game opens:
 * the games page and every other page of the site load without it.
 */
export async function loadSquadBank(): Promise<SquadBank> {
  const file: { default: unknown } = await import("./squads.json");
  return readSquadBank(file.default);
}
