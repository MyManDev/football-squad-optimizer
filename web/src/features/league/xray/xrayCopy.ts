import type { Language } from "../../../i18n/messages";

/**
 * Lig Röntgeni's copy, in both languages. It lives beside the page, so it loads with the
 * page's own chunk. The honesty sweep (`i18n/messagesNoProbability.test.ts`) walks it entry
 * by entry, functions called.
 *
 * What it may say: headings, labels and counts. A count of teams is written as "14/15". The
 * one per cent on the page is the game's own ownership share, formatted where it is drawn
 * (`ownedShare` in playerFigures.ts) beside this catalogue's ownership label.
 */
export interface XrayCopy {
  title: string;
  /** The name of the page's tabs, for assistive technology. */
  tabsLegend: string;
  ownership: string;
  favourites: string;
  niche: string;
  previousWeek: string;
  nextWeek: string;
  positionLegend: string;
  allPositions: string;
  search: string;
  player: string;
  /** The column of how many teams hold a player. */
  teams: string;
  /** Teams holding out of teams in the league. */
  teamsOf: (held: number, total: number) => string;
  change: string;
  /** The change in a count since the week before, in words. */
  changeLabel: (direction: "up" | "down" | "same", teams: number) => string;
  price: string;
  /** A player's points over the season so far. */
  season: string;
  /** The share of all the game's teams that hold a player. */
  gameOwnership: string;
  /** The mark of a player in the viewer's own squad. */
  inYourSquad: string;
  holders: string;
  notHolding: string;
  favouriteEleven: string;
  /** The players no team of the league holds. */
  heldByNoOne: string;
  nicheRanking: string;
  /** How many niche picks a member holds. */
  nicheCount: (count: number) => string;
  nichePicks: string;
  unreadable: string;
}

const en: XrayCopy = {
  title: "League X-Ray",
  tabsLegend: "View",
  ownership: "Ownership",
  favourites: "Favourites",
  niche: "Niche",
  previousWeek: "Previous Gameweek",
  nextWeek: "Next Gameweek",
  positionLegend: "Position",
  allPositions: "All",
  search: "Search Player",
  player: "Player",
  teams: "Teams",
  teamsOf: (held, total) => `${held}/${total}`,
  change: "Change",
  changeLabel: (direction, teams) =>
    direction === "same"
      ? "No Change"
      : `${direction === "up" ? "Up" : "Down"} ${teams} ${teams === 1 ? "Team" : "Teams"}`,
  price: "Price",
  season: "Season",
  gameOwnership: "Game Ownership",
  inYourSquad: "In Your Squad",
  holders: "Holders",
  notHolding: "Not Holding",
  favouriteEleven: "Favourite Eleven",
  heldByNoOne: "Held By No One",
  nicheRanking: "Most Different Squads",
  nicheCount: (count) => `${count} ${count === 1 ? "Niche Pick" : "Niche Picks"}`,
  nichePicks: "Niche Picks",
  unreadable: "The Squads Could Not Be Read",
};

const tr: XrayCopy = {
  title: "Lig Röntgeni",
  tabsLegend: "Görünüm",
  ownership: "Sahiplik",
  favourites: "Favoriler",
  niche: "Niş",
  previousWeek: "Önceki hafta",
  nextWeek: "Sonraki hafta",
  positionLegend: "Pozisyon",
  allPositions: "Hepsi",
  search: "Oyuncu ara",
  player: "Oyuncu",
  teams: "Takım",
  teamsOf: (held, total) => `${held}/${total}`,
  change: "Değişim",
  changeLabel: (direction, teams) =>
    direction === "same"
      ? "Değişmedi"
      : `${teams} takım ${direction === "up" ? "arttı" : "azaldı"}`,
  price: "Fiyat",
  season: "Sezon",
  gameOwnership: "Oyun sahipliği",
  inYourSquad: "Kadronda",
  holders: "Sahipler",
  notHolding: "Olmayanlar",
  favouriteEleven: "Favori 11",
  heldByNoOne: "Kimsede olmayanlar",
  nicheRanking: "En farklı kadrolar",
  nicheCount: (count) => `${count} niş oyuncu`,
  nichePicks: "Niş oyuncular",
  unreadable: "Kadrolar okunamadı",
};

export const XRAY_COPY: Record<Language, XrayCopy> = { en, tr };
