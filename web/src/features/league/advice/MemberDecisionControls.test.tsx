import { AS_A_CHANCE } from "../../../testSupport/honesty";
/**
 * The member's controls plan for the most points and name only the windows the producer
 * computed: one week, and three and five where this publish solved them. A window nobody
 * computed is shown disabled, never hidden. No strategy, rival or rule's pick is offered,
 * and a link that still names one shows the most-points plan for the window it asks.
 */

import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, useSearchParams } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import { mockEntryAdviceIndex } from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES } from "../../../i18n/messages";
import type { EntryAdviceIndex } from "../types";
import { MemberDecisionControls } from "./MemberDecisionControls";

afterEach(cleanup);

const ENTRY = 35249001;

function Selection() {
  const [params] = useSearchParams();
  return (
    <output data-testid="selection">
      {params.get("mode") ?? "-"}/{params.get("window") ?? "-"}/{params.get("rival") ?? "-"}
    </output>
  );
}

function renderControls(
  initial = `/league/352490/members/${ENTRY}`,
  index: EntryAdviceIndex | null = mockEntryAdviceIndex(ENTRY).payload,
  language: "tr" | "en" = "tr",
) {
  return render(
    <LanguageProvider initialLanguage={language}>
      <MemoryRouter initialEntries={[initial]}>
        <MemberDecisionControls entryId={ENTRY} index={index} />
        <Selection />
      </MemoryRouter>
    </LanguageProvider>,
  );
}

// The controls the member page no longer offers, worded as they were in each language: the
// strategy radios and their legend, the rule's label, the rival select, the typed rival entry
// and the game templates.
const REMOVED = {
  tr: {
    strategyLegend: "Strateji",
    strategies: ["En çok puan", "Farkı koru", "Farkı kapat"],
    ruleLabel: "Önerilen",
    rivalSelect: "Karşısında oynadığın üye",
    rivalEntry: "Başka bir üyenin takım numarası",
    rivalEntryButton: "Üyeyi seç",
    templates: "Oyun şablonları",
    templateName: "Bu kombinasyonu adlandır",
    templateSave: "Seçimi kaydet",
  },
  en: {
    strategyLegend: "Strategy",
    strategies: ["Most Points", "Hold the Gap", "Close the Gap"],
    ruleLabel: "Recommended",
    rivalSelect: "The member you are playing against",
    rivalEntry: "Another Member's Entry ID",
    rivalEntryButton: "Choose Member",
    templates: "Game Templates",
    templateName: "Name This Combination",
    templateSave: "Save Current",
  },
} as const;

describe("member decision controls", () => {
  it.each(["tr", "en"] as const)(
    "offers no strategy, rival, rule's label or template in %s, even where a link names a rival strategy",
    (language) => {
      const base = mockEntryAdviceIndex(ENTRY).payload;
      // The producer still pairs rivals and names a rule's pick; the page offers none of them.
      const index: EntryAdviceIndex = {
        ...base,
        suggested_strategy: {
          ...base.suggested_strategy!,
          strategy: "fark-yarat",
          band: "behind",
          points_ahead_of_rival: -140,
        },
      };
      const rival = base.rival_entry_ids.find((id) => id !== base.default_rival_entry_id)!;
      const { container } = render(
        <LanguageProvider initialLanguage={language}>
          <MemoryRouter
            initialEntries={[`/league/352490/members/${ENTRY}?mode=fark-yarat&rival=${rival}`]}
          >
            <MemberDecisionControls
              entryId={ENTRY}
              index={index}
              onDevice={{
                strategies: ["saf-puan"],
                windows: [1],
                top100Weights: [0],
              }}
            />
          </MemoryRouter>
        </LanguageProvider>,
      );
      const removed = REMOVED[language];
      expect(container.querySelectorAll('input[name="strategy"]')).toHaveLength(0);
      expect(screen.queryByRole("group", { name: removed.strategyLegend })).toBeNull();
      for (const name of removed.strategies) {
        expect(screen.queryByRole("radio", { name: new RegExp(name) })).toBeNull();
      }
      expect(screen.queryByText(removed.ruleLabel)).toBeNull();
      expect(screen.queryByRole("combobox")).toBeNull();
      expect(screen.queryByText(removed.rivalSelect)).toBeNull();
      expect(screen.queryByRole("textbox", { name: removed.rivalEntry })).toBeNull();
      expect(screen.queryByRole("button", { name: removed.rivalEntryButton })).toBeNull();
      expect(screen.queryByRole("group", { name: removed.templates })).toBeNull();
      expect(screen.queryByRole("textbox", { name: removed.templateName })).toBeNull();
      expect(screen.queryByRole("button", { name: removed.templateSave })).toBeNull();
    },
  );

  it("enables the windows the index lists for pure points, without a limits sentence", () => {
    renderControls();
    expect(screen.getByRole("radio", { name: /1 hafta/ })).toBeChecked();
    expect(screen.getByRole("radio", { name: /3 hafta/ })).toBeEnabled();
    expect(screen.getByRole("radio", { name: /5 hafta/ })).toBeEnabled();
    expect(
      screen.queryByText(/1\. hafta projeksiyonunu fikstür takvimi üzerinde tekrarlar/),
    ).toBeNull();

    fireEvent.click(screen.getByRole("radio", { name: /3 hafta/ }));
    expect(screen.getByTestId("selection").textContent).toBe("-/3/-");
  });

  it.each(["ortak-koru", "fark-yarat", "garantici", "agresif", "asiri-agresif", "made-up"])(
    "shows the most-points plan for the window an old link with mode=%s asks",
    (mode) => {
      const rival = mockEntryAdviceIndex(ENTRY).payload.default_rival_entry_id!;
      renderControls(`/league/352490/members/${ENTRY}?mode=${mode}&rival=${rival}&window=3`);
      expect(screen.getByText("şu an: En çok puan · 3 hafta")).toBeInTheDocument();
      expect(screen.getByRole("radio", { name: /3 hafta/ })).toBeChecked();
      for (const weeks of ["1 hafta", "3 hafta", "5 hafta"]) {
        expect(screen.getByRole("radio", { name: weeks })).toBeEnabled();
      }
    },
  );

  it("says nothing about a moved window when the index lists the one asked for", () => {
    renderControls(`/league/352490/members/${ENTRY}?window=5`);
    expect(screen.getByRole("radio", { name: /5 hafta/ })).toBeChecked();
    expect(screen.queryByText(/bu strateji için yayınlanmadı/)).toBeNull();
  });

  it.each([
    [
      "an index from before the windows existed",
      { ...mockEntryAdviceIndex(ENTRY).payload, windows: undefined },
    ],
    [
      "an index where a window did not solve",
      { ...mockEntryAdviceIndex(ENTRY).payload, windows: { "saf-puan": [1, 3] } },
    ],
  ] as const)("offers only the windows a publish solved: %s", (_name, index) => {
    renderControls(`/league/352490/members/${ENTRY}`, index as EntryAdviceIndex | null, "en");
    expect(screen.getByRole("radio", { name: /1 week/ })).toBeEnabled();
    expect(screen.getByRole("radio", { name: /5 weeks/ })).toBeDisabled();
    if (index?.windows?.["saf-puan"]?.includes(3)) {
      expect(screen.getByRole("radio", { name: /3 weeks/ })).toBeEnabled();
    } else {
      expect(screen.getByRole("radio", { name: /3 weeks/ })).toBeDisabled();
      expect(screen.queryByText(/only where this publish solved them/)).toBeNull();
    }
  });

  it("offers no window or setting when no index was published", () => {
    renderControls(`/league/352490/members/${ENTRY}`, null, "en");
    for (const radio of screen.getAllByRole("radio")) expect(radio).toBeDisabled();
    expect(screen.getByRole("checkbox")).toBeDisabled();
  });

  it("never shows a probability or a chance, in either language", () => {
    for (const language of ["tr", "en"] as const) {
      const copy = MESSAGES[language];
      for (const window of [1, 3, 5] as const) {
        const { container, unmount } = renderControls(
          `/league/352490/members/${ENTRY}?window=${window}`,
          undefined,
          language,
        );
        const text = container.textContent ?? "";
        // The plan's line is on the page for this sweep, not merely available to it.
        expect(text).toContain(
          copy.leagueMembers.planNow(
            `${copy.leagueMembers.strategies["saf-puan"].name} · ${copy.decision.week(window)}`,
          ),
        );
        expect(text).not.toMatch(AS_A_CHANCE);
        expect(text).not.toMatch(/chance of falling behind|geride kalma ihtimalini/i);
        unmount();
      }
    }
  });

  it("uses the approved plan aim without ranking the published expected-points figure", () => {
    // The approved name states an aim. The controls must not rank the published figure: the
    // solve also values the bench, while expected_own_points counts eleven plus captain.
    // On 2026-27 GW4, entry 3832237's plan publishes 46.5454 with a 7.1846 bench and its
    // ortak-koru plan publishes 46.7016 with a 4.3379 bench, both OPTIMAL and free of
    // hits. This guard preserves that distinction.
    const SUPERLATIVE = /highest|most expected|en yüksek|en iyi puan/i;
    for (const language of ["tr", "en"] as const) {
      const { name } = MESSAGES[language].leagueMembers.strategies["saf-puan"];
      expect(name.length).toBeGreaterThan(0);
      expect(name).not.toMatch(SUPERLATIVE);
      const { container, unmount } = renderControls(
        `/league/352490/members/${ENTRY}`,
        undefined,
        language,
      );
      const text = container.textContent ?? "";
      // The sweep has a subject: this is the copy the control actually renders.
      expect(text).toContain(name);
      expect(text).not.toMatch(SUPERLATIVE);
      unmount();
    }
  });

  // The owner's name for the plan's aim (#1005 Part D) and for its length, word for word in
  // both languages, with the three lengths the plan offers. That aim is the only one the page
  // names. The copy is pinned here rather than read back from MESSAGES, so a change to any of
  // them fails. No slug is spelled out, so the repository's slug counts stay as Part D
  // records them.
  it.each([
    [
      "tr",
      "En çok puan",
      "Plan süresi",
      "şu an: En çok puan · 1 hafta",
      ["1 hafta", "3 hafta", "5 hafta"],
    ],
    [
      "en",
      "Most Points",
      "Plan Length",
      "now: Most Points · 1 week",
      ["1 week", "3 weeks", "5 weeks"],
    ],
  ] as const)(
    "renders the approved plan aim and plan length names in %s",
    (language, aim, legend, now, lengths) => {
      const copy = MESSAGES[language].leagueMembers;
      expect(Object.values(copy.strategies).map(({ name }) => name)).toEqual([aim]);
      expect(copy.windowLegend).toBe(legend);
      renderControls(`/league/352490/members/${ENTRY}`, undefined, language);
      expect(screen.getByText(now)).toBeInTheDocument();
      const group = screen.getByRole("group", { name: legend });
      expect(within(group).getAllByRole("radio")).toHaveLength(lengths.length);
      for (const length of lengths) {
        expect(within(group).getByRole("radio", { name: length })).toBeInTheDocument();
      }
    },
  );

  it("renders the plan and the advanced part apart, and every input once without a part", () => {
    const count = (container: HTMLElement, name: string) =>
      container.querySelectorAll(`input[name="${name}"]`).length;
    const whole = renderControls(`/league/352490/members/${ENTRY}?window=3`);
    for (const name of ["window", "llm", "top100", "chip"]) {
      expect(count(whole.container, name), name).toBeGreaterThan(0);
    }
    const every = Object.fromEntries(
      ["window", "llm", "top100", "chip"].map((name) => [name, count(whole.container, name)]),
    );
    whole.unmount();

    const plan = render(
      <LanguageProvider initialLanguage="tr">
        <MemoryRouter initialEntries={[`/league/352490/members/${ENTRY}?window=3`]}>
          <MemberDecisionControls
            entryId={ENTRY}
            index={mockEntryAdviceIndex(ENTRY).payload}
            part="plan"
          />
        </MemoryRouter>
      </LanguageProvider>,
    );
    expect(count(plan.container, "window")).toBe(every.window);
    for (const name of ["llm", "top100", "chip"]) expect(count(plan.container, name)).toBe(0);
    // The plan names the choice it shows, the most points over the chosen window, in one
    // short line.
    expect(screen.getByRole("heading", { name: "Plan ayarları" })).toBeInTheDocument();
    expect(screen.getByText("şu an: En çok puan · 3 hafta")).toBeInTheDocument();
    plan.unmount();

    const advanced = render(
      <LanguageProvider initialLanguage="tr">
        <MemoryRouter initialEntries={[`/league/352490/members/${ENTRY}?window=3`]}>
          <MemberDecisionControls
            entryId={ENTRY}
            index={mockEntryAdviceIndex(ENTRY).payload}
            part="advanced"
          />
        </MemoryRouter>
      </LanguageProvider>,
    );
    for (const name of ["llm", "chip"]) {
      expect(count(advanced.container, name)).toBe(every[name]);
    }
    expect(count(advanced.container, "window")).toBe(0);
  });
});

describe("the device's statement beside the publish", () => {
  // A publish that solved pure points only: no rival strategy, no rival listed.
  const plainIndex: EntryAdviceIndex = {
    ...mockEntryAdviceIndex(ENTRY).payload,
    strategies: ["saf-puan"],
    windows: { "saf-puan": [1] },
    rival_entry_ids: [],
    default_rival_entry_id: null,
    computed: [],
    unavailable: [],
  };
  // A device menu: the publish wrote the device's inputs and listed no window it solved.
  const deviceIndex: EntryAdviceIndex = {
    ...plainIndex,
    menu: "device",
    windows: { "saf-puan": [] },
  };

  it("offers the one week the device solves where the publish listed no window", () => {
    render(
      <LanguageProvider initialLanguage="tr">
        <MemoryRouter initialEntries={[`/league/352490/members/${ENTRY}`]}>
          <MemberDecisionControls
            entryId={ENTRY}
            index={deviceIndex}
            onDevice={{
              strategies: ["saf-puan"],
              windows: [1],
              top100Weights: [0],
            }}
            part="plan"
          />
        </MemoryRouter>
      </LanguageProvider>,
    );
    expect(screen.getByRole("radio", { name: /1 hafta/ })).toBeEnabled();
    expect(screen.getByRole("radio", { name: /1 hafta/ })).toBeChecked();
    expect(screen.getByRole("radio", { name: /3 hafta/ })).toBeDisabled();
    expect(screen.getByRole("radio", { name: /5 hafta/ })).toBeDisabled();
  });

  it("offers the weights the device solves for the one-week pure-points plan", () => {
    render(
      <LanguageProvider initialLanguage="tr">
        <MemoryRouter initialEntries={[`/league/members/${ENTRY}`]}>
          <MemberDecisionControls
            entryId={ENTRY}
            index={plainIndex}
            onDevice={{
              strategies: ["saf-puan"],
              windows: [1],
              top100Weights: [0, 20],
            }}
            part="top100"
          />
        </MemoryRouter>
      </LanguageProvider>,
    );
    expect(screen.getByRole("radio", { name: /^20/ })).toBeEnabled();
    expect(screen.getByRole("radio", { name: /^50/ })).toBeDisabled();
  });

  it.each([
    [3, true],
    [5, false],
  ] as const)(
    "offers a device weight over %i weeks only where the device names that window",
    (window, offered) => {
      render(
        <LanguageProvider initialLanguage="tr">
          <MemoryRouter initialEntries={[`/league/members/${ENTRY}?window=${window}`]}>
            <MemberDecisionControls
              entryId={ENTRY}
              index={plainIndex}
              onDevice={{
                strategies: ["saf-puan"],
                windows: [1, 3, 5],
                top100Weights: [0, 20],
                top100Windows: [1, 3],
              }}
              part="top100"
            />
          </MemoryRouter>
        </LanguageProvider>,
      );
      const weight = screen.getByRole("radio", { name: /^20/ });
      if (offered) expect(weight).toBeEnabled();
      else expect(weight).toBeDisabled();
    },
  );

  it.each([
    [3, true],
    [5, false],
  ] as const)(
    "offers a device chip over %i weeks only where the device names that window",
    (window, offered) => {
      render(
        <LanguageProvider initialLanguage="tr">
          <MemoryRouter initialEntries={[`/league/members/${ENTRY}?window=${window}`]}>
            <MemberDecisionControls
              entryId={ENTRY}
              index={plainIndex}
              onDevice={{
                strategies: ["saf-puan"],
                windows: [1, 3, 5],
                top100Weights: [0],
                chips: ["bboost"],
                chipWindows: [1, 3],
              }}
              part="advanced"
            />
          </MemoryRouter>
        </LanguageProvider>,
      );
      const chip = screen.getByRole("radio", { name: "Bench Boost" });
      if (offered) expect(chip).toBeEnabled();
      else expect(chip).toBeDisabled();
      // A chip the member cannot play stays off whatever the window.
      expect(screen.getByRole("radio", { name: "Wildcard" })).toBeDisabled();
    },
  );

  it("offers nothing beyond the publish without the device's statement", () => {
    render(
      <LanguageProvider initialLanguage="tr">
        <MemoryRouter initialEntries={[`/league/352490/members/${ENTRY}`]}>
          <MemberDecisionControls entryId={ENTRY} index={deviceIndex} part="plan" />
        </MemoryRouter>
      </LanguageProvider>,
    );
    // The publish listed no window, so without the device none of the three is offered.
    const windows = screen.getAllByRole("radio");
    expect(windows).toHaveLength(3);
    for (const radio of windows) expect(radio).toBeDisabled();
  });
});
