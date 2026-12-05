import { render, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { describe, expect, it } from "vitest";

import { FormerRulesAddress } from "./FormerRulesAddress";

function Address() {
  const { pathname, search, hash } = useLocation();
  return <p data-testid="address">{`${pathname}${search}${hash}`}</p>;
}

function open(address: string) {
  const view = render(
    <MemoryRouter initialEntries={[address]}>
      <Routes>
        {[
          "/league/members/:entryId/llmopt",
          "/league/:leagueId/members/:entryId/llmopt",
          "/entry/:entryId/llmopt",
        ].map((former) => (
          <Route key={former} path={former} element={<FormerRulesAddress />} />
        ))}
        <Route path="*" element={<Address />} />
      </Routes>
    </MemoryRouter>,
  );
  return within(view.container).getByTestId("address").textContent;
}

describe("the rules page's address before it was named DecisionOPT", () => {
  it("opens the member's page under its address of today", () => {
    expect(open("/league/352490/members/35249001/llmopt")).toBe(
      "/league/352490/members/35249001/decisionopt",
    );
  });

  it("does so without a league number in the address", () => {
    expect(open("/league/members/35249001/llmopt")).toBe("/league/members/35249001/decisionopt");
  });

  it("does so for a team opened on its own", () => {
    expect(open("/entry/123/llmopt/")).toBe("/entry/123/decisionopt");
  });

  it("keeps what followed the address", () => {
    expect(open("/entry/123/llmopt?window=3#plan")).toBe("/entry/123/decisionopt?window=3#plan");
  });
});
