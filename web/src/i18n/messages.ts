import type { MessageSchema } from "./messageSchema";
import * as vsSquadopt from "./copy/vsSquadopt";
import * as suggestionHistory from "./copy/suggestionHistory";
import * as common from "./copy/common";
import * as shell from "./copy/shell";
import * as live from "./copy/live";
import * as language from "./copy/language";
import * as colourScheme from "./copy/colourScheme";
import * as positions from "./copy/positions";
import * as positionCodes from "./copy/positionCodes";
import * as squad from "./copy/squad";
import * as decision from "./copy/decision";
import * as leagueScoreboard from "./copy/leagueScoreboard";
import * as leagueEntry from "./copy/leagueEntry";
import * as forwarded from "./copy/forwarded";
import * as fplIdHelp from "./copy/fplIdHelp";
import * as reminder from "./copy/reminder";
import * as memberPicker from "./copy/memberPicker";
import * as leagueMembers from "./copy/leagueMembers";

export type Language = "tr" | "en";

/** The site's copy, one section per file under `copy/`, each with both its languages. */
const en = {
  vsSquadopt: vsSquadopt.en,
  suggestionHistory: suggestionHistory.en,
  common: common.en,
  shell: shell.en,
  live: live.en,
  language: language.en,
  colourScheme: colourScheme.en,
  positions: positions.en,
  positionCodes: positionCodes.en,
  squad: squad.en,
  decision: decision.en,
  leagueScoreboard: leagueScoreboard.en,
  leagueEntry: leagueEntry.en,
  forwarded: forwarded.en,
  fplIdHelp: fplIdHelp.en,
  reminder: reminder.en,
  memberPicker: memberPicker.en,
  leagueMembers: leagueMembers.en,
} as const;

const tr: MessageSchema<typeof en> = {
  vsSquadopt: vsSquadopt.tr,
  suggestionHistory: suggestionHistory.tr,
  common: common.tr,
  shell: shell.tr,
  live: live.tr,
  language: language.tr,
  colourScheme: colourScheme.tr,
  positions: positions.tr,
  positionCodes: positionCodes.tr,
  squad: squad.tr,
  decision: decision.tr,
  leagueScoreboard: leagueScoreboard.tr,
  leagueEntry: leagueEntry.tr,
  forwarded: forwarded.tr,
  fplIdHelp: fplIdHelp.tr,
  reminder: reminder.tr,
  memberPicker: memberPicker.tr,
  leagueMembers: leagueMembers.tr,
};

export type Messages = MessageSchema<typeof en>;

export const MESSAGES: Record<Language, Messages> = { tr, en };
