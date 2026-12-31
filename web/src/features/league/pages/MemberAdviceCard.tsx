import { useEffect } from "react";
import { useLanguage } from "../../../i18n/context";
import { clubCodesFromFixtures, type ClubCodes } from "../../../lib/clubs";
import { points } from "../../../lib/format";
import type { FixturesPayload } from "../../fixtures/types";
import { ExpectedLineup } from "../advice/ExpectedLineup";
import { InformationReview } from "../advice/InformationReview";
import { OfficialInformationCard } from "../advice/OfficialInformationCard";
import { RoleForecast } from "../advice/RoleForecast";
import { EVIDENCE_COPY } from "../advice/evidenceCopy";
import { TOP100_COPY } from "../advice/top100Copy";
import type { EntryAdvice, EntrySquad, LeagueViewEnvelope } from "../types";
import styles from "./LeagueMemberPage.module.css";
import board from "./MemberDecision.module.css";
import { ChipChoiceSection, ChipStrategySection } from "./adviceCard/ChipSections";
import { EvidenceSection, Top100Section } from "./adviceCard/EvidenceSection";
import { GainStrip } from "./adviceCard/GainStrip";
import { LineupSection } from "./adviceCard/LineupSection";
import { CaptainLine, ChipLine, ModelChangeLine } from "./adviceCard/PlanLines";
import { SubstitutionBoard } from "./adviceCard/SubstitutionBoard";
import { WindowComparison, WindowSection } from "./adviceCard/WindowSection";
import { freeHitBasisWeek, reasonFor, rowsAreShares, shownPrice } from "./adviceCard/adviceFacts";
import { boardSlot, releaseSlotsFrom } from "../components/boardMotion";
import type { AdviceIssue, ShownAdvice } from "./memberPageTypes";
import { hasPublishedPlan } from "./storyPlan";

/**
 * Why no advice is shown, in the two states the page can tell apart. A combination the
 * producer never solved is a normal outcome; a document that failed to load is a fault,
 * and saying "not published yet" for it would tell the reader to wait for a publish that
 * already happened, on a page whose squad, read from the same build, is on the same page.
 * It stands where the substitution boards would, under the decision heading.
 */
export function MissingAdviceCard({
  issue,
  canCompute,
  onRetry,
}: {
  issue: AdviceIssue;
  canCompute: boolean;
  onRetry?: () => void;
}) {
  const { messages } = useLanguage();
  const copy = messages.leagueMembers;
  const issueCopy: [string, string | null] =
    issue === "not-computed"
      ? [copy.adviceNotComputed, null]
      : issue === "unavailable"
        ? [copy.adviceUnreadable, copy.adviceUnreadableBody]
        : issue === "not-listed"
          ? [copy.publicationStates[issue].title, copy.publicationStates[issue].body]
          : [copy.publicationStates[issue].title, null];
  return (
    <div className={board.missing}>
      <p className={board.missingTitle}>
        <strong>{issueCopy[0]}</strong>
      </p>
      {issueCopy[1] ? <p className={styles.muted}>{issueCopy[1]}</p> : null}
      {onRetry ? (
        <p>
          <button type="button" className={board.retry} onClick={onRetry}>
            {copy.retryPublishedRead}
          </button>
        </p>
      ) : null}
      {canCompute ? <p className={styles.muted}>{copy.adviceRequestHint}</p> : null}
    </div>
  );
}

/**
 * The decision itself, the card that leads the page: the gain strip as its headline with the
 * number of changes, one substitution board per move, the captain line, the chip the member
 * chose, and the sentence that changes how the plan may be read (the price). Each transfer
 * and the armband are said here once; the week's story that stood
 * above the decision is folded into it (#1134). The detail sections a switch adds and the
 * lineup follow in `AdviceDetails`.
 */
export function AdviceDecision({
  shown,
  squad,
  fixtures = null,
}: {
  shown: ShownAdvice;
  squad: LeagueViewEnvelope<EntrySquad>;
  fixtures?: FixturesPayload | null;
}) {
  const { language, locale, messages } = useLanguage();
  const copy = messages.leagueMembers;
  const { envelope, origin } = shown;
  const view = envelope.payload;
  const basisWeek = freeHitBasisWeek(squad.payload.squad_basis, view.squad_basis);
  // What a price may be printed as is `shownPrice`'s rule; this names its part for the
  // sentence around it.
  const unproven = view.solver_status === "FEASIBLE" || view.control_solver_status === "FEASIBLE";
  // The pure-points plan has no price of its own; switched on, the manager's word does,
  // priced against the pure-points control.
  const wordPriced = view.mode === "saf-puan" && view.evidence !== undefined;
  // A Top 100 weight is priced the same way, in base-model points against the plan at 0;
  // with the word on as well, the one number is the pair's.
  const top100Priced = view.top100 !== undefined;
  const price = shownPrice(view);
  const evidenceCopy = EVIDENCE_COPY[language];
  const top100Copy = TOP100_COPY[language];
  const measured = rowsAreShares(view);
  const codes = clubCodesFromFixtures(fixtures);
  const reasons = view.moves.map((move) => reasonFor(language, move.reason_code));
  // Boards that share a caption say it once, under them; a caption that differs stays with
  // its own board.
  const sharedReason = reasons.every((reason) => reason === reasons[0]);
  // The board places this decision leaves empty (all of them for a hold week) show no
  // pair, so a pair that comes back to one of them later moves its board again.
  useEffect(() => {
    releaseSlotsFrom(view.entry_id, view.moves.length);
  }, [view.entry_id, view.moves.length]);
  return (
    <>
      {origin === "baseline-while-computing" ? (
        <p className={styles.honesty}>{copy.adviceBaselineWhileComputing}</p>
      ) : null}
      <GainStrip view={view} squad={squad.payload} measured={measured} />
      <ModelChangeLine view={view} />
      {view.moves.length === 0 ? (
        hasPublishedPlan(view) ? (
          <p className={board.noMove}>{copy.noMove}</p>
        ) : null
      ) : (
        <div className={board.boards}>
          <div className={board.grid}>
            {view.moves.map((move, index) => (
              <div className={board.cell} key={move.move_id} data-arrival="row">
                <SubstitutionBoard
                  move={move}
                  slot={boardSlot(view.entry_id, index)}
                  index={index}
                  count={view.moves.length}
                  measured={measured}
                  codes={codes}
                  fixtures={fixtures}
                  season={view.season}
                  gameweek={view.gameweek}
                />
                {sharedReason || reasons[index] === null ? null : (
                  <p className={board.reason}>{reasons[index]}</p>
                )}
              </div>
            ))}
          </div>
          {sharedReason && reasons[0] !== null ? (
            <p className={board.reason}>{reasons[0]}</p>
          ) : null}
        </div>
      )}
      <CaptainLine view={view} codes={codes} />
      <ChipLine view={view} />
      <div className={board.states}>
        {basisWeek !== null ? (
          <p className={styles.honesty}>{copy.freeHitSquadBasis(basisWeek)}</p>
        ) : null}
        {price != null ? (
          <p className={styles.planCost}>
            <strong className="num">
              {top100Priced
                ? wordPriced
                  ? unproven
                    ? top100Copy.combinedCostAtMost(points(price, 1, locale))
                    : top100Copy.combinedCost(points(price, 1, locale))
                  : unproven
                    ? top100Copy.costAtMost(points(price, 1, locale))
                    : top100Copy.cost(points(price, 1, locale))
                : unproven
                  ? evidenceCopy.costAtMost(points(price, 1, locale))
                  : evidenceCopy.cost(points(price, 1, locale))}
            </strong>
          </p>
        ) : null}
      </div>
    </>
  );
}

/**
 * What a switch adds to the plan (the club's word, the Top 100 weight, the chip), and the
 * window. Each renders only where the document carries it. The week's lineup is the squad
 * section's list view (`PlanLineup`).
 */
export function AdviceDetails({
  shown,
  windowControl = null,
}: {
  shown: ShownAdvice;
  windowControl?: LeagueViewEnvelope<EntryAdvice> | null;
}) {
  const { envelope } = shown;
  const view = envelope.payload;
  return (
    <div className={board.details} data-zone="advice-details">
      <EvidenceSection view={view} />
      <Top100Section view={view} />
      <ExpectedLineup view={view} />
      <RoleForecast view={view} />
      <OfficialInformationCard view={view} />
      <InformationReview view={view} />
      <ChipChoiceSection view={view} />
      <ChipStrategySection view={view} />
      <WindowComparison view={view} control={windowControl?.payload ?? null} />
      <WindowSection view={view} />
    </div>
  );
}

/** The week's lineup as a list: the pitch's list view. */
export function PlanLineup({
  view,
  codes = null,
}: {
  view: EntryAdvice;
  codes?: ClubCodes | null;
}) {
  return <LineupSection view={view} codes={codes} />;
}
