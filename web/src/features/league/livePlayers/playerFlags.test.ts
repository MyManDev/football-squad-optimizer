import { describe, expect, it } from "vitest";

import type { FplPlayer } from "../forwarder/documents";
import { availabilityShare, playerFlag } from "./playerFlags";

function player(row: Partial<FplPlayer>): FplPlayer {
  return {
    id: 1,
    code: 100001,
    status: "a",
    chance_of_playing_next_round: null,
    news: "",
    news_added: null,
    now_cost: 60,
    cost_change_event: 0,
    ...row,
  };
}

describe("the share of a player's points the capture's availability rule keeps", () => {
  it("reads a stated chance first, then the status", () => {
    expect(availabilityShare(player({ status: "d", chance_of_playing_next_round: 75 }))).toBe(0.75);
    expect(availabilityShare(player({ status: "d", chance_of_playing_next_round: 25 }))).toBe(0.25);
    // A stated chance takes precedence over the status, as the rule says.
    expect(availabilityShare(player({ status: "a", chance_of_playing_next_round: 50 }))).toBe(0.5);
    expect(availabilityShare(player({ status: "i", chance_of_playing_next_round: 100 }))).toBe(1);
    expect(availabilityShare(player({ status: "a" }))).toBe(1);
    expect(availabilityShare(player({ status: "d" }))).toBe(0.5);
    for (const status of ["i", "s", "u", "n"] as const) {
      expect(availabilityShare(player({ status }))).toBe(0);
    }
  });

  it("never goes below the rule's floor or above all of his points", () => {
    expect(availabilityShare(player({ status: "i", chance_of_playing_next_round: 0 }), 0.2)).toBe(
      0.2,
    );
    expect(availabilityShare(player({ status: "d", chance_of_playing_next_round: 75 }), 0.2)).toBe(
      0.75,
    );
  });
});

describe("a player's flag", () => {
  it("is nothing for a player whose points the rule keeps whole, whatever FPL writes", () => {
    expect(playerFlag(player({}), "tr")).toBeNull();
    expect(
      playerFlag(player({ chance_of_playing_next_round: 100, news: "Returned to training" }), "tr"),
    ).toBeNull();
  });

  it("names a doubt, its injury and its chance in words, never as a number", () => {
    const flag = playerFlag(
      player({
        status: "d",
        chance_of_playing_next_round: 75,
        news: "Knock - 75% chance of playing",
        news_added: "2026-12-17T15:30:05.764040Z",
      }),
      "tr",
    );
    expect(flag).toEqual({
      level: "doubt",
      word: "Şüpheli",
      reason: "Darbe",
      outlook: "Büyük ihtimalle oynar.",
      newsAt: "2026-12-17T15:30:05.764040Z",
    });
    expect(
      playerFlag(
        player({
          status: "d",
          chance_of_playing_next_round: 50,
          news: "Hamstring injury - 50% chance of playing",
        }),
        "tr",
      ),
    ).toMatchObject({
      reason: "Arka adale sakatlığı",
      outlook: "Oynayıp oynamayacağı belli değil.",
    });
    expect(
      playerFlag(
        player({
          status: "d",
          chance_of_playing_next_round: 25,
          news: "Illness - 25% chance of playing",
        }),
        "en",
      ),
    ).toMatchObject({ word: "Doubtful", reason: "Illness", outlook: "Unlikely to play." });
  });

  it("names a player out, his injury and when he is expected back", () => {
    expect(
      playerFlag(
        player({
          status: "i",
          chance_of_playing_next_round: 0,
          news: "Calf injury - Expected back 26 Dec",
        }),
        "tr",
      ),
    ).toMatchObject({
      level: "out",
      word: "Sakat",
      reason: "Baldır sakatlığı",
      outlook: "Beklenen dönüş: 26 Ara.",
    });
    expect(
      playerFlag(
        player({
          status: "i",
          chance_of_playing_next_round: 0,
          news: "Thigh injury - Unknown return date",
        }),
        "en",
      ),
    ).toMatchObject({
      word: "Injured",
      reason: "Thigh injury",
      outlook: "No return date yet.",
    });
  });

  it("names a suspension, a move away and a line in no known shape", () => {
    expect(
      playerFlag(
        player({ status: "s", chance_of_playing_next_round: 0, news: "Suspended until 28 Dec" }),
        "tr",
      ),
    ).toMatchObject({
      level: "out",
      word: "Cezalı",
      reason: null,
      outlook: "Ceza bitişi: 28 Ara.",
    });
    expect(
      playerFlag(
        player({
          status: "u",
          chance_of_playing_next_round: 0,
          news: "Has joined Al Hilal permanently",
        }),
        "tr",
      ),
    ).toMatchObject({ word: "Yok", outlook: "Takımdan ayrıldı: Al Hilal." });
    expect(
      playerFlag(
        player({
          status: "u",
          chance_of_playing_next_round: 0,
          news: "Has joined Leeds on loan until the end of the season",
        }),
        "en",
      ),
    ).toMatchObject({ word: "Unavailable", outlook: "On loan at Leeds." });
    const odd = playerFlag(
      player({
        status: "d",
        chance_of_playing_next_round: 75,
        news: "Late fitness test, 75% to start",
      }),
      "tr",
    );
    expect(odd?.reason).toBe("Late fitness test, to start");
    expect(odd?.outlook).toBe("Büyük ihtimalle oynar.");
  });

  it("writes no percentage anywhere, in either language", () => {
    const lines = [
      "Knock - 75% chance of playing",
      "Unspecified injury - 50% chance of playing",
      "Concussion - 25% chance of playing",
      "Ankle injury - Expected back 16 Jan",
      "Back injury - Unknown return date",
      "Suspended until 03 Jan",
      "Fitness 50%",
    ];
    for (const language of ["tr", "en"] as const) {
      for (const news of lines) {
        const flag = playerFlag(
          player({ status: "d", chance_of_playing_next_round: 50, news }),
          language,
        );
        expect(JSON.stringify(flag)).not.toMatch(/%|\d+ ?percent/i);
      }
    }
  });
});
