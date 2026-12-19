import words from "../../../docs/contracts/honesty_words.json" with { type: "json" };

// Only for product copy owned by the repository, never member-supplied names.
//
// The standing rule: no member-facing page or payload, in either language, publishes a
// probability, a percentage of a probability, a quantile, a spread, a likelihood, a chance
// or odds. Expected points, an expected gap against a named rival, overlap counts and a
// price in points are the whole of what may be published.
//
// Three alternations carry an exception, and all are written into the pattern rather than
// kept as a list of blessed strings:
//
//   yuzde   The Turkish "yüzde" is the numerical term "per cent", but "yüzden" (as in "bu
//           yüzden", meaning therefore) begins with the same six letters. The negative
//           lookahead excludes only that causal word, so "yüzdesi" and "yüzdelik" are still
//           caught. The game's own label for the chance of playing it states, "FPL oynama
//           yüzdesi" ("FPL Playing Percentage" in English), is the one other exception: the
//           owner asked for that figure as a percentage under that name on 2026-12-18
//           (docs/decisions.md). The stem preceded by any other words still matches.
//   percentage  The English stem keeps the same exception for that label's English form,
//           "FPL Playing Percentage", and only for it.
//   percent A per cent sign is a violation unless it quotes one of the game's own figures: an
//           ownership share, or the chance of playing FPL states for a player (the owner's
//           decision of 2026-12-18, docs/decisions.md). The game itself publishes both, so
//           quoting either is a fact rather than a claim of ours. The exception is spelled as
//           that figure's wording within forty characters on either side of the sign; a per
//           cent sign in any other company still matches. One
//           number on a member page stands outside this guard: a running job's share of work
//           solved (`jobPercent`, docs/decisions.md 2026-11-03). It is no chance of anything,
//           and it is formatted where it is drawn, so no catalogue carries a sign for it.
const GAME_FIGURES = "owned|ownership|sahipli|FPL oynama yüzdesi|FPL Playing Percentage";
const PERCENT_NOT_OWNERSHIP = `(?<!(?:${GAME_FIGURES})[\\s\\S]{0,40})%(?![\\s\\S]{0,40}(?:${GAME_FIGURES}))`;

function textStem(stem: string): string {
  const escaped = stem.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  if (stem === "tail" || stem === "kuyruk") return `\\b${escaped}\\b`;
  if (stem === "P(") return `\\b${escaped}`;
  if (stem === "yüzde") return `(?<!FPL oynama )${escaped}(?!n\\b)`;
  if (stem === "percentage") return `(?<!FPL Playing )${escaped}`;
  return escaped;
}

export const AS_A_CHANCE = new RegExp(
  [PERCENT_NOT_OWNERSHIP, ...Object.values(words.stems).flat().map(textStem)].join("|"),
  "i",
);

// The owner's rule beside it: no member-facing or public page, in either language, carries a
// caveat, a limit, a scope sentence, a "not built yet" sentence or a sentence about what a
// figure proves or does not prove. A plain state the member acts on (a deadline, a document
// that is not there) is not one of them. These are the phrasings the site has used for such
// sentences, so none of them can come back without a test going red; a new phrasing has to
// be added here when it is found.
export const AS_A_CAVEAT = new RegExp(
  [
    String.raw`\b(?:does|do) not (?:prove|establish)\b`,
    String.raw`\bnot directly comparable\b`,
    String.raw`\bdirectional only\b`,
    String.raw`\bbeing wired up\b`,
    String.raw`\bcannot replace the live\b`,
    String.raw`\bnot live advice\b`,
    String.raw`\bremains authoritative\b`,
    String.raw`\bdoes not run a new\b`,
    String.raw`\bis claimed here\b`,
    String.raw`\bresult is a diagnostic\b`,
    String.raw`\bthis alone does not\b`,
    "göstermez",
    "göstermiyor",
    "kanıtlamaz",
    "karşılaştırılamaz",
    "yön gösterir",
    "bağlanacak",
    "yerini alamaz",
    "canlı öneri değildir",
    "karar otoritesi",
    "optimizasyon çalıştırmaz",
    "iddia gösterilmiyor",
    "teşhis göstergesi",
  ].join("|"),
  "i",
);
