/// <reference types="node" />
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { MESSAGES, type Language } from "../../../i18n/messages";
import { AS_A_CAVEAT, AS_A_CHANCE } from "../../../testSupport/honesty";
import { LLMOPT_COPY } from "./copy";

const LANGUAGES: readonly Language[] = ["en", "tr"];

// Keys that held only a caveat or a note about the method. None may come back.
const REMOVED = [
  "notProven",
  "priceUnproven",
  "comparisonScope",
  "scenarioHypothetical",
  "bankWitness",
] as const;

function strings(node: unknown, path: string, into: Map<string, string>) {
  if (typeof node === "string") into.set(path, node);
  else if (typeof node === "function") {
    const call = node as (...args: unknown[]) => unknown;
    into.set(path, String(call(...Array.from({ length: Math.max(call.length, 1) }, () => 1))));
  } else if (node && typeof node === "object")
    for (const [key, value] of Object.entries(node)) strings(value, `${path}.${key}`, into);
}

const page = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "LLMOptPage.tsx"), "utf8");

describe("the LLMOPT copy", () => {
  it.each(LANGUAGES)("carries none of the removed caveat keys in %s", (language) => {
    const copy = LLMOPT_COPY[language] as Record<string, unknown>;
    for (const key of REMOVED) expect(Object.keys(copy)).not.toContain(key);
  });

  it.each(LANGUAGES)("carries no caveat or chance wording in %s", (language) => {
    const texts = new Map<string, string>();
    strings(LLMOPT_COPY[language], language, texts);
    expect(texts.size).toBeGreaterThan(100);
    const offenders = [...texts]
      .filter(([, text]) => AS_A_CAVEAT.test(text) || AS_A_CHANCE.test(text))
      .map(([path, text]) => `${path}: ${text}`);
    expect(offenders).toEqual([]);
  });

  it("gives the heading from the copy in both languages", () => {
    for (const language of LANGUAGES) expect(LLMOPT_COPY[language].title).toBe("DecisionOPT");
    expect(page).not.toMatch(/"DecisionOPT"|>DecisionOPT</);
    expect(page).toContain("{copy.title}");
  });

  it.each(LANGUAGES)("names no chat, model, key or provider in %s", (language) => {
    const texts = new Map<string, string>();
    strings(LLMOPT_COPY[language], language, texts);
    const offenders = [...texts]
      .filter(([, text]) => /(chat|sohbet|model|API|anahtar|key|provider|sağlayıcı)/i.test(text))
      .map(([path, text]) => `${path}: ${text}`);
    expect(offenders).toEqual([]);
  });

  it("writes the week and the chips in Turkish as the rest of the site does", () => {
    const texts = new Map<string, string>();
    strings(LLMOPT_COPY.tr, "tr", texts);
    const offenders = [...texts]
      .filter(([, text]) => /\bGW\b|\bchip/i.test(text))
      .map(([path, text]) => `${path}: ${text}`);
    expect(offenders).toEqual([]);
    expect(LLMOPT_COPY.tr.weekOf(18)).toBe(MESSAGES.tr.common.gameweekShort(18));
    expect(LLMOPT_COPY.tr.rules.save_chips).toBe("Çipleri sakla");
  });

  it("keeps the English week as it was", () => {
    expect(LLMOPT_COPY.en.weekOf(18)).toBe("GW 18");
    expect(LLMOPT_COPY.en.week).toBe("GW");
  });

  it("keeps the same keys in both languages", () => {
    const keys = (language: Language) => {
      const texts = new Map<string, string>();
      strings(LLMOPT_COPY[language], "", texts);
      return [...texts.keys()].sort();
    };
    expect(keys("tr")).toEqual(keys("en"));
  });
});
