import { describe, expect, it } from "vitest";

import example from "../../../fixtures/half-time.json";
import { posterLines } from "./lines";
import type { HalfTimeMember } from "./report";

const gameweeks = [1, 2, 3, 4];
const base = example.payload.members[2] as HalfTimeMember;
const with_ = (changes: Partial<HalfTimeMember>): HalfTimeMember => ({ ...base, ...changes });
const tr = (changes: Partial<HalfTimeMember>) => posterLines(with_(changes), gameweeks, "tr");

describe("the sentence under a poster's figure", () => {
  it.each<[number[], string]>([
    [[4, 2, 1], "İlk yarının lideri sensin."],
    [[11, 9, 3], "11. başladın, 3. sıraya tırmandın."],
    [[1, 1, 4], "2 hafta liderdin."],
    [[1, 5, 5], "Bir hafta liderdin."],
    [[2, 3, 6], "2 hafta ilk üçteydin."],
    [[9, 12, 15], "9. sırayı gördün."],
  ])("says the best of the road %j", (places, line) => {
    expect(tr({ places }).road).toBe(line);
  });

  it("starts the road where the member did", () => {
    expect(tr({ places: [null, null, 8, 5] }).road).toBe("8. başladın, 5. sıraya tırmandın.");
  });

  it.each<[Partial<HalfTimeMember["best_week"]>, string]>([
    [{ place: 1 }, "O hafta ligin en iyisi sendin."],
    [{ place: 3 }, "O hafta ligde ilk üçteydin."],
    [{ place: 4, over_average: 11 }, "Lig ortalamasını 11 puan geçtin."],
    [{ place: 9, over_average: -1 }, "İlk yarının en güzel haftan buydu."],
  ])("says the best of the best week %j", (week, line) => {
    expect(tr({ best_week: { ...base.best_week, ...week } }).best).toBe(line);
  });

  it("finds the good in the hardest week", () => {
    const week = { gameweek: 2, points: 25, place: 12, over_average: -14 };
    const hardest = (changes: Partial<HalfTimeMember>) =>
      tr({ places: [9, 9, 9, 9], points: [50, 25, 30, 40], worst_week: week, ...changes }).hardest;
    expect(hardest({ places: [1, 1, 1, 1] })).toBe("O hafta bile liderdin.");
    expect(hardest({ worst_week: { ...week, place: 4 } })).toBe(
      "Bu puanla bile haftanın 4. sırasındaydın.",
    );
    expect(hardest({ points: [50, 25, 37, 40] })).toBe("Sonraki hafta 37 puanla döndün.");
    expect(hardest({})).toBe("Geride kaldı, önün açık.");
    // The half ends on it: there is no week after to speak of.
    expect(hardest({ worst_week: { ...week, gameweek: 4 } })).toBe("Geride kaldı, önün açık.");
  });

  it("says the best of the captains and of the bench", () => {
    const captain = (changes: Partial<HalfTimeMember["captain"]>) =>
      tr({ captain: { ...base.captain, place: 9, big_weeks: 0, ...changes } }).captain;
    expect(captain({ place: 1 })).toBe("Ligde kaptanı en iyi seçen sensin.");
    expect(captain({ place: 5 })).toBe("Kaptan puanında ligde 5. sıradasın.");
    expect(captain({ big_weeks: 3 })).toBe("3 hafta kaptanın 20 puanı buldu.");
    expect(captain({})).toBe("Kaptanın seni yarı yolda bırakmadı.");
    const bench = (place: number, points: number) =>
      tr({ bench: { ...base.bench, place, points } }).bench;
    expect(bench(1, 39)).toBe("Yedeğini ligde en iyi kullanan sensin.");
    expect(bench(4, 59)).toBe("Doğru on biri seçmeyi biliyorsun.");
    expect(bench(12, 135)).toBe("Yedeklerin bile puan topladı.");
    expect(bench(8, 96)).toBe("Kulüben de sağlamdı.");
  });

  it("names places as English does", () => {
    const road = (places: number[]) => posterLines(with_({ places }), gameweeks, "en").road;
    expect(road([21, 12])).toBe("You started 21st and climbed to 12th.");
    expect(road([23, 2])).toBe("You started 23rd and climbed to 2nd.");
    expect(road([11, 13])).toBe("You got as high as 11th.");
  });
});
