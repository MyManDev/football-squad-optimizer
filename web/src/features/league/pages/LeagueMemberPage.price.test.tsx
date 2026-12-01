/**
 * What the price tag on a switched-on setting is allowed to say.
 *
 * The most-points plan has no price of its own; the manager's word and a Top 100 weight do.
 * A price tag is the difference between two solved plans: the most-points plan and the one
 * the setting changed. Where both proofs finished it is the cost, and the page states it as
 * one. Where only the priced plan's proof is missing, the producer publishes the price as a
 * ceiling, the most the setting can cost, and the page must state that instead, in both
 * languages. Where the most-points plan it is measured against is unproven, nothing bounds
 * the price and the page prints none. And because a constrained plan can never beat the
 * unconstrained one, no figure the page prints may read as a giveaway.
 */

import { cleanup, render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import {
  mockEntryAdviceEvidenceEnvelope,
  mockEntryAdviceIndex,
  mockEntryAdviceTop100Envelope,
  mockEntrySquadEnvelopes,
  mockLeagueMembersEnvelope,
} from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import type { Language } from "../../../i18n/messages";
import { TOP100_WEIGHTS, top100Path } from "../advice/top100";
import type { EntryAdvice, EntryAdviceIndex, LeagueViewEnvelope } from "../types";
import { LeagueMemberView } from "./LeagueMemberPage";
import { withLeague } from "../../../testSupport/league";

afterEach(cleanup);

const ENTRY = 35249001;
const WEIGHTS = TOP100_WEIGHTS.filter((weight) => weight !== 0);

/** This member's publish with the manager's word and the Top 100 menu both solved. */
const INDEX: EntryAdviceIndex = {
  ...mockEntryAdviceIndex(ENTRY).payload,
  evidence: {
    available: true,
    path: `advice/${ENTRY}/saf-puan/1/hoca-sozu.json`,
    applied_count: 1,
    source_kind: "synthetic_fixture",
    source_label: "club_news_v1.fixture.json",
    clubs_covered: ["Arsenal"],
    rule_version: "managers_word_rule_v1",
    binding: true,
  },
  top100: {
    available: true,
    published_weight: 0,
    weights: [...TOP100_WEIGHTS],
    paths: Object.fromEntries(WEIGHTS.map((w) => [String(w), top100Path(ENTRY, w, false)])),
    word_paths: Object.fromEntries(WEIGHTS.map((w) => [String(w), top100Path(ENTRY, w, true)])),
    unavailable: [],
  },
};

/** The link that opens the one-week most-points plan with the manager's word on. */
const WORD = "window=1&llm=on";

/**
 * The one-week most-points plan with the manager's word applied: the word kept one player
 * out of the eleven and so changed the plan. Both plans were proved, so the ceiling is the
 * price.
 */
function wordAdvice(overrides: Partial<EntryAdvice>): LeagueViewEnvelope<EntryAdvice> {
  const base = mockEntryAdviceEvidenceEnvelope(ENTRY);
  return {
    ...base,
    payload: {
      ...base.payload,
      expected_points_cost: 0.8,
      expected_points_cost_ceiling: 0.8,
      solver_status: "OPTIMAL",
      control_solver_status: "OPTIMAL",
      control_optimality_gap: 0,
      evidence: {
        ...base.payload.evidence!,
        clubs_covered: ["Arsenal"],
        binding: true,
        applied: [
          {
            player_id: 5001,
            name: "Kai Havertz",
            disposition: "stated_expected_absent",
            role: "not_starting",
            speaker: "manager",
            published_at_utc: "2026-09-11T14:00:00Z",
            published_precision: "instant",
            club: "Arsenal",
            source_url: "https://club.example/arsenal/news",
            fetched_at_utc: "2026-09-12T14:05:00Z",
            words: "Havertz will not travel.",
            words_status: "shown",
          },
        ],
      },
      ...overrides,
    },
  };
}

function renderText(
  language: Language,
  advice: LeagueViewEnvelope<EntryAdvice>,
  query: string,
): string {
  const { container, unmount } = render(
    <LanguageProvider initialLanguage={language}>
      <MemoryRouter initialEntries={[`/league/352490/members/${ENTRY}?${query}`]}>
        {withLeague(
          <LeagueMemberView
            squad={mockEntrySquadEnvelopes[ENTRY]}
            advice={advice}
            members={mockLeagueMembersEnvelope.payload.members}
            index={INDEX}
          />,
        )}
      </MemoryRouter>
    </LanguageProvider>,
  );
  const text = container.textContent ?? "";
  unmount();
  return text;
}

describe("a proven price reads as an exact cost", () => {
  it("states the cost with its figure, in English", () => {
    const text = renderText("en", wordAdvice({}), WORD);
    expect(text).toMatch(/Applying the club's word gives up ~0\.8 expected points\./);
    expect(text).not.toMatch(/gives up at most/);
  });

  it("states the cost with its figure, in Turkish", () => {
    const text = renderText("tr", wordAdvice({}), WORD);
    expect(text).toMatch(/Kulübün sözünü uygulamak ~0,8 beklenen puandan vazgeçmek demek\./);
    expect(text).not.toMatch(/en fazla [\d,.]+ beklenen puandan vazgeçmek demek/);
  });
});

describe("a price whose own plan is unproven reads as a ceiling", () => {
  // The producer's shape: the most-points plan it was priced against was proved, the plan
  // with the word applied was found, not proved, so the ceiling is the price itself and the
  // page states it as the most the setting can cost.
  const found = wordAdvice({
    solver_status: "FEASIBLE",
    optimality_gap: 1.1,
    control_solver_status: "OPTIMAL",
    control_optimality_gap: 0,
    expected_points_cost: 2.3,
    expected_points_cost_ceiling: 2.3,
  });

  it("states the most it can cost, in English", () => {
    const text = renderText("en", found, WORD);
    expect(text).toMatch(/Applying the club's word gives up at most 2\.3 expected points\./);
    expect(text).not.toMatch(/gives up ~2\.3/);
  });

  it("states the most it can cost, in Turkish", () => {
    const text = renderText("tr", found, WORD);
    expect(text).toMatch(
      /Kulübün sözünü uygulamak en fazla 2,3 beklenen puandan vazgeçmek demek\./,
    );
    expect(text).not.toMatch(/~2,3 beklenen puandan vazgeçmek demek/);
  });

  it("says nothing about the proof behind the plan", () => {
    const en = renderText("en", found, WORD);
    expect(en).toContain("Your Gameweek");
    expect(en).not.toMatch(/This is the best plan the search found/);
    const tr = renderText("tr", found, WORD);
    expect(tr).toContain("Bu haftaki kadron");
    expect(tr).not.toMatch(/aramanın bulduğu en iyi plan/);
  });
});

describe("a price against an unproven most-points plan is not printed", () => {
  // The control's bound is on the planner's objective, not on points, so no figure
  // bounds the price. The producer publishes no ceiling; a document from before that
  // rule carries one, and the page prints neither it nor the difference.
  const older = wordAdvice({
    control_solver_status: "FEASIBLE",
    control_optimality_gap: 1.5,
    expected_points_cost: 0.8,
    expected_points_cost_ceiling: 2.3,
  });

  it("prints no figure for the setting, and no explanation, in English", () => {
    const text = renderText("en", older, WORD);
    expect(text).toContain("Your Gameweek");
    expect(text).not.toMatch(/gives up/);
    expect(text).not.toMatch(/2\.3/);
    expect(text).not.toMatch(/it bounds no price and no price is stated/);
    expect(text).not.toMatch(/planner objective/);
  });

  it("prints no figure for the setting, and no explanation, in Turkish", () => {
    const text = renderText("tr", older, WORD);
    expect(text).toContain("Bu haftaki kadron");
    expect(text).not.toMatch(/beklenen puandan vazgeç/);
    expect(text).not.toMatch(/2,3/);
    expect(text).not.toMatch(/bu yüzden fiyat belirtilmiyor/);
    expect(text).not.toMatch(/planlayıcı amaç değeri/);
  });
});

describe("no price is ever rendered as a giveaway", () => {
  // A minus sign in front of a points figure would read as a setting handing points out,
  // which no constrained plan can do. The producer cannot publish one on this path; the
  // page refuses to print one whatever it is handed, and prints no price in its place.
  const PRICE = /gives? up|beklenen puandan vazgeç|mal olurdu/;
  const negative = { expected_points_cost: -2, expected_points_cost_ceiling: -2 };
  const weighted = (word: boolean): LeagueViewEnvelope<EntryAdvice> => {
    const base = mockEntryAdviceTop100Envelope(ENTRY, 20, word);
    return {
      ...base,
      payload: { ...base.payload, ...negative, top100: { ...base.payload.top100!, changed: true } },
    };
  };
  const settings = [
    ["the manager's word", wordAdvice(negative), WORD],
    ["a Top 100 weight", weighted(false), "window=1&top100=20"],
    ["the word and a Top 100 weight together", weighted(true), "window=1&top100=20&llm=on"],
  ] as const;

  for (const language of ["en", "tr"] as const) {
    for (const [setting, advice, query] of settings) {
      it(`prints no price at all rather than a negative one for ${setting} (${language})`, () => {
        const text = renderText(language, advice, query);
        expect(text).toContain(language === "en" ? "Your Gameweek" : "Bu haftaki kadron");
        expect(text).not.toMatch(PRICE);
        expect(text).not.toMatch(/[-−]2[.,]0/);
      });
    }
  }

  it("prints no price when a plan is unproven and carries no measured ceiling", () => {
    // Either plan unproven: the most-points plan the price is measured against, or the
    // plan with the word applied.
    for (const unproven of [
      { control_solver_status: "FEASIBLE", control_optimality_gap: 1.5 },
      { solver_status: "FEASIBLE", optimality_gap: 1.5 },
    ] as const) {
      const legacy = wordAdvice(unproven);
      delete (legacy.payload as { expected_points_cost_ceiling?: number })
        .expected_points_cost_ceiling;
      const text = renderText("en", legacy, WORD);
      expect(text).toContain("Your Gameweek");
      expect(text).not.toMatch(/gives up/);
      expect(text).not.toMatch(/no price is stated/);
    }
  });
});
