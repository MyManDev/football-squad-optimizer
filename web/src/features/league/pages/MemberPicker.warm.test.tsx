import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES } from "../../../i18n/messages";
import { GAMES_ADDRESS } from "../../../lib/leagueAddresses";
import type { RosterEntry } from "../identity/useLeagueIdentity";
import { MemberPicker } from "./MemberPicker";

afterEach(cleanup);

const rows: RosterEntry[] = [
  { entryId: 101, managerName: "Deniz Aral", teamName: "Boğaz FC" },
  { entryId: 202, managerName: "Ece Kaya", teamName: "Kadıköy United" },
];

function draw(onWarm: (entry: RosterEntry) => void, onConfirm = vi.fn()) {
  const members = { status: "success", isPending: false, isError: false, refetch: vi.fn() };
  render(
    <QueryClientProvider client={new QueryClient()}>
      <LanguageProvider>
        <MemoryRouter>
          <MemberPicker
            members={members as never}
            rows={rows}
            onConfirm={onConfirm}
            onWarm={onWarm}
          />
        </MemoryRouter>
      </LanguageProvider>
    </QueryClientProvider>,
  );
  return onConfirm;
}

describe("the member picker's head", () => {
  it("leads to the games beside the question, before anybody is chosen", () => {
    draw(vi.fn());

    const games = screen.getByRole("link", { name: MESSAGES.tr.shell.games });
    expect(games).toHaveAttribute("href", GAMES_ADDRESS);
    // It stands in the question's line, above the list of names.
    expect(games.parentElement).toContainElement(screen.getByRole("heading", { level: 1 }));
  });
});

describe("the member picker's rows", () => {
  it("warm the member a finger lands on before the tap confirms them", () => {
    const warm = vi.fn();
    const confirm = draw(warm);
    const row = screen.getByRole("button", { name: /Ece Kaya/ });

    fireEvent.pointerDown(row);
    expect(warm).toHaveBeenCalledWith(rows[1]);
    expect(confirm).not.toHaveBeenCalled();

    fireEvent.click(row);
    expect(confirm).toHaveBeenCalledWith(rows[1]);
  });

  it("warm the member the focus reaches, as a keyboard moves down the list", () => {
    const warm = vi.fn();
    draw(warm);

    fireEvent.focus(screen.getByRole("button", { name: /Deniz Aral/ }));

    expect(warm).toHaveBeenCalledTimes(1);
    expect(warm).toHaveBeenCalledWith(rows[0]);
  });
});
