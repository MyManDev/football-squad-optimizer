import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { MESSAGES } from "../../../i18n/messages";
import { TEST_WEEK } from "../../../testSupport/liveWeek";
import { openPlayedReview } from "../../../testSupport/playedReview";
import { LeagueMemberHistoryPage } from "./LeagueMemberHistoryPage";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const copy = MESSAGES.en.suggestionHistory;
const open = (scenario: Parameters<typeof openPlayedReview>[1]) =>
  openPlayedReview(<LeagueMemberHistoryPage />, scenario);

it.each(["played", "recorded"] as const)(
  "scores both elevens and their own hits for %s advice",
  async (scenario) => {
    const reads = open(scenario);
    const mark = await screen.findByText(MESSAGES.en.leagueMembers.liveWeek);
    const current = within(mark.closest("tr")!);
    expect(current.getByRole("button")).toHaveTextContent(
      MESSAGES.en.common.gameweekShort(TEST_WEEK),
    );
    expect(current.getAllByRole("cell").map((cell) => cell.textContent)).toEqual([
      "11.0",
      "9.0",
      "+2.0",
      "0.0",
    ]);
    for (const read of [reads.indexRead, reads.adviceRead])
      expect(read).toHaveBeenCalledTimes(scenario === "recorded" ? 0 : 1);
    expect(reads.readBundle).toHaveBeenCalledOnce();
    expect(reads.readLive).toHaveBeenCalledOnce();
    expect(reads.network).not.toHaveBeenCalled();
  },
);

it.each(["open", "later", "wrong", "failed"] as const)(
  "keeps the published week and totals for %s",
  async (scenario) => {
    const reads = open(scenario);
    if (scenario === "wrong" || scenario === "failed") {
      await waitFor(() => expect(reads.readBundle).toHaveBeenCalledOnce());
      await waitFor(() => expect(reads.client.isFetching()).toBe(0));
      expect(reads.readLive).toHaveBeenCalledTimes(scenario === "failed" ? 1 : 0);
    } else {
      for (const read of [reads.indexRead, reads.adviceRead, reads.readBundle, reads.readLive])
        expect(read).not.toHaveBeenCalled();
    }
    expect(reads.network).not.toHaveBeenCalled();
    const row = screen.getByText(copy.unsettled).closest("tr")!;
    expect(
      within(row)
        .getAllByRole("cell")
        .map((cell) => cell.textContent),
    ).toEqual(["—", "—", "—", "—"]);
    expect(screen.getByRole("row", { name: /^Total/ })).toHaveTextContent(/20\.0.*22\.0.*−2\.0/);
    expect(screen.queryByText(MESSAGES.en.leagueMembers.liveWeek)).toBeNull();
  },
);
