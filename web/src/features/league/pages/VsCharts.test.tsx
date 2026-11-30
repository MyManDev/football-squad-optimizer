/**
 * The bars of VS SQUADOPT: both drawn one to one at the width their place gives them, so
 * their text keeps its size on every screen; a label too long for its column on two lines;
 * every text in a step of the type scale.
 */

import { cleanup, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

import { MESSAGES } from "../../../i18n/messages";
import { DifferenceBars, NetBars } from "./VsCharts";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const PARTS = { captain: -4, transfers: 7, hits: 4, lineup: -2 };

function charts(language: "tr" | "en" = "tr") {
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
        parts={PARTS}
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

describe("the bars' stylesheet", () => {
  const css = readFileSync(join(__dirname, "VsCharts.module.css"), "utf-8");

  it("sets every text of the bars in a step of the type scale, none under the smallest", () => {
    const sizes = [...css.matchAll(/font-size:\s*([^;]+);/g)].map((match) => match[1]!.trim());
    expect(sizes.length).toBeGreaterThan(0);
    for (const size of sizes) expect(size).toMatch(/^var\(--step-(-[12]|\d)\)$/);
  });
});
