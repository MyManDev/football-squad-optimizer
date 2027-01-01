import { CHIP_COPY } from "../features/league/advice/chipCopy";
import { CHIP_CALENDAR_COPY } from "../features/league/chips/chipCalendarCopy";
import { COMPUTE_COPY } from "../features/league/advice/computeCopy";
import { EVIDENCE_COPY } from "../features/league/advice/evidenceCopy";
import { CARRIED_VALUE_COPY } from "../features/league/advice/carriedValueCopy";
import { TOP100_COPY } from "../features/league/advice/top100Copy";
import { PLAYERS_COPY } from "../features/league/players/playersCopy";
import { XRAY_COPY } from "../features/league/xray/xrayCopy";
import { FIXTURES_COPY } from "../features/fixtures/fixturesCopy";
import { FRONT_DOOR_COPY } from "../features/frontDoor/frontDoorCopy";
import { BLIND_CAPTAIN_COPY } from "../features/games/blindCaptain/blindCaptainCopy";
import { GAMES_COPY } from "../features/games/gamesCopy";
import { PL_HISTORY_COPY } from "../features/games/plHistory/plHistoryCopy";
import { SQUAD_POINTS_COPY } from "../features/games/squadPoints/squadPointsCopy";
import { PRIVACY_COPY } from "../features/privacy/privacyCopy";
import { REPORT_COPY } from "../features/report/reportCopy";
import { USAGE_ADMIN_COPY } from "../features/usageAdmin/usageAdminCopy";
import { MESSAGES, type Language } from "../i18n/messages";

/**
 * Every catalogue of the site's own words, in one place, for the honesty walk
 * (`i18n/messagesNoProbability.test.ts`) to iterate.
 *
 * `messages` is the site-wide catalogue. Each other key names a page-scoped copy module,
 * kept beside the page that reads it so it loads with that page's chunk rather than with
 * every first visit, and each key is that module's file name: the walk checks that every
 * production `*Copy.ts` under `src` is listed here, so a new one cannot be left out.
 *
 * This lives in `testSupport/` because only tests read it, and because `i18n/` is a lower
 * zone that imports nothing from `features/`.
 */
export const CATALOGUES = {
  messages: MESSAGES,
  evidenceCopy: EVIDENCE_COPY,
  top100Copy: TOP100_COPY,
  carriedValueCopy: CARRIED_VALUE_COPY,
  chipCopy: CHIP_COPY,
  chipCalendarCopy: CHIP_CALENDAR_COPY,
  computeCopy: COMPUTE_COPY,
  fixturesCopy: FIXTURES_COPY,
  frontDoorCopy: FRONT_DOOR_COPY,
  gamesCopy: GAMES_COPY,
  blindCaptainCopy: BLIND_CAPTAIN_COPY,
  plHistoryCopy: PL_HISTORY_COPY,
  squadPointsCopy: SQUAD_POINTS_COPY,
  xrayCopy: XRAY_COPY,
  playersCopy: PLAYERS_COPY,
  usageAdminCopy: USAGE_ADMIN_COPY,
  privacyCopy: PRIVACY_COPY,
  reportCopy: REPORT_COPY,
} as const satisfies Record<string, Record<Language, object>>;
