/** The record pages' addresses under a league that keeps no records: the member's own page. */

import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import { OwnPageAddress } from "./OwnPageAddress";

afterEach(cleanup);

function Where() {
  const { pathname, search } = useLocation();
  return <output>{`${pathname}${search}`}</output>;
}

describe("a record page's address in a league that keeps no records", () => {
  it.each(["vs", "history"])(
    "opens the member's own page from /%s, keeping nothing else",
    (page) => {
      render(
        <MemoryRouter initialEntries={[`/league/314/members/5001/${page}?week=12`]}>
          <Routes>
            <Route
              path={`/league/:leagueId/members/:entryId/${page}`}
              element={<OwnPageAddress />}
            />
            <Route path="/league/:leagueId/members/:entryId" element={<Where />} />
          </Routes>
        </MemoryRouter>,
      );
      expect(screen.getByRole("status")).toHaveTextContent("/league/314/members/5001");
      expect(screen.getByRole("status")).not.toHaveTextContent("week");
    },
  );
});
