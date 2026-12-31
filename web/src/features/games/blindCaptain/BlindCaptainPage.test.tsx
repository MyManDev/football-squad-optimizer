/**
 * Kör Kaptan as a visitor plays it: the bank loading and failing, a card with no names on
 * it, the armband given and the names opening, the way on, the result with its three totals,
 * the shared line, the keys, and what the device remembers.
 */
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LanguageProvider } from "../../../i18n/LanguageProvider";
import type { Language } from "../../../i18n/messages";
import {
  sampleCard,
  sampleCardBank,
  sampleCardBankWithoutMinutes,
} from "../../../testSupport/captainCards";
import { GAMES_COPY } from "../gamesCopy";
import type { ShareBrowser } from "../plQuiz/shareResult";
import { BLIND_CAPTAIN_COPY } from "./blindCaptainCopy";
import { BlindCaptainPage } from "./BlindCaptainPage";
import { SEEN_STORAGE_KEY } from "./captainStorage";
import type { Card, CardBank } from "./cardBank";
import { bestPoints, captainPoints, isBest, roundTotals, verdictOf } from "./scoring";
import { shareLine } from "./shareText";

const TR = BLIND_CAPTAIN_COPY.tr;
const GAMES = GAMES_COPY.tr;

beforeEach(() => {
  vi.useFakeTimers();
  window.localStorage.clear();
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  window.localStorage.clear();
});

/** Lets a promise the page waits on answer, and the page draw what it brought. */
const settle = () => act(async () => void (await vi.advanceTimersByTimeAsync(0)));

/**
 * The page as the shell holds it. `arrived` is a visitor who came from another page of the
 * site, whose focus the shell has put on the page; without it the address was loaded cold.
 */
async function mount({
  language = "tr",
  bank = sampleCardBank(),
  load,
  browser,
  arrived = true,
}: {
  language?: Language;
  bank?: CardBank;
  load?: () => Promise<CardBank>;
  browser?: ShareBrowser;
  arrived?: boolean;
} = {}) {
  const read = load ?? (() => Promise.resolve(bank));
  render(
    <LanguageProvider initialLanguage={language}>
      <MemoryRouter initialEntries={["/games/blind-captain"]}>
        <main tabIndex={-1}>
          <BlindCaptainPage load={read} browser={browser} />
        </main>
      </MemoryRouter>
    </LanguageProvider>,
  );
  if (arrived) screen.getByRole("main").focus();
  await settle();
}

const ask = () => document.querySelector<HTMLElement>("[data-captain-card]")!;
/** The test bank's card that is open on the page. */
const openCard = (): Card => sampleCard(ask().getAttribute("data-captain-card")!);
const candidates = () =>
  within(screen.getByRole("list", { name: /Adaylar|Candidates/ })).getAllByRole("button");
const states = () => candidates().map((button) => button.getAttribute("data-state"));
const steps = () =>
  [...document.querySelectorAll(".steps li")].map((step) => step.getAttribute("data-step"));
const said = () =>
  screen
    .getAllByRole("status")
    .map((line) => line.textContent)
    .join("");
/** The captain's points so far, at the top right. */
const topScore = () => document.querySelector(".score")!.textContent;
const pick = (place: number) => fireEvent.click(candidates()[place]!);
const onward = (name: string = TR.next) => screen.getByRole("button", { name });

/** Plays the round to its result with the picks `choose` makes; returns the cards and picks. */
function playRound(choose: (card: Card, turn: number) => number) {
  const cards: Card[] = [];
  const picks: number[] = [];
  for (let turn = 0; turn < 5; turn += 1) {
    const card = openCard();
    const place = choose(card, turn);
    cards.push(card);
    picks.push(place);
    pick(place);
    fireEvent.click(onward(turn === 4 ? TR.seeResult : TR.next));
  }
  return { cards, picks };
}

/** The place of a card's best pick, and of one that is not. */
const bestOf = (card: Card) => card.candidates.findIndex((_, place) => isBest(card, place));
const worstOf = (card: Card) =>
  card.candidates.findIndex((one) => captainPoints(one) !== bestPoints(card));

describe("the bank on its way", () => {
  it("shows the site's loading state until the bank answers", async () => {
    let answer: (bank: CardBank) => void = () => undefined;
    const load = () => new Promise<CardBank>((resolve) => void (answer = resolve));
    await mount({ load });
    expect(screen.getByRole("status")).toHaveAttribute("aria-busy", "true");
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
    answer(sampleCardBank());
    await settle();
    expect(screen.getByRole("heading", { level: 1, name: GAMES.captainName })).toBeInTheDocument();
  });

  it("says a bank that cannot be read, and reads it again when asked", async () => {
    let fail = true;
    const load = vi.fn(() =>
      fail ? Promise.reject(new Error("offline")) : Promise.resolve(sampleCardBank()),
    );
    await mount({ load });
    expect(screen.getByText(TR.loadFailed)).toBeInTheDocument();
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: GAMES.retry }));
    await settle();
    expect(load).toHaveBeenCalledTimes(2);
    expect(candidates()).toHaveLength(3);
  });
});

describe.each(["tr", "en"] as const)("a card in %s", (language) => {
  const copy = BLIND_CAPTAIN_COPY[language];
  const games = GAMES_COPY[language];

  it("shows three unnamed candidates under the question, with the way back and no score", async () => {
    await mount({ language });
    expect(screen.getByRole("heading", { level: 1, name: games.captainName })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: new RegExp(games.back) })).toHaveAttribute(
      "href",
      "/games",
    );
    expect(topScore()).toBe(copy.pointsSoFar(0));
    expect(ask()).toHaveTextContent(copy.ask);
    expect(ask()).toHaveTextContent(copy.cardOf(1, 5));
    expect(screen.getByText(copy.foot)).toBeInTheDocument();
    expect(steps()).toEqual(["now", "ahead", "ahead", "ahead", "ahead"]);
    const card = openCard();
    const buttons = candidates();
    expect(buttons).toHaveLength(3);
    const page = screen.getByRole("main").textContent;
    card.candidates.forEach((one, place) => {
      const button = buttons[place]!;
      const letter = "ABC".charAt(place);
      expect(button.querySelector(".letter")).toHaveTextContent(letter);
      expect(button.querySelector(".pos")).toHaveTextContent(copy.positions[one.pos]);
      expect(button.querySelector(".venue")).toHaveTextContent(one.home ? copy.home : copy.away);
      expect(button.querySelector(".opp")).toHaveTextContent(copy.opponents[one.opp]);
      expect(button.querySelector(".formLabel")).toHaveTextContent(copy.lastFour);
      expect([...button.querySelectorAll(".bars b")].map((bar) => bar.textContent)).toEqual(
        one.form.map(String),
      );
      expect(button.querySelector(".facts")).toHaveTextContent(
        copy.goalsAssists(one.goals, one.assists),
      );
      expect(button).not.toHaveAttribute("aria-disabled");
      expect(button).toHaveAccessibleName(new RegExp(`^${copy.candidate(letter)}: `));
      // Nothing of who he is, or of what he went on to score, is on the page yet.
      expect(page).not.toContain(one.name);
      expect(page).not.toContain(one.club);
      expect(button.getAttribute("aria-label")).not.toContain(one.name);
    });
  });

  it("writes the share of minutes the reader's way", async () => {
    await mount({ language });
    const card = openCard();
    const shares = candidates().map((button) => button.querySelector(".facts")!.textContent);
    card.candidates.forEach((one, place) => {
      const share = language === "tr" ? `%${one.minutes}` : `${one.minutes}%`;
      expect(shares[place]).toContain(copy.minutes(share));
    });
  });
});

describe("a card from a bank without minutes", () => {
  it("shows no share of minutes on any candidate", async () => {
    await mount({ bank: sampleCardBankWithoutMinutes() });
    for (const button of candidates()) {
      expect(button.querySelector(".facts")!.children).toHaveLength(1);
      expect(button.textContent).not.toContain("Süre");
      expect(button.getAttribute("aria-label")).not.toContain("Süre");
    }
  });
});

describe("giving the armband", () => {
  it("opens the names, doubles the points and marks the best pick", async () => {
    await mount();
    const card = openCard();
    const place = worstOf(card);
    pick(place);
    const buttons = candidates();
    card.candidates.forEach((one, at) => {
      const button = buttons[at]!;
      expect(button.querySelector(".who b")).toHaveTextContent(one.name);
      expect(button.querySelector(".who")).toHaveTextContent(one.club);
      expect(button.querySelector(".earned strong")).toHaveTextContent(
        TR.captainPoints(one.points * 2),
      );
      expect(button).toHaveAttribute("aria-disabled", "true");
      expect(within(button).queryByText(TR.bestPick) !== null).toBe(isBest(card, at));
      expect(button.querySelector(".armband") !== null).toBe(at === place);
      expect(button.getAttribute("aria-label")).toContain(one.name);
    });
    expect(buttons[place]!.getAttribute("aria-label")).toContain(TR.yourPick);
    expect(states()).toEqual(
      card.candidates.map((_, at) => {
        if (isBest(card, at)) return "good";
        if (at !== place) return "dim";
        return verdictOf(card, at) === "near" ? "near" : "bad";
      }),
    );
    expect(screen.queryByText(TR.foot)).toBeNull();
    expect(screen.getByText(TR.gameweek(card.gw))).toBeInTheDocument();
    expect(topScore()).toBe(TR.pointsSoFar(card.candidates[place]!.points * 2));
    expect(steps()[0]).toBe(verdictOf(card, place));
    const best = card.candidates[bestOf(card)]!;
    expect(said()).toBe(
      TR.saidOther(
        card.candidates[place]!.name,
        card.candidates[place]!.points * 2,
        best.name,
        best.points * 2,
      ),
    );
    expect(onward()).toHaveFocus();
  });

  it("says a best pick as one", async () => {
    await mount();
    const card = openCard();
    const place = bestOf(card);
    pick(place);
    const mine = card.candidates[place]!;
    expect(said()).toBe(TR.saidBest(mine.name, mine.points * 2));
    expect(states()[place]).toBe("good");
    expect(steps()[0]).toBe("best");
  });

  it("takes one pick a card: a second press changes nothing", async () => {
    await mount();
    const card = openCard();
    pick(0);
    const before = states();
    pick(1);
    pick(2);
    expect(states()).toEqual(before);
    expect(candidates().filter((button) => button.querySelector(".armband"))).toHaveLength(1);
    expect(topScore()).toBe(TR.pointsSoFar(card.candidates[0]!.points * 2));
  });

  it("goes on to the next card with its names closed, and focus on its question", async () => {
    await mount();
    const first = openCard();
    pick(0);
    fireEvent.click(onward());
    const second = openCard();
    expect(second.id).not.toBe(first.id);
    expect(ask()).toHaveFocus();
    expect(ask()).toHaveTextContent(TR.cardOf(2, 5));
    expect(states()).toEqual([null, null, null]);
    expect(screen.getByText(TR.foot)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: TR.next })).toBeNull();
    for (const one of second.candidates) {
      expect(screen.getByRole("list", { name: TR.candidatesLabel }).textContent).not.toContain(
        one.club,
      );
    }
    expect(steps().slice(0, 2)).toEqual([verdictOf(first, 0), "now"]);
  });

  it("leaves focus where a cold load put it on the first card", async () => {
    await mount({ arrived: false });
    expect(document.body).toHaveFocus();
    pick(0);
    fireEvent.click(onward());
    expect(ask()).toHaveFocus();
  });
});

describe("the keyboard", () => {
  it("gives the armband on a digit or a letter, and goes on with Enter", async () => {
    await mount();
    const first = openCard();
    // Enter before a pick does nothing.
    fireEvent.keyDown(document.body, { key: "Enter" });
    expect(states()).toEqual([null, null, null]);
    fireEvent.keyDown(document.body, { key: "2" });
    expect(candidates()[1]!.querySelector(".armband")).not.toBeNull();
    fireEvent.keyDown(document.body, { key: "Enter" });
    expect(openCard().id).not.toBe(first.id);
    fireEvent.keyDown(document.body, { key: "c" });
    expect(candidates()[2]!.querySelector(".armband")).not.toBeNull();
  });

  it("leaves a key alone that is a shortcut, or Enter pressed on a control", async () => {
    await mount();
    fireEvent.keyDown(document.body, { key: "1", ctrlKey: true });
    expect(states()).toEqual([null, null, null]);
    pick(0);
    const card = openCard();
    fireEvent.keyDown(onward(), { key: "Enter" });
    expect(openCard().id).toBe(card.id);
  });
});

describe("the result", () => {
  it("shows the total over the most, the three totals and the five segments", async () => {
    await mount();
    // Best, worst, best, worst, best.
    const { cards, picks } = playRound((card, turn) =>
      turn % 2 === 0 ? bestOf(card) : worstOf(card),
    );
    const totals = roundTotals(cards, picks);
    const score = document.querySelector("[data-captain-score]")!;
    expect(score).toHaveTextContent(`${totals.total}/${totals.perfect}`);
    expect(score).toHaveFocus();
    expect(screen.getByText(GAMES.fullTime)).toBeInTheDocument();
    expect(topScore()).toBe(TR.pointsSoFar(totals.total));
    expect([...document.querySelectorAll(".sums li")].map((row) => row.textContent)).toEqual([
      `${TR.yourPicks}${totals.total}`,
      `${TR.alwaysBest}${totals.perfect}`,
      `${TR.alwaysForm}${totals.form}`,
    ]);
    expect(steps()).toEqual(cards.map((card, turn) => verdictOf(card, picks[turn]!)));
    expect(new Set(steps())).toContain("best");
    expect(screen.queryByRole("list", { name: TR.candidatesLabel })).toBeNull();
  });

  it("counts each card as seen once it is shown, and deals another round on Tekrar oyna", async () => {
    await mount();
    const kept = () =>
      JSON.parse(window.localStorage.getItem(SEEN_STORAGE_KEY) ?? "[]") as string[];
    expect(kept()).toEqual([openCard().id]);
    const { cards } = playRound(() => 0);
    expect(kept()).toEqual(cards.map((card) => card.id));
    fireEvent.click(screen.getByRole("button", { name: GAMES.playAgain }));
    // Two of the bank's seven were left unseen, fewer than a round: the bank starts over.
    expect(ask()).toHaveTextContent(TR.cardOf(1, 5));
    expect(topScore()).toBe(TR.pointsSoFar(0));
    expect(steps()).toEqual(["now", "ahead", "ahead", "ahead", "ahead"]);
    expect(kept()).toEqual([openCard().id]);
  });

  it("copies the round as a line where the browser has no share sheet", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    await mount({ browser: { clipboard: { writeText } } });
    const { cards, picks } = playRound((card, turn) => (turn < 3 ? bestOf(card) : worstOf(card)));
    const totals = roundTotals(cards, picks);
    fireEvent.click(screen.getByRole("button", { name: GAMES.share }));
    await settle();
    const line = shareLine(
      GAMES.captainName,
      totals.total,
      totals.perfect,
      cards.map((card, turn) => verdictOf(card, picks[turn]!)),
    );
    expect(writeText).toHaveBeenCalledWith(line);
    expect(line.startsWith(`Kör Kaptan · ${totals.total}/${totals.perfect} · 🟩🟩🟩`)).toBe(true);
    expect(screen.getByRole("button", { name: GAMES.copied })).toBeInTheDocument();
    act(() => void vi.advanceTimersByTime(2000));
    expect(screen.getByRole("button", { name: GAMES.share })).toBeInTheDocument();
  });

  it("hands the line to the share sheet where there is one", async () => {
    const share = vi.fn(() => Promise.resolve());
    await mount({ language: "en", browser: { share } });
    for (let turn = 0; turn < 5; turn += 1) {
      pick(0);
      fireEvent.click(
        onward(turn === 4 ? BLIND_CAPTAIN_COPY.en.seeResult : BLIND_CAPTAIN_COPY.en.next),
      );
    }
    fireEvent.click(screen.getByRole("button", { name: GAMES_COPY.en.share }));
    await settle();
    expect(share).toHaveBeenCalledTimes(1);
    const [{ text }] = share.mock.calls[0] as unknown as [{ text: string }];
    expect(text).toMatch(/^Blind Captain · -?\d+\/\d+ · [🟩🟨⬜]{5}\n/u);
  });
});

describe("a browser that refuses storage", () => {
  it("still plays a round", async () => {
    const refuse = () => {
      throw new DOMException("refused", "SecurityError");
    };
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(refuse);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(refuse);
    await mount();
    playRound(() => 1);
    expect(document.querySelector("[data-captain-score]")).not.toBeNull();
  });
});
