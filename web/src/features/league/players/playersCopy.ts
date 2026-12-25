import type { Language } from "../../../i18n/messages";

/**
 * The Oyuncular page's own copy, in both languages. The words it shares with Lig Röntgeni
 * (the player, his expected points, his price, who holds him, the filter and the search) are
 * read from that page's catalogue, so the two pages name a figure alike. The honesty sweep
 * (`i18n/messagesNoProbability.test.ts`) walks this one entry by entry, functions called.
 */
export interface PlayersCopy {
  title: string;
  /** Expected points for each million of a player's price. */
  perMillion: string;
  /** The column of how many of the league's teams hold a player. */
  inLeague: string;
  /** The same column where only the first teams of a large league's table are read. */
  inFirst: (teams: number) => string;
  /** The column of how many of the game's top hundred teams started a player. */
  top100: string;
  /** The column of a club's coming matches. */
  fixtures: string;
  /** The gameweeks a column covers, first to last. */
  gameweeks: (first: number, last: number) => string;
  /** What pressing a row opens on a narrow screen. */
  details: string;
  /** The search and the position leave no player. */
  noMatch: string;
  unreadable: string;
}

const en: PlayersCopy = {
  title: "Players",
  perMillion: "Per £1m",
  inLeague: "League",
  inFirst: (teams) => `First ${teams}`,
  top100: "Top 100",
  fixtures: "Fixtures",
  gameweeks: (first, last) => (first === last ? `GW${first}` : `GW${first}-${last}`),
  details: "Details",
  noMatch: "No Matching Player",
  unreadable: "The Players Could Not Be Read",
};

const tr: PlayersCopy = {
  title: "Oyuncular",
  perMillion: "£1m başına",
  inLeague: "Ligde",
  inFirst: (teams) => `İlk ${teams}`,
  top100: "Top 100",
  fixtures: "Maçlar",
  gameweeks: (first, last) => (first === last ? `OH${first}` : `OH${first}-${last}`),
  details: "Ayrıntılar",
  noMatch: "Eşleşen oyuncu yok",
  unreadable: "Oyuncular okunamadı",
};

export const PLAYERS_COPY: Record<Language, PlayersCopy> = { en, tr };
