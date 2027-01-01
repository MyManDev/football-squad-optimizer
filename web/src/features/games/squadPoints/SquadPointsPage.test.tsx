/**
 * KAÇ PUAN? as a visitor plays it: the bank loading and failing, a squad on its pitch with no
 * points on it, the guess moved by the slider, the buttons and the keys, the guess locked and
 * the points opening, the way on, the result with its squares and its average miss, the
 * shared line, and what the device remembers.
 */
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LanguageProvider } from "../../../i18n/LanguageProvider";
import type { Language } from "../../../i18n/messages";
import { sampleSquad, sampleSquadBank } from "../../../testSupport/squadBank";
import { GAMES_COPY } from "../gamesCopy";
import type { ShareBrowser } from "../plQuiz/shareResult";
import {
  earnedFor,
  isTopScorer,
  missOf,
  roundTotals,
  shownPoints,
  squadTotal,
  verdictFor,
} from "./scoring";
import { shareLine } from "./shareText";
import type { Squad, SquadBank } from "./squadBank";
import { SQUAD_POINTS_COPY } from "./squadPointsCopy";
import { SquadPointsPage } from "./SquadPointsPage";
import { GUESS_MAX, GUESS_MIN, GUESS_START } from "./squadRules";
import { SEEN_STORAGE_KEY } from "./squadStorage";

const TR = SQUAD_POINTS_COPY.tr;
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
  bank = sampleSquadBank(),
  load,
  browser,
  arrived = true,
  inert = false,
}: {
  language?: Language;
  bank?: SquadBank;
  load?: () => Promise<SquadBank>;
  browser?: ShareBrowser;
  arrived?: boolean;
  inert?: boolean;
} = {}) {
  const read = load ?? (() => Promise.resolve(bank));
  render(
    <LanguageProvider initialLanguage={language}>
      <MemoryRouter initialEntries={["/games/how-many-points"]}>
        <main tabIndex={-1} inert={inert}>
          <SquadPointsPage load={read} browser={browser} />
        </main>
      </MemoryRouter>
    </LanguageProvider>,
  );
  if (arrived) screen.getByRole("main", { hidden: true }).focus();
  await settle();
}

const head = () => document.querySelector<HTMLElement>("[data-squad]")!;
/** The test bank's squad that is open on the page. */
const openSquad = (): Squad => sampleSquad(head().getAttribute("data-squad")!);
const players = () => [...document.querySelectorAll<HTMLElement>("[data-player]")];
const slider = () => screen.getByRole<HTMLInputElement>("slider");
const digits = () => document.querySelector("[data-squad-guess] b")!.textContent;
const badges = () => players().map((player) => player.querySelector("strong")?.textContent);
const steps = () =>
  [...document.querySelectorAll(".steps li")].map((step) => step.getAttribute("data-step"));
const said = () =>
  screen
    .getAllByRole("status")
    .map((line) => line.textContent)
    .join("");
/** The points earned so far, at the top right. */
const topScore = () => document.querySelector(".score")!.textContent;
const setGuess = (value: number) => fireEvent.change(slider(), { target: { value: `${value}` } });
const lock = (name: string = TR.lock) => fireEvent.click(screen.getByRole("button", { name }));
const onward = (name: string = TR.next) => screen.getByRole("button", { name });

/** Plays the round to its result with the guesses `choose` makes; returns the squads and guesses. */
function playRound(choose: (squad: Squad, turn: number) => number) {
  const squads: Squad[] = [];
  const guesses: number[] = [];
  for (let turn = 0; turn < 5; turn += 1) {
    const squad = openSquad();
    const guess = choose(squad, turn);
    squads.push(squad);
    guesses.push(guess);
    setGuess(guess);
    lock();
    fireEvent.click(onward(turn === 4 ? TR.seeResult : TR.next));
  }
  return { squads, guesses };
}

/** A guess that misses the squad's total by `miss` points and still stands inside the slider. */
const offBy = (squad: Squad, miss: number) =>
  squadTotal(squad) + miss <= GUESS_MAX ? squadTotal(squad) + miss : squadTotal(squad) - miss;

describe("the bank on its way", () => {
  it("shows the site's loading state until the bank answers", async () => {
    let answer: (bank: SquadBank) => void = () => undefined;
    const load = () => new Promise<SquadBank>((resolve) => void (answer = resolve));
    await mount({ load });
    expect(screen.getByRole("status")).toHaveAttribute("aria-busy", "true");
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
    answer(sampleSquadBank());
    await settle();
    expect(screen.getByRole("heading", { level: 1, name: GAMES.pointsName })).toBeInTheDocument();
  });

  it("says a bank that cannot be read, and reads it again when asked", async () => {
    let fail = true;
    const load = vi.fn(() =>
      fail ? Promise.reject(new Error("offline")) : Promise.resolve(sampleSquadBank()),
    );
    await mount({ load });
    expect(screen.getByText(TR.loadFailed)).toBeInTheDocument();
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: GAMES.retry }));
    await settle();
    expect(load).toHaveBeenCalledTimes(2);
    expect(players()).toHaveLength(11);
  });
});

describe.each(["tr", "en"] as const)("a squad in %s", (language) => {
  const copy = SQUAD_POINTS_COPY[language];
  const games = GAMES_COPY[language];

  it("stands on its pitch by name, forwards first, with the gameweek, the formation and no points", async () => {
    await mount({ language });
    expect(screen.getByRole("heading", { level: 1, name: games.pointsName })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: new RegExp(games.back) })).toHaveAttribute(
      "href",
      "/games",
    );
    expect(topScore()).toBe(copy.pointsSoFar(0));
    expect(steps()).toEqual(["now", "ahead", "ahead", "ahead", "ahead"]);
    const squad = openSquad();
    const pitch = within(screen.getByRole("region", { name: copy.squadLabel }));
    expect(head()).toHaveTextContent(copy.squadOf(1, 5));
    expect(head()).toHaveTextContent(copy.gameweek(squad.gw));
    expect(head()).toHaveTextContent(copy.formation(squad.formation));
    expect(head().querySelector(".chip [aria-hidden]")).toHaveTextContent(squad.formation);
    // Four rows, each named, in the order the pitch is read: forwards down to the keeper.
    const rows = pitch.getAllByRole("list");
    expect(rows.map((row) => row.getAttribute("aria-label"))).toEqual([
      copy.rows.FWD,
      copy.rows.MID,
      copy.rows.DEF,
      copy.rows.GK,
    ]);
    const [defenders, midfielders, forwards] = squad.formation.split("-").map(Number);
    expect(rows.map((row) => within(row).getAllByRole("listitem").length)).toEqual([
      forwards,
      midfielders,
      defenders,
      1,
    ]);
    // Every player by his whole name, with his club and the club it met said, and no points yet.
    const shown = players();
    expect(shown).toHaveLength(11);
    squad.players.forEach((player, place) => {
      const item = shown[place]!;
      expect(item.querySelector(".plate")).toHaveTextContent(player.name);
      expect(item.querySelector(".visually-hidden")).toHaveTextContent(`, ${player.club}`);
      expect(player.opponents).toHaveLength(1);
      const [met] = player.opponents;
      const versus = item.querySelector("[data-versus]")!;
      // The club's letters after a picture of where: a house at home, a plane away.
      expect(versus.textContent).toBe(met!.club);
      expect(versus.querySelectorAll("[data-venue]")).toHaveLength(1);
      expect(versus.querySelector("[data-venue]")).toHaveAttribute(
        "data-venue",
        met!.home ? "home" : "away",
      );
      expect(versus.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
      expect(versus).toHaveAttribute("aria-hidden", "true");
      expect(item.querySelector(".visually-hidden")).toHaveTextContent(
        copy.versusSaid(met!.club, met!.home),
      );
      expect(item.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
      expect(item.querySelector("strong")).toBeNull();
      expect(item).not.toHaveAttribute("data-top");
      expect(item.querySelector("em")?.textContent).toBe(
        place === squad.captain ? copy.captainLetter : undefined,
      );
      expect(item.textContent!.includes(copy.captain)).toBe(place === squad.captain);
    });
    expect(screen.getByRole("main").textContent).not.toContain(copy.actual);
  });

  it("asks on a scoreboard with a slider from 20 to 120, two buttons and the way to lock", async () => {
    await mount({ language });
    const squad = openSquad();
    expect(screen.getByText(copy.ask(squad.gw))).toBeInTheDocument();
    expect(slider()).toHaveAccessibleName(copy.ask(squad.gw));
    expect(slider()).toHaveAttribute("type", "range");
    expect(slider()).toHaveAttribute("min", `${GUESS_MIN}`);
    expect(slider()).toHaveAttribute("max", `${GUESS_MAX}`);
    expect(slider()).toHaveAttribute("step", "1");
    expect(slider().value).toBe(`${GUESS_START}`);
    expect(slider()).toHaveAttribute("aria-valuetext", copy.guessValue(GUESS_START));
    expect(digits()).toBe(`${GUESS_START}`);
    expect(document.querySelector("[data-squad-guess]")).toHaveTextContent(copy.unit);
    expect(document.querySelector(".ends")).toHaveTextContent("2070120");
    expect(screen.getByRole("button", { name: copy.fewer })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: copy.more })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: copy.lock })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: copy.next })).toBeNull();
  });
});

describe("moving the guess", () => {
  it("follows the slider, in its digits and in what the slider says", async () => {
    await mount();
    setGuess(64);
    expect(digits()).toBe("64");
    expect(slider().value).toBe("64");
    expect(slider()).toHaveAttribute("aria-valuetext", TR.guessValue(64));
    expect(slider().style.getPropertyValue("--filled")).toBe("0.44");
  });

  it("moves a point at a time by the two buttons, and stops at the slider's ends", async () => {
    await mount();
    const fewer = screen.getByRole("button", { name: TR.fewer });
    const more = screen.getByRole("button", { name: TR.more });
    fireEvent.click(more);
    fireEvent.click(more);
    expect(digits()).toBe(`${GUESS_START + 2}`);
    fireEvent.click(fewer);
    expect(digits()).toBe(`${GUESS_START + 1}`);
    setGuess(GUESS_MAX);
    fireEvent.click(more);
    expect(digits()).toBe(`${GUESS_MAX}`);
    setGuess(GUESS_MIN);
    fireEvent.click(fewer);
    expect(digits()).toBe(`${GUESS_MIN}`);
  });
});

describe("locking the guess", () => {
  it("opens every player's points, the captain's doubled, and lights the squad's most", async () => {
    await mount();
    const squad = openSquad();
    setGuess(offBy(squad, 8));
    lock();
    expect(badges()).toEqual(squad.players.map((_, place) => `${shownPoints(squad, place)}`));
    const captain = players()[squad.captain]!;
    expect(captain.querySelector("strong")).toHaveTextContent(
      `${squad.players[squad.captain]!.points * 2}`,
    );
    players().forEach((item, place) => {
      expect(item.hasAttribute("data-top")).toBe(isTopScorer(squad, place));
      expect(item.querySelector(".visually-hidden")).toHaveTextContent(
        TR.playerPoints(shownPoints(squad, place)),
      );
    });
    expect(players().some((item) => item.hasAttribute("data-top"))).toBe(true);
  });

  it("shows the real total beside the guess, how far it missed and what it earned", async () => {
    await mount();
    const squad = openSquad();
    const guess = offBy(squad, 8);
    setGuess(guess);
    lock();
    const board = document.querySelector(".versus")!;
    expect(board).toHaveTextContent(`${TR.actual}${squadTotal(squad)}`);
    expect(board).toHaveTextContent(`${TR.yours}${guess}`);
    expect(document.querySelector("[data-squad-actual]")).toHaveTextContent(`${squadTotal(squad)}`);
    const line = document.querySelector("[data-squad-verdict]")!;
    expect(line).toHaveTextContent(`${TR.missed(8)} · ${TR.rungs[2]}${TR.earnedPill(2)}`);
    expect(line.querySelector("em")).toHaveTextContent("+2");
    expect(topScore()).toBe(TR.pointsSoFar(2));
    expect(steps()[0]).toBe("near");
    expect(said()).toBe(TR.saidMiss(squadTotal(squad), guess, 8, 2));
    // The slider and its buttons give way to the way on, which takes focus.
    expect(screen.queryByRole("slider")).toBeNull();
    expect(screen.queryByRole("button", { name: TR.lock })).toBeNull();
    expect(screen.queryByRole("button", { name: TR.more })).toBeNull();
    expect(onward()).toHaveFocus();
  });

  it("puts the meter's marker by how close the guess came", async () => {
    await mount();
    const squad = openSquad();
    setGuess(offBy(squad, 10));
    lock();
    const marker = document.querySelector<HTMLElement>(".meter span")!;
    expect(marker.style.getPropertyValue("--at")).toBe("0.25");
    expect(document.querySelector(".meter")).toHaveAttribute("aria-hidden", "true");
  });

  it("words each rung of the score, and a guess beyond them", async () => {
    await mount();
    const words: string[] = [];
    for (const [turn, miss] of [2, 5, 9, 14, 3].entries()) {
      setGuess(offBy(openSquad(), miss));
      lock();
      words.push(document.querySelector("[data-squad-verdict]")!.textContent);
      fireEvent.click(onward(turn === 4 ? TR.seeResult : TR.next));
    }
    expect(words).toEqual([
      `${TR.missed(2)} · ${TR.rungs[0]}+8`,
      `${TR.missed(5)} · ${TR.rungs[1]}+5`,
      `${TR.missed(9)} · ${TR.rungs[2]}+2`,
      `${TR.missed(14)} · ${TR.beyond}+0`,
      `${TR.missed(3)} · ${TR.rungs[0]}+8`,
    ]);
  });

  it("says an exact guess as one", async () => {
    await mount();
    const squad = openSquad();
    setGuess(squadTotal(squad));
    lock();
    const line = document.querySelector("[data-squad-verdict]")!;
    expect(line).toHaveTextContent(`${TR.exact}+10`);
    expect(line.textContent).toBe("Tam isabet!+10");
    expect(said()).toBe(TR.saidExact(squadTotal(squad), 10));
    expect(topScore()).toBe(TR.pointsSoFar(10));
    expect(steps()[0]).toBe("close");
    expect(document.querySelector<HTMLElement>(".meter span")!.style.getPropertyValue("--at")).toBe(
      "0.97",
    );
  });

  it("goes on to the next squad with its points closed, the guess back at the start and focus on the pitch", async () => {
    await mount();
    const first = openSquad();
    setGuess(offBy(first, 20));
    lock();
    fireEvent.click(onward());
    const second = openSquad();
    expect(second.id).not.toBe(first.id);
    expect(head()).toHaveFocus();
    expect(head()).toHaveTextContent(TR.squadOf(2, 5));
    expect(badges()).toEqual(Array.from({ length: 11 }, () => undefined));
    expect(digits()).toBe(`${GUESS_START}`);
    expect(slider().value).toBe(`${GUESS_START}`);
    expect(steps().slice(0, 2)).toEqual(["far", "now"]);
    expect(said()).toBe("");
  });

  it("leaves focus where a cold load put it on the first squad", async () => {
    await mount({ arrived: false });
    expect(document.body).toHaveFocus();
    lock();
    fireEvent.click(onward());
    expect(head()).toHaveFocus();
  });
});

describe("the keyboard", () => {
  it("moves the guess with the arrows and minus and plus, locks with Enter and goes on with Enter", async () => {
    await mount();
    const first = openSquad();
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    fireEvent.keyDown(document.body, { key: "+" });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    fireEvent.keyDown(document.body, { key: "ArrowLeft" });
    expect(digits()).toBe(`${GUESS_START + 2}`);
    fireEvent.keyDown(document.body, { key: "-" });
    expect(digits()).toBe(`${GUESS_START + 1}`);
    // The press that locks is taken whole: focus moves to the way on while the key is down,
    // and the browser must not go on to press that button with the same key.
    expect(fireEvent.keyDown(document.body, { key: "ArrowRight" })).toBe(true);
    expect(fireEvent.keyDown(document.body, { key: "ArrowLeft" })).toBe(true);
    expect(fireEvent.keyDown(document.body, { key: "Enter" })).toBe(false);
    expect(document.querySelector("[data-squad-actual]")).not.toBeNull();
    expect(openSquad().id).toBe(first.id);
    fireEvent.keyDown(document.body, { key: "Enter" });
    expect(openSquad().id).not.toBe(first.id);
    expect(steps()[0]).toBe(verdictFor(missOf(first, GUESS_START + 1)));
  });

  it("locks with Enter on the slider, whose arrows are the browser's own", async () => {
    await mount();
    setGuess(47);
    // An arrow pressed on the slider is not the page's to take: the browser moves it.
    fireEvent.keyDown(slider(), { key: "ArrowRight" });
    expect(digits()).toBe("47");
    fireEvent.keyDown(slider(), { key: "Enter" });
    expect(document.querySelector(".versus")).toHaveTextContent(`${TR.yours}47`);
  });

  it("leaves a key alone that is a shortcut, or Enter pressed on a button", async () => {
    await mount();
    fireEvent.keyDown(document.body, { key: "ArrowRight", ctrlKey: true });
    expect(digits()).toBe(`${GUESS_START}`);
    const more = screen.getByRole("button", { name: TR.more });
    fireEvent.keyDown(more, { key: "Enter" });
    expect(screen.queryByRole("slider")).not.toBeNull();
    lock();
    const squad = openSquad();
    fireEvent.keyDown(onward(), { key: "Enter" });
    expect(openSquad().id).toBe(squad.id);
  });

  it("takes no keys while the menu stands over the page", async () => {
    await mount({ inert: true });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    fireEvent.keyDown(document.body, { key: "Enter" });
    expect(digits()).toBe(`${GUESS_START}`);
    expect(document.querySelector("[data-squad-actual]")).toBeNull();
  });
});

describe("the result", () => {
  it("shows the points over fifty, a square a squad, the average miss and each squad's totals", async () => {
    await mount();
    // Exact, 3 off, 6 off, 10 off, 20 off: 10 + 8 + 5 + 2 + 0.
    const { squads, guesses } = playRound((squad, turn) => offBy(squad, [0, 3, 6, 10, 20][turn]!));
    const totals = roundTotals(squads, guesses);
    expect(totals).toEqual({ total: 25, best: 50, averageMiss: 7.8 });
    const score = document.querySelector("[data-squad-score]")!;
    expect(score).toHaveTextContent("25/50");
    expect(score).toHaveFocus();
    expect(screen.getByText(GAMES.fullTime)).toBeInTheDocument();
    expect(topScore()).toBe(TR.pointsSoFar(25));
    const squares = [...document.querySelectorAll(".squares li")];
    expect(squares.map((square) => square.getAttribute("data-step"))).toEqual([
      "close",
      "close",
      "near",
      "near",
      "far",
    ]);
    expect(squares.map((square) => square.textContent)).toEqual([
      `1: ${TR.steps.close}, +10`,
      `2: ${TR.steps.close}, +8`,
      `3: ${TR.steps.near}, +5`,
      `4: ${TR.steps.near}, +2`,
      `5: ${TR.steps.far}, +0`,
    ]);
    expect(screen.getByText(TR.averageMiss("7,8"))).toBeInTheDocument();
    const recap = within(screen.getByRole("list", { name: TR.recapLabel })).getAllByRole(
      "listitem",
    );
    expect(recap.map((row) => row.textContent)).toEqual(
      squads.map(
        (squad, turn) =>
          `${TR.gameweek(squad.gw)}${TR.actual} ${squadTotal(squad)} · ${TR.yours} ${guesses[turn]}`,
      ),
    );
    expect(screen.queryByRole("region", { name: TR.squadLabel })).toBeNull();
    expect(screen.queryByRole("slider")).toBeNull();
  });

  it("writes a whole average miss without a fraction, and the reader's way in English", async () => {
    await mount({ language: "en" });
    const en = SQUAD_POINTS_COPY.en;
    for (let turn = 0; turn < 5; turn += 1) {
      const squad = openSquad();
      setGuess(offBy(squad, turn === 0 ? 7 : 6));
      lock(en.lock);
      fireEvent.click(onward(turn === 4 ? en.seeResult : en.next));
    }
    // Misses 7, 6, 6, 6 and 6: 6.2 on average.
    expect(screen.getByText(en.averageMiss("6.2"))).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: GAMES_COPY.en.playAgain }));
    for (let turn = 0; turn < 5; turn += 1) {
      setGuess(offBy(openSquad(), 6));
      lock(en.lock);
      fireEvent.click(onward(turn === 4 ? en.seeResult : en.next));
    }
    expect(screen.getByText(en.averageMiss("6"))).toBeInTheDocument();
  });

  it("counts each squad as seen once it is shown, and deals another round on Tekrar oyna", async () => {
    await mount();
    const kept = () =>
      JSON.parse(window.localStorage.getItem(SEEN_STORAGE_KEY) ?? "[]") as string[];
    expect(kept()).toEqual([openSquad().id]);
    const { squads } = playRound(() => GUESS_START);
    expect(kept()).toEqual(squads.map((squad) => squad.id));
    fireEvent.click(screen.getByRole("button", { name: GAMES.playAgain }));
    // Two of the bank's seven were left unseen, fewer than a round: the bank starts over.
    expect(head()).toHaveTextContent(TR.squadOf(1, 5));
    expect(topScore()).toBe(TR.pointsSoFar(0));
    expect(steps()).toEqual(["now", "ahead", "ahead", "ahead", "ahead"]);
    expect(kept()).toEqual([openSquad().id]);
  });

  it("copies the round as a line where the browser has no share sheet", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    await mount({ browser: { clipboard: { writeText } } });
    const { squads, guesses } = playRound((squad, turn) => offBy(squad, [1, 8, 0, 30, 9][turn]!));
    const totals = roundTotals(squads, guesses);
    fireEvent.click(screen.getByRole("button", { name: GAMES.share }));
    await settle();
    const line = shareLine(
      TR.shareName,
      totals.total,
      totals.best,
      squads.map((squad, turn) => verdictFor(missOf(squad, guesses[turn]!))),
    );
    expect(writeText).toHaveBeenCalledWith(line);
    expect(line).toBe(
      "Kaç Puan? · 22/50 · 🟩🟨🟩🟥🟨\nsquadopt.mymandev.com/games/how-many-points",
    );
    expect(screen.getByRole("button", { name: GAMES.copied })).toBeInTheDocument();
    act(() => void vi.advanceTimersByTime(2000));
    expect(screen.getByRole("button", { name: GAMES.share })).toBeInTheDocument();
  });

  it("hands the line to the share sheet where there is one", async () => {
    const share = vi.fn(() => Promise.resolve());
    await mount({ language: "en", browser: { share } });
    const en = SQUAD_POINTS_COPY.en;
    for (let turn = 0; turn < 5; turn += 1) {
      lock(en.lock);
      fireEvent.click(onward(turn === 4 ? en.seeResult : en.next));
    }
    fireEvent.click(screen.getByRole("button", { name: GAMES_COPY.en.share }));
    await settle();
    expect(share).toHaveBeenCalledTimes(1);
    const [{ text }] = share.mock.calls[0] as unknown as [{ text: string }];
    expect(text).toMatch(/^How Many Points\? · \d+\/50 · [🟩🟨🟥]{5}\n/u);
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
    playRound(() => GUESS_START);
    expect(document.querySelector("[data-squad-score]")).not.toBeNull();
  });
});

describe("the points a guess earns", () => {
  it("are the ones the result adds up", async () => {
    await mount();
    const { squads, guesses } = playRound((squad) => (squadTotal(squad) > 60 ? 70 : 45));
    const earned = squads.map((squad, turn) => earnedFor(missOf(squad, guesses[turn]!)));
    expect(document.querySelector("[data-squad-score]")).toHaveTextContent(
      `${earned.reduce((sum, points) => sum + points, 0)}/50`,
    );
  });
});
