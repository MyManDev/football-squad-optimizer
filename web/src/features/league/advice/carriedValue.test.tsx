import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import { mockEntryAdviceIndex, mockEntrySquadEnvelopes } from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { deviceComputable } from "../device/computable";
import { deviceSelection } from "../device/selection";
import { deviceRequestFor, memberSelection } from "../pages/memberSelection";
import type { EntryAdviceIndex, EntrySquad } from "../types";
import { CARRIED_CHOICES, carriedParameter, parseCarried } from "./carriedValue";
import { CARRIED_VALUE_COPY } from "./carriedValueCopy";
import { MemberDecisionControls } from "./MemberDecisionControls";

afterEach(cleanup);

const ENTRY = 35249001;
const SQUAD: EntrySquad = {
  ...mockEntrySquadEnvelopes[ENTRY]!.payload,
  source_snapshot_id: "device-menu-capture",
  gameweek: 7,
  device_plan: {
    held: [],
    bank_tenths: 0,
    free_transfers: 1,
    sell_tenths: {},
    top100_weights: [20],
  },
};
const DEVICE = deviceComputable(SQUAD)!;
const PUBLISHED: EntryAdviceIndex = { ...mockEntryAdviceIndex(ENTRY).payload, gameweek: 7 };

function resolve(query: string, index: EntryAdviceIndex | null = null) {
  return memberSelection({ squad: SQUAD, index, capabilities: null }).resolve(
    new URLSearchParams(query),
  );
}

describe("the kept-transfer value a link names", () => {
  it("is one point where the link names none", () => {
    expect(parseCarried(new URLSearchParams(""))).toEqual({ choice: 1, offered: true });
    expect(carriedParameter(1)).toBeNull();
  });

  it.each(CARRIED_CHOICES)("reads back the choice it writes: %s", (choice) => {
    const written = carriedParameter(choice);
    const params = new URLSearchParams(written === null ? "" : `banked=${written}`);
    expect(parseCarried(params)).toEqual({ choice, offered: true });
  });

  it.each(["4", "-1", "1.5", "auto", ""])("reads %j as the default, and says so", (raw) => {
    expect(parseCarried(new URLSearchParams(`banked=${raw}`))).toEqual({
      choice: 1,
      offered: false,
    });
  });
});

describe("the request the device is asked for", () => {
  it("names one point where the link names nothing", () => {
    const selected = resolve("");
    expect(selected.request.carriedValue).toBeUndefined();
    expect(deviceRequestFor(selected).carriedValue).toBe(1);
  });

  it.each([
    ["banked=0", 0],
    ["banked=3", 3],
    ["banked=model", "model"],
  ] as const)("names the link's choice: %s", (query, choice) => {
    const selected = resolve(query);
    expect(selected.path).toBeNull();
    expect(deviceRequestFor(selected).carriedValue).toBe(choice);
    expect(deviceSelection(deviceRequestFor(selected), SQUAD)).toEqual({ kind: "plain" });
  });

  it("keeps the default for a value the menu does not offer", () => {
    expect(deviceRequestFor(resolve("banked=9")).carriedValue).toBe(1);
  });

  it("rides beside a Top 100 weight and a longer window without changing either", () => {
    expect(deviceSelection(deviceRequestFor(resolve("banked=0&top100=20")), SQUAD)).toEqual({
      kind: "top100",
      weight: 20,
    });
    expect(resolve("banked=0&window=3").request.window).toBe(3);
  });

  it("is not read from a published answer, which was solved on the capture's own values", () => {
    const plain = memberSelection({ squad: SQUAD, index: PUBLISHED, capabilities: null }).resolve(
      new URLSearchParams("mode=saf-puan&window=1"),
    );
    const chosen = memberSelection({ squad: SQUAD, index: PUBLISHED, capabilities: null }).resolve(
      new URLSearchParams("mode=saf-puan&window=1&banked=0"),
    );
    if (plain.path !== null) {
      expect(chosen.status).toBe("not-listed");
      expect(chosen.path).toBeNull();
    }
    expect(chosen.request.carriedValue).toBe(0);
  });
});

describe("the kept-transfer control", () => {
  function Location() {
    return <output data-testid="location">{useLocation().search}</output>;
  }
  function mount(
    query: string,
    language: "tr" | "en" = "tr",
    device: typeof DEVICE | null = DEVICE,
  ) {
    render(
      <LanguageProvider initialLanguage={language}>
        <MemoryRouter initialEntries={[`/league/352490/members/${ENTRY}?${query}`]}>
          <MemberDecisionControls entryId={ENTRY} index={null} onDevice={device ?? undefined} />
          <Location />
        </MemoryRouter>
      </LanguageProvider>,
    );
    return Array.from(document.querySelectorAll<HTMLInputElement>('input[name="banked"]'));
  }
  const banked = () =>
    new URLSearchParams(screen.getByTestId("location").textContent!).get("banked");

  it.each(["tr", "en"] as const)(
    "offers the model and four values, one point chosen, in %s",
    (language) => {
      const options = mount("mode=saf-puan", language);
      expect(options.map((option) => option.value)).toEqual(["model", "0", "1", "2", "3"]);
      expect(options.filter((option) => option.checked).map((option) => option.value)).toEqual([
        "1",
      ]);
      expect(options.every((option) => !option.disabled)).toBe(true);
      const copy = CARRIED_VALUE_COPY[language];
      expect(screen.getByText(copy.legend)).toBeInTheDocument();
      expect(screen.getByText(copy.model)).toBeInTheDocument();
      expect(screen.getByText(copy.help)).toBeInTheDocument();
    },
  );

  it("writes the choice into the link, and takes it out again for the default", () => {
    const options = mount("mode=saf-puan");
    const pick = (value: string) => fireEvent.click(options.find((o) => o.value === value)!);
    pick("0");
    expect(banked()).toBe("0");
    pick("model");
    expect(banked()).toBe("model");
    pick("1");
    expect(banked()).toBeNull();
  });

  it("clears a value the menu does not offer when the default is pressed", () => {
    const options = mount("mode=saf-puan&banked=9");
    const one = options.find((option) => option.value === "1")!;
    expect(one).toBeChecked();
    fireEvent.click(one);
    expect(banked()).toBeNull();
  });

  it.each(["window=3", "window=5", "model=football"])(
    "is switched off where the device does not solve on it: %s",
    (query) => {
      const options = mount(`mode=saf-puan&${query}`);
      expect(options).toHaveLength(5);
      expect(options.every((option) => option.disabled)).toBe(true);
    },
  );

  it("is not shown where the device computes nothing", () => {
    expect(mount("mode=saf-puan", "tr", null)).toHaveLength(0);
  });
});
