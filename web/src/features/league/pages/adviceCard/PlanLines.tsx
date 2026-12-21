import { CountingNumber } from "../../../../design/CountingNumber";
import { useLanguage } from "../../../../i18n/context";
import type { ClubCodes } from "../../../../lib/clubs";
import { figure, signedPoints } from "../../../../lib/format";
import { modelChangeOf } from "../../advice/modelSwitch";
import { ClubMark } from "../../components/ClubMark";
import { PointsUnit } from "../../components/PointsUnit";
import type { EntryAdvice } from "../../types";
import board from "../MemberDecision.module.css";
import { chosenChip, STORY_ANCHORS } from "../storyPlan";
import { finiteNumber } from "./adviceFacts";

/**
 * The chip the member chose for the week, by name, with the way down to what it adds
 * (`ChipChoiceSection`). Only the member's own choice: a chip the producer's strategy names
 * is the chip strategy's to say, further down.
 */
export function ChipLine({ view }: { view: EntryAdvice }) {
  const copy = useLanguage().messages.leagueMembers;
  const chip = chosenChip(view);
  if (!chip) return null;
  return (
    <p className={board.chipLine}>
      <span className={board.chipWord}>{copy.chipLabel}</span>{" "}
      <strong className={board.armName}>{copy.chipNames[chip] ?? chip}</strong>{" "}
      <a className={board.chipMore} href={`#${STORY_ANCHORS.chip}`}>
        {copy.storyDetail}
      </a>
    </p>
  );
}

/** The armband: C, the captain, the club and the expected points; V and the vice-captain. */
export function CaptainLine({ view, codes }: { view: EntryAdvice; codes: ClubCodes }) {
  const { locale, messages } = useLanguage();
  const copy = messages.leagueMembers;
  const { captain, vice_captain: vice } = view;
  if (!captain || !vice) return null;
  return (
    <p className={board.captain} id={STORY_ANCHORS.captain} tabIndex={-1}>
      <span className={board.armband}>
        <span className={board.armLabel}>{copy.captainLabel}</span>
        <span className={board.markCaptain} aria-hidden="true">
          {copy.captainMark}
        </span>
        <strong className={board.armName}>{captain.short_name || captain.name}</strong>
        <ClubMark team={captain.team} codes={codes} />
        {finiteNumber(captain.expected_points) ? (
          <span className={board.armPoints}>
            {figure(captain.expected_points, locale)} <PointsUnit />
          </span>
        ) : null}
      </span>
      <span className={board.armband}>
        <span className={board.armLabel}>{copy.viceCaptainLabel}</span>
        <span className={board.markVice} aria-hidden="true">
          {copy.viceMark}
        </span>
        <strong className={board.armName}>{vice.short_name || vice.name}</strong>
        <span className={board.viceClub}>
          <ClubMark team={vice.team} codes={codes} />
        </span>
      </span>
    </p>
  );
}

/**
 * What the switch of prediction model changed, under the gain strip (#1131): how many players
 * the new model's plan brings in, each marked on the pitch or the bench, and the difference in
 * the first week's net expected points, counted up once from zero. On a plan of several weeks
 * the label says it is this week's, since the window total stands beside it. Nothing is said
 * when the plan was not reached by a model switch.
 */
export function ModelChangeLine({ view }: { view: EntryAdvice }) {
  const { locale, messages } = useLanguage();
  const copy = messages.leagueMembers;
  const change = modelChangeOf(view);
  if (change === null) return null;
  return (
    <p className={board.modelChange} data-model-change={change.to}>
      <span>{copy.modelChangePlayers(copy.modelNames[change.to], change.changed.size)}</span>
      {change.difference !== null ? (
        <>
          {" "}
          <span>
            {view.window > 1 ? copy.modelChangeDifferenceWeek : copy.modelChangeDifference}
          </span>{" "}
          <span className={board.modelChangeFigure}>
            <strong className="num">
              <CountingNumber
                countKey={change.key}
                value={change.difference}
                format={(value) => signedPoints(value, 1, locale)}
              />
            </strong>{" "}
            <PointsUnit />
          </span>
        </>
      ) : null}
    </p>
  );
}
