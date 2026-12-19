import { describe, expect, it } from "vitest";
import quotes from "../../../docs/contracts/quote_withheld_corpus.json" with { type: "json" };
import words from "../../../docs/contracts/honesty_words.json" with { type: "json" };
import { QUOTE_WITHHELD } from "../features/league/advice/evidenceCopy";
import { AS_A_CAVEAT, AS_A_CHANCE } from "./honesty";

describe("the shared product-copy honesty guard", () => {
  it.each(Object.values(words.stems).flat())("rejects the committed stem %s", (stem) => {
    expect(stem).toMatch(AS_A_CHANCE);
  });

  it.each(Object.values(words.allowed).flat())("accepts the committed sentence %s", (copy) => {
    expect(copy).not.toMatch(AS_A_CHANCE);
  });

  it.each(["FPL oynama yüzdesi: %75", "FPL Playing Percentage: 75%"])(
    "accepts the chance of playing the game itself states: %s",
    (copy) => {
      expect(copy).not.toMatch(AS_A_CHANCE);
    },
  );
  it("still rejects a chance of playing that is not the game's figure", () => {
    expect("Oynama yüzdesi: %75").toMatch(AS_A_CHANCE);
    expect("oynama yüzdesi").toMatch(AS_A_CHANCE);
    expect("Playing percentage: 75%").toMatch(AS_A_CHANCE);
    expect("Playing chance: 75%").toMatch(AS_A_CHANCE);
  });
  it.each(["owned", "ownership", "sahipli"])("bounds the %s exception", (ownership) => {
    for (const distance of [0, 40, 41]) {
      const padding = "\n".repeat(distance);
      for (const copy of [`${ownership}${padding}%`, `%${padding}${ownership}`]) {
        expect(AS_A_CHANCE.test(copy)).toBe(distance > 40);
      }
    }
    expect(`12% ${ownership}, lower tail`).toMatch(AS_A_CHANCE);
  });

  it.each([
    "chance",
    "likelihood",
    "odds",
    "probability",
    "probabilities",
    "quantile",
    "spread",
    "percentage",
    "25%",
    "P(0.5)",
    "olasılık",
    "olasılığı",
    "olasılığını",
    "olasılıkla",
    "ihtimal",
    "ihtimali",
    "şans",
    "yüzde",
    "kantil",
    "yayılım",
  ])("rejects %s, including Turkish inflections", (word) => {
    expect(word).toMatch(AS_A_CHANCE);
  });

  // The three price and stat lines this guard was extended to catch, exactly as they were
  // rendered on the live site, in both languages.
  it.each([
    "P(behind) 32% → 18%",
    "P(geride) %46 → %27",
    "P(5+ ahead) 14% · cost 1.8 points",
    "P(5+ önde) %19 · maliyet 1,5 puan",
    "Lower 10% Tail 42.3",
    "Alt %10 Kuyruk 42,3",
    "Lower Tail: Not Evaluated",
    "Alt Kuyruk Değerlendirilmedi",
    "Aims to reduce the chance of falling behind in the league.",
    "Lig içinde geride kalma ihtimalini azaltmayı hedefler.",
  ])("rejects the copy that used to be published: %s", (line) => {
    expect(line).toMatch(AS_A_CHANCE);
  });

  // A bare per cent sign is still a violation on its own; only ownership wording excuses one.
  it.each(["32%", "%32", "90% [12%, 30%]", "yüzdesi", "yüzdelik"])(
    "rejects a per cent sign in no other company: %s",
    (line) => {
      expect(line).toMatch(AS_A_CHANCE);
    },
  );

  it.each([
    "Free Transfers: unknown",
    "Ücretsiz transfer: bilinmiyor",
    "No chip information",
    "Chip bilgisi yok",
    "Captain shortfall",
    "Kaptan açığı",
    "cost 1.8 points",
    "maliyet 1,5 puan",
    "No rival budget, no measured cost",
    "Rakip bütçesi yok, ölçülmüş maliyet yok",
  ])("accepts factual copy: %s", (copy) => {
    expect(copy).not.toMatch(AS_A_CHANCE);
  });

  // Ownership share is a fact the game publishes, so the per cent sign that carries it is not
  // a claim of ours. The exception is wording, not a list of blessed strings.
  it.each([
    "starters owned by 12% or less",
    "%12 veya daha az sahiplikli ilk 11 oyuncuları",
    "; the starting eleven averages 34% ownership",
    "; ilk on birin ortalama sahipliği %34",
  ])("accepts an ownership share: %s", (copy) => {
    expect(copy).not.toMatch(AS_A_CHANCE);
  });

  // "yüzden" means therefore and merely begins with the six letters of "yüzde".
  it.each([
    "İlk oyun haftasında kadro sıfırdan kurulur; bu yüzden yapılacak transfer yoktur.",
    "Bu yayın sıralamada bir komşu belirlemedi, o yüzden yerine bir rakip seçilmiyor.",
  ])("accepts the causal word yüzden: %s", (copy) => {
    expect(copy).not.toMatch(AS_A_CHANCE);
  });

  // "Kuyruk" is a distribution tail; "Kuyrukta" is the compute queue, and "detail" is English.
  it.each(["Kuyrukta", "Record Details", "This record does not provide enough plan detail."])(
    "accepts a word that merely contains one: %s",
    (copy) => {
      expect(copy).not.toMatch(AS_A_CHANCE);
    },
  );
});

// A quote is a third party's sentence, so the page holds it to its own wider list,
// `QUOTE_WITHHELD`, which the producer applies first as `QUOTE_WITHHELD_PATTERN`
// (src/squadopt/application/manager_words.py). Each side writes its pattern by hand;
// tests/unit/test_honesty_words.py holds the producer's to this same corpus.
describe("the quote rule, on the corpus the producer's test reads too", () => {
  it.each(quotes.withheld)("withholds %s", (quote) => {
    expect(quote).toMatch(QUOTE_WITHHELD);
  });

  it.each(quotes.shown)("shows %s", (quote) => {
    expect(quote).not.toMatch(QUOTE_WITHHELD);
  });
});

describe("the shared caveat guard", () => {
  it.each([
    "They do not prove that a member followed the suggestion.",
    "This alone does not establish an improvement.",
    "It is not directly comparable with official FPL scores.",
    "Üyenin öneriyi uyguladığını göstermez.",
    "Resmi FPL puanlarıyla birebir karşılaştırılamaz.",
    "Bu nedenle rekabetçi pencere yalnız yön gösterir.",
  ])("rejects %s", (copy) => {
    expect(copy).toMatch(AS_A_CAVEAT);
  });

  it.each([
    "The deadline of gameweek 6 passed on 10 Oct.",
    "No other member's squad is published for this week.",
    "Bu oyun haftasının son tarihi geçti.",
    "Bu hafta için başka bir üyenin kadrosu yayınlanmamış.",
    "Not yet: the recorded measurement calls for 60 more settled weeks.",
    // A device run that found no plan says so; that is a state, not a claim about a figure.
    "This device found no plan for this selection.",
  ])("accepts the plain state %s", (copy) => {
    expect(copy).not.toMatch(AS_A_CAVEAT);
  });
});
