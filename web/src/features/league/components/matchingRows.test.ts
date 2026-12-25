import { describe, expect, it } from "vitest";

import { foldedName } from "../pages/memberSearch";
import { matchingRows } from "./matchingRows";

const rows = [
  { player: { position: "MID" as const, name: "Işık Demir", shortName: "Demir" } },
  { player: { position: "GK" as const, name: "Player 1", shortName: "Player 1" } },
  // A list that has no short name.
  { player: { position: "MID" as const, name: "Özgür Quill" } },
  {
    player: { position: "MID" as const, name: "Bruno Borges Fernandes", shortName: "B.Fernandes" },
  },
  { player: { position: "MID" as const, name: "Martin Ødegaard", shortName: "Ødegaard" } },
];
const names = (...asked: [Parameters<typeof matchingRows>[1], string]) =>
  matchingRows(rows, ...asked, foldedName).map((row) => row.player.name);

describe("the rows a position and a search leave", () => {
  it("are all of them, in their order, until something is chosen", () => {
    expect(names("all", "")).toEqual(rows.map((row) => row.player.name));
    expect(names("all", "  ")).toHaveLength(rows.length);
  });

  it("are those of the chosen position", () => {
    expect(names("GK", "")).toEqual(["Player 1"]);
    expect(names("DEF", "")).toEqual([]);
  });

  it("carry what is typed in either name, whatever the case or the letters' marks", () => {
    for (const typed of ["demir", " ISIK "]) expect(names("all", typed)).toEqual(["Işık Demir"]);
    expect(names("all", "OZGUR")).toEqual(["Özgür Quill"]);
    expect(names("GK", "demir")).toEqual([]);
  });

  it("carry every word typed, with other names between them", () => {
    for (const typed of ["bruno fernandes", "fernandes bruno", "b.fer"]) {
      expect(names("all", typed)).toEqual(["Bruno Borges Fernandes"]);
    }
    expect(names("all", "bruno demir")).toEqual([]);
    expect(names("all", "odegaard")).toEqual(["Martin Ødegaard"]);
  });
});
