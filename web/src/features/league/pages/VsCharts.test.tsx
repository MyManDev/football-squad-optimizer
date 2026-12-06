/**
 * The bars of VS SQUADOPT: both drawn one to one at the width their place gives them, so
 * their text keeps its size on every screen; a label too long for its column on two lines;
 * every text in a step of the type scale. The week strip keeps its chosen week in view.
 */

import { act, cleanup, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

import { REDUCED_MOTION_QUERY } from "../../../design/motion";
import { MESSAGES } from "../../../i18n/messages";
import { DifferenceBars, NetBars, WeekStrip } from "./VsCharts";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const PARTS = { captain: -4, transfers: 7, hits: 4, lineup: -2 };

function charts(language: "tr" | "en" = "tr", parts = PARTS) {
  const copy = MESSAGES[language].vsSquadopt;
  const format = (value: number) => `${value > 0 ? "+" : ""}${value}`;
  return render(
    <>
      <NetBars
        suggested={40}
        actual={35}
        labels={{ squadopt: copy.squadopt, you: copy.you }}
        format={format}
      />
      <DifferenceBars
        parts={parts}
        labels={{
          captain: copy.captain,
          transfers: copy.transfers,
          hits: copy.hits,
          lineup: copy.lineup,
        }}
        format={format}
      />
    </>,
  );
}

/** A page that lays each chart's box out `width` pixels wide. */
function laidOut(width: number) {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(width);
}

const drawing = (svg: Element) => ({
  width: Number(svg.getAttribute("width")),
  viewBox: svg.getAttribute("viewBox")!.split(" ").map(Number),
});

describe("the bars", () => {
  it("are drawn one to one at the width their box gives them, both charts alike", () => {
    // A 360 px phone's content column.
    laidOut(328);
    charts();
    for (const id of ["vs-net-bars", "vs-difference-bars"]) {
      const { width, viewBox } = drawing(screen.getByTestId(id));
      expect(width).toBe(328);
      expect(viewBox[2]).toBe(width);
    }
  });

  it("leave the penalty bar out of a week nobody paid one in", () => {
    const copy = MESSAGES.tr.vsSquadopt;
    charts("tr", { ...PARTS, hits: 0 });
    const label = screen.getByTestId("vs-difference-bars").getAttribute("aria-label")!;
    expect(label).not.toContain(copy.hits);
    expect(label).toContain(copy.captain);
  });

  it("are drawn at a width of their own before the page is laid out", () => {
    charts();
    const { width, viewBox } = drawing(screen.getByTestId("vs-difference-bars"));
    expect(width).toBe(320);
    expect(viewBox[2]).toBe(width);
  });

  it.each([
    ["tr", ["Kadronun kalanı", "ve yedekler"]],
    ["en", ["Rest of the", "Squad and Bench"]],
  ] as const)(
    "put the longest label on two lines, broken nearest its middle, and the others on one, in %s",
    (language, lines) => {
      laidOut(328);
      const copy = MESSAGES[language].vsSquadopt;
      const { container } = charts(language);
      const labels = [...container.querySelectorAll("text")].filter(
        (text) => !/\d/.test(text.textContent ?? ""),
      );
      const split = labels.filter((text) => text.querySelectorAll("tspan").length > 0);
      expect(split).toHaveLength(1);
      expect([...split[0]!.querySelectorAll("tspan")].map((line) => line.textContent)).toEqual(
        lines,
      );
      expect(lines.join(" ")).toBe(copy.lineup);
      expect(
        labels.filter((text) => !split.includes(text)).map((text) => text.textContent),
      ).toEqual([copy.squadopt, copy.you, copy.captain, copy.transfers, copy.hits]);
    },
  );
});

describe("the week strip", () => {
  // Weeks 1 to 12, laid out as a 320 px phone lays them out: 36 px apiece, 4 px apart, in a
  // box 288 px wide at x 16, so the strip holds 476 px and scrolls at most 188.
  const WEEKS = Array.from({ length: 12 }, (_, index) => ({
    gameweek: index + 1,
    difference: index % 2 === 0 ? 5 : -3,
  }));
  const STEP = 40;
  const LEFT = 16;

  afterEach(() => {
    Reflect.deleteProperty(HTMLElement.prototype, "scrollTo");
  });

  function weekStrip(chosen: number, weeks = WEEKS) {
    const copy = MESSAGES.tr.suggestionHistory;
    return (
      <WeekStrip
        weeks={weeks}
        chosen={chosen}
        onSelect={() => {}}
        label={copy.week}
        weekName={copy.gameweek}
        format={String}
        noAdvice={copy.noAdvice}
      />
    );
  }

  /**
   * The strip laid out `width` px wide. Its scrollTo moves the weeks it holds; `resize` lays it
   * out at another width and tells it so, as a browser does when a phone turns.
   */
  function laidOutStrip(width: number) {
    let view = width;
    const watching = new Set<() => void>();
    vi.stubGlobal(
      "ResizeObserver",
      class {
        changed: () => void;
        constructor(changed: () => void) {
          this.changed = changed;
        }
        observe() {
          watching.add(this.changed);
          // The first notice a browser gives as soon as it watches an element.
          this.changed();
        }
        disconnect() {
          watching.delete(this.changed);
        }
      },
    );
    const isStrip = (element: Element) => element.getAttribute("data-testid") === "vs-week-strip";
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(function (
      this: HTMLElement,
    ) {
      return isStrip(this) ? view : 0;
    });
    vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockImplementation(function (
      this: HTMLElement,
    ) {
      return isStrip(this) ? this.children.length * STEP - 4 : 0;
    });
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
      this: HTMLElement,
    ) {
      if (isStrip(this)) return new DOMRect(LEFT, 0, view, 120);
      const strip = this.parentElement!;
      const index = [...strip.children].indexOf(this);
      return new DOMRect(LEFT + index * STEP - strip.scrollLeft, 0, 36, 120);
    });
    const scrollTo = vi.fn(function (this: HTMLElement, options: ScrollToOptions) {
      this.scrollLeft = options.left ?? 0;
    });
    Object.defineProperty(HTMLElement.prototype, "scrollTo", {
      configurable: true,
      writable: true,
      value: scrollTo,
    });
    const resize = (next: number) => {
      view = next;
      act(() => watching.forEach((changed) => changed()));
    };
    return { scrollTo, resize };
  }

  /** Whether the pressed week lies wholly inside the strip's box. */
  function chosenInside() {
    const box = screen.getByTestId("vs-week-strip").getBoundingClientRect();
    const week = screen.getByRole("button", { pressed: true }).getBoundingClientRect();
    return week.left >= box.left && week.right <= box.right;
  }

  it.each([
    [12, 188], // the latest, the default: the strip scrolled as far as it goes
    [6, 74], // a week in the middle: centred in the box
    [1, 0], // the first: the strip stays at its start
  ])("on a phone, opens at once with week %i inside its box, scrolled to %i px", (chosen, left) => {
    const { scrollTo } = laidOutStrip(288);
    render(weekStrip(chosen));
    expect(scrollTo).toHaveBeenCalledTimes(1);
    expect(scrollTo).toHaveBeenCalledWith({ left, behavior: "instant" });
    expect(chosenInside()).toBe(true);
  });

  it("glides to a later choice, and goes at once under reduced motion", () => {
    const { scrollTo } = laidOutStrip(288);
    const { rerender } = render(weekStrip(12));
    rerender(weekStrip(1));
    expect(scrollTo).toHaveBeenLastCalledWith({ left: 0, behavior: "smooth" });
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query === REDUCED_MOTION_QUERY }));
    rerender(weekStrip(6));
    expect(scrollTo).toHaveBeenLastCalledWith({ left: 74, behavior: "instant" });
    // The same week drawn again, as when the history is read anew, moves nothing.
    rerender(weekStrip(6));
    expect(scrollTo).toHaveBeenCalledTimes(3);
  });

  it("brings the chosen week back at once when a phone turns from landscape to portrait", () => {
    // In landscape every week fits, and the strip stays at its start.
    const { scrollTo, resize } = laidOutStrip(600);
    render(weekStrip(12));
    expect(scrollTo).not.toHaveBeenCalled();
    resize(288);
    expect(scrollTo).toHaveBeenCalledTimes(1);
    expect(scrollTo).toHaveBeenCalledWith({ left: 188, behavior: "instant" });
    expect(chosenInside()).toBe(true);
  });

  it("keeps a sideways scroll the viewer made while the chosen week stays wholly in the strip", () => {
    const { scrollTo, resize } = laidOutStrip(288);
    render(weekStrip(6));
    expect(scrollTo).toHaveBeenCalledTimes(1);
    const strip = screen.getByTestId("vs-week-strip");
    strip.scrollLeft = 150;
    resize(268);
    expect(scrollTo).toHaveBeenCalledTimes(1);
    expect(strip.scrollLeft).toBe(150);
    // Scrolled back to its start and then narrower, the strip holds only part of the week.
    strip.scrollLeft = 0;
    resize(200);
    expect(scrollTo).toHaveBeenCalledTimes(2);
    expect(scrollTo).toHaveBeenLastCalledWith({ left: 118, behavior: "instant" });
    expect(chosenInside()).toBe(true);
  });

  it("brings the chosen week back at once when earlier weeks are added before it", () => {
    const { scrollTo } = laidOutStrip(288);
    // Weeks 4 to 12 hold 356 px, so the strip scrolls at most 68.
    const { rerender } = render(weekStrip(12, WEEKS.slice(3)));
    expect(scrollTo).toHaveBeenLastCalledWith({ left: 68, behavior: "instant" });
    rerender(weekStrip(12));
    expect(scrollTo).toHaveBeenCalledTimes(2);
    expect(scrollTo).toHaveBeenLastCalledWith({ left: 188, behavior: "instant" });
    expect(chosenInside()).toBe(true);
  });

  it("moves nothing where every week fits", () => {
    const { scrollTo, resize } = laidOutStrip(600);
    const { rerender } = render(weekStrip(12));
    rerender(weekStrip(1));
    resize(520);
    expect(scrollTo).not.toHaveBeenCalled();
  });
});

describe("the bars' stylesheet", () => {
  const css = readFileSync(join(__dirname, "VsCharts.module.css"), "utf-8");

  it("sets every text of the bars in a step of the type scale, none under the smallest", () => {
    const sizes = [...css.matchAll(/font-size:\s*([^;]+);/g)].map((match) => match[1]!.trim());
    expect(sizes.length).toBeGreaterThan(0);
    for (const size of sizes) expect(size).toMatch(/^var\(--step-(-[12]|\d)\)$/);
  });
});
