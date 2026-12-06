import { cleanup, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { MESSAGES } from "../../../i18n/messages";
import { TEST_WEEK } from "../../../testSupport/liveWeek";
import { openPlayedReview } from "../../../testSupport/playedReview";
import { LeagueMemberVsPage } from "./LeagueMemberVsPage";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("the VS page in the published week's deadline window", () => {
  it("uses the retained one-week decision without reading an unpublished menu", async () => {
    const reads = openPlayedReview(<LeagueMemberVsPage />, "recorded");
    await waitFor(() =>
      expect(screen.getByTestId("vs-net-bars")).toHaveAttribute(
        "aria-label",
        `${MESSAGES.en.vsSquadopt.squadopt} 11, ${MESSAGES.en.vsSquadopt.you} 9`,
      ),
    );
    expect(reads.indexRead).not.toHaveBeenCalled();
    expect(reads.adviceRead).not.toHaveBeenCalled();
    expect(reads.readLive).toHaveBeenCalledOnce();
  });
  it("scores the original elevens with their vice, bench order and own hits", async () => {
    const reads = openPlayedReview(<LeagueMemberVsPage />, "played");
    expect(
      await screen.findByRole("heading", {
        name: `${MESSAGES.en.suggestionHistory.gameweek(TEST_WEEK)} · ${MESSAGES.en.leagueMembers.liveWeek}`,
      }),
    ).toBeVisible();
    expect(screen.getByText(MESSAGES.en.leagueMembers.liveWeek)).toHaveAttribute("data-live");
    expect(screen.getByTestId("vs-net-bars")).toHaveAttribute(
      "aria-label",
      `${MESSAGES.en.vsSquadopt.squadopt} 11, ${MESSAGES.en.vsSquadopt.you} 9`,
    );
    for (const read of [reads.indexRead, reads.adviceRead, reads.readBundle, reads.readLive])
      expect(read).toHaveBeenCalledOnce();
    expect(reads.network).not.toHaveBeenCalled();
  });
  it.each(["open", "later"] as const)(
    "keeps the published view with zero additional reads while %s",
    (scenario) => {
      const reads = openPlayedReview(<LeagueMemberVsPage />, scenario);
      expect(
        screen.getByRole("heading", {
          name: MESSAGES.en.suggestionHistory.gameweek(TEST_WEEK - 1),
        }),
      ).toBeVisible();
      for (const read of [
        reads.network,
        reads.indexRead,
        reads.adviceRead,
        reads.readBundle,
        reads.readLive,
      ])
        expect(read).not.toHaveBeenCalled();
    },
  );
  it.each(["wrong", "failed"] as const)(
    "keeps the last published week on a %s live read",
    async (scenario) => {
      const reads = openPlayedReview(<LeagueMemberVsPage />, scenario);
      await waitFor(() => expect(reads.readBundle).toHaveBeenCalledOnce());
      await waitFor(() => expect(reads.client.isFetching()).toBe(0));
      expect(reads.readLive).toHaveBeenCalledTimes(scenario === "wrong" ? 0 : 1);
      expect(
        screen.getByRole("heading", {
          name: MESSAGES.en.suggestionHistory.gameweek(TEST_WEEK - 1),
        }),
      ).toBeVisible();
      expect(screen.queryByText(MESSAGES.en.leagueMembers.liveWeek, { exact: false })).toBeNull();
    },
  );
});
