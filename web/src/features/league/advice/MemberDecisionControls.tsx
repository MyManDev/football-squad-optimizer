/**
 * The member's own decision controls: the plan's window, then its settings.
 *
 * The plan is always the most expected points; the member chooses only how many weeks it
 * looks ahead, one, three or five. A window is enabled where the index lists it, the
 * service computes it or the device solves it, and a window nobody computed is shown
 * disabled rather than hidden.
 *
 * The Top 100 influence is a row of weights beside the manager's word. Each one is a
 * file the producer solved for this member on the one-week pure-points plan; a weight
 * without a file is shown disabled, and zero switches the influence off.
 *
 * The chip row is the member's own declaration, "play this chip this gameweek": one radio
 * per chip the producer solved on the plain one-week plan, and "none". A chip combines with
 * nothing, so while one is chosen the manager's word and the Top 100 settings above 0 are
 * off, and while either of those is on the chips are; the note says what to change, and
 * "none" (like 0 and the unchecked word) is always one click away.
 *
 * With a compute service answering (`capabilities`), an option the publish did not solve
 * is still offered wherever the service computes it: any window the service lists, any
 * Top 100 setting and the manager's word when the current capture has their inputs. The
 * published file is shown where there is one and the compute panel takes over where there
 * is none. Without capabilities nothing here changes.
 *
 * Selection lives in the URL (`window`, `model`, `llm`, `top100`, `chip`), the same
 * parameters the compute panel reads, so the whole state stays shareable.
 *
 * The member page shows the plan's window at the top and the Top 100 influence just under
 * it; the model, the manager's word and the chips wait folded under the advanced settings of
 * the same section (#1248). Each part renders once and shares the URL selection; changing
 * layout never resets the user's choices.
 */

import { useSearchParams } from "react-router";

import { useLanguage } from "../../../i18n/context";
import { WINDOWS } from "../../../lib/decisionVocabulary";
import { isMemberStrategy, type EntryAdviceIndex } from "../types";
import { CHIP_NAMES } from "../chipShape";
import type { AdviceCapabilities } from "./adviceCapabilities";
import {
  type DeviceComputable,
  deviceChipWindow,
  deviceWeightWindow,
  EVIDENCE_PARAMETER,
  resolvePublishedAdvice,
} from "./adviceSelection";
import { AUTOMATIC_CHIP_OFFERED, CHIP_PARAMETER } from "../types/chipChoice";
import { CHIP_COPY, chipReason, chipsUnavailable } from "./chipCopy";
import { EVIDENCE_COPY } from "./evidenceCopy";
import { TOP100_PARAMETER, TOP100_WEIGHTS } from "../types/top100";
import { CARRIED_CHOICES, CARRIED_PARAMETER, carriedParameter, parseCarried } from "./carriedValue";
import { CARRIED_VALUE_COPY } from "./carriedValueCopy";
import { TOP100_COPY } from "./top100Copy";
import styles from "./MemberDecisionControls.module.css";

/** Which part of the controls to render; all of them, in turn, when none is named. */
export type DecisionControlsPart = "plan" | "model" | "top100" | "advanced";

export function MemberDecisionControls({
  entryId,
  index,
  capabilities = null,
  onDevice,
  part,
}: {
  entryId: number;
  index: EntryAdviceIndex | null;
  capabilities?: AdviceCapabilities | null;
  /** What the member's device computes from this publish's inputs, beside the service. */
  onDevice?: DeviceComputable;
  part?: DecisionControlsPart;
}) {
  const { language, messages } = useLanguage();
  const copy = messages.leagueMembers;
  const [searchParams, setSearchParams] = useSearchParams();
  const resolve = (params: URLSearchParams) =>
    resolvePublishedAdvice(
      params,
      index?.league_id ?? 0,
      entryId,
      index,
      undefined,
      capabilities,
      onDevice,
    );
  const selection = resolve(searchParams);
  // What the service adds to the published menu; nothing at all on a static build.
  const computable = selection.computable;
  const { strategy, window: windowSize } = selection.request;
  const windows = [
    ...new Set([
      ...selection.windows,
      ...(computable?.windows ?? []),
      ...(onDevice && isMemberStrategy(strategy) && onDevice.strategies.includes(strategy)
        ? onDevice.windows
        : []),
    ]),
  ];
  function update(changes: Record<string, string | null>): void {
    const next = new URLSearchParams(searchParams);
    for (const [key, value] of Object.entries(changes)) {
      if (value === null) next.delete(key);
      else next.set(key, value);
    }
    setSearchParams(next);
  }

  // The word is solved for the one-week pure-points plan only.
  const evidenceApplies =
    selection.evidence.available && strategy === "saf-puan" && windowSize === 1;
  // The service applies it to the same plan, from the capture's own club news.
  const evidenceComputable = computable?.word === true;
  const evidenceCopy = EVIDENCE_COPY[language];
  const top100Copy = TOP100_COPY[language];
  const top100 = selection.top100;
  // A setting exists wherever the producer solved one for the plan's window.
  const top100Applies = top100.available && top100.offered.length > 1;
  const top100Service = (computable?.top100Weights.length ?? 0) > 1;
  // The device solves a weight for the pure-points plan, over the windows it names.
  const top100Device =
    isMemberStrategy(strategy) &&
    onDevice?.strategies.includes(strategy) === true &&
    deviceWeightWindow(onDevice, windowSize) &&
    (onDevice.top100Weights.length ?? 0) > 1;
  const top100Computable = top100Service || top100Device;
  const weightSelectable = (weight: number) =>
    (top100Applies && top100.weights.some((offered) => offered === weight)) ||
    (top100Service && computable!.top100Weights.some((offered) => offered === weight)) ||
    (top100Device && onDevice!.top100Weights.some((offered) => offered === weight));
  // The member's own device solves the one-week plan on the value chosen for a kept
  // transfer. The word and the football model are the service's, which is not asked for it.
  const carriedCopy = CARRIED_VALUE_COPY[language];
  const carried = parseCarried(searchParams).choice;
  const carriedOffered =
    isMemberStrategy(strategy) && onDevice?.strategies.includes(strategy) === true;
  const carriedApplies =
    windowSize === 1 && !selection.evidence.on && selection.request.model !== "football";
  // Legacy published chips exclude both switches. The live chip strategy permits Top100,
  // but still excludes the manager's word; explain only the applicable restriction.
  const chipCopy = CHIP_COPY[language];
  const chip = selection.chip;
  const chipOptions = [
    ...new Set([
      ...chip.options,
      ...(capabilities?.chipsByEntry?.[entryId] ?? []),
      ...(selection.request.model !== "football" ? (onDevice?.chips ?? []) : []),
    ]),
  ];
  const chipStrategy = computable?.chipStrategy === true;
  const chipsAvailable = chipOptions.length > 0 || chipStrategy;
  const chipChosen = chip.chip !== null;
  const chipApplies =
    chipsAvailable &&
    strategy === "saf-puan" &&
    (windowSize === 1 ||
      chipStrategy ||
      (selection.request.model !== "football" && deviceChipWindow(onDevice, windowSize)));
  const chipBlocked = selection.evidence.on || (top100.weight !== 0 && !chipStrategy);
  const strategyCopy = copy.chipStrategy;
  const chipSwitchesOff = chipStrategy ? strategyCopy.switchesOff : chipCopy.switchesOff;
  const chipBlockedNote = chipStrategy ? strategyCopy.blocked : chipCopy.blockedBySwitches;
  const chipNote =
    chipStrategy && !chipBlocked
      ? null
      : !chipsAvailable
        ? chipsUnavailable(chipCopy, chip.reason)
        : !chipApplies
          ? chipCopy.onlyBaseline
          : chipBlocked
            ? chipBlockedNote
            : null;
  // Why the game keeps a chip off: already played, its window not open, or a Free Hit last
  // gameweek. Said per chip, in the producer's codes.
  const chipReasons = CHIP_NAMES.flatMap((name) => {
    const reason = chipOptions.includes(name) ? null : chipReason(chipCopy, chip.reasons[name]);
    return reason === null ? [] : [chipCopy.chipReasonLine(copy.chipNames[name] ?? name, reason)];
  });
  // The word's note: what to change to switch it on, where something can be changed.
  const evidenceNote = chipChosen
    ? chipSwitchesOff
    : selection.evidence.available && !evidenceApplies
      ? evidenceCopy.onlyBaseline
      : null;

  // The model is offered only where the service computes the football model, or where the
  // link already asks for it (so the choice can be seen and undone).
  const showModel =
    capabilities?.models?.includes("football") === true || searchParams.get("model") === "football";
  const chosenModel = searchParams.get("model") === "football" ? "football" : "current";
  // The plan in force, as D-Bu-Hafta writes it beside the heading: the most points over the
  // chosen window. The model is chosen under the advanced settings, and the decision's own
  // heading row names it too.
  const now = [copy.strategies["saf-puan"].name, messages.decision.week(windowSize)].join(" · ");

  const plan = (
    <div className={styles.plan}>
      <div className={styles.planHead}>
        <h2 id="plan-settings-title" className={styles.planTitle}>
          {copy.planTitle}
        </h2>
        <span className={styles.planNow}>{copy.planNow(now)}</span>
        <a href="#entry-advice-title" className={styles.viewPlan}>
          {copy.viewPlan}
        </a>
      </div>
      <fieldset className={styles.field}>
        <legend>{copy.windowLegend}</legend>
        <div className={styles.segments}>
          {WINDOWS.map((window) => (
            <label className={styles.segment} key={window}>
              <input
                type="radio"
                name="window"
                value={window}
                checked={windowSize === window}
                disabled={!windows.includes(window)}
                onChange={() => update({ window: String(window) })}
              />
              <span>{messages.decision.week(window)}</span>
            </label>
          ))}
        </div>
      </fieldset>
    </div>
  );

  // The model is changed rarely, so the page folds it with the advanced settings instead of
  // beside the strategy and the window.
  const modelControls = showModel ? (
    <fieldset className={styles.fieldset}>
      <legend>{copy.modelLegend}</legend>
      <div className={styles.rows}>
        {(["current", "football"] as const).map((model) => (
          <label className={styles.row} key={model}>
            <input
              type="radio"
              className={styles.radio}
              name="prediction-model"
              value={model}
              checked={chosenModel === model}
              disabled={model === "football" && !capabilities?.models?.includes("football")}
              onChange={() => update({ model: model === "current" ? null : model })}
            />
            <span className={styles.rowName}>{copy.modelNames[model]}</span>
          </label>
        ))}
      </div>
    </fieldset>
  ) : null;

  const top100Controls = (
    <fieldset className={styles.fieldset}>
      <legend>{top100Copy.legend}</legend>
      <div className={styles.windows}>
        {TOP100_WEIGHTS.map((weight) => (
          <label className={styles.windowOption} key={weight}>
            <input
              type="radio"
              name={TOP100_PARAMETER}
              value={weight}
              checked={top100.weight === weight}
              disabled={!weightSelectable(weight) || (chipChosen && weight !== 0 && !chipStrategy)}
              onChange={() => update({ [TOP100_PARAMETER]: weight === 0 ? null : String(weight) })}
              // Zero reads as checked while the link carries a setting the page cannot
              // show; a click on it still has to clear that setting from the link.
              onClick={() => {
                if (weight === 0 && searchParams.has(TOP100_PARAMETER)) {
                  update({ [TOP100_PARAMETER]: null });
                }
              }}
            />
            <span>{weight === 0 ? top100Copy.zero : weight}</span>
          </label>
        ))}
      </div>
      {chipChosen && !chipStrategy ? <p className={styles.note}>{chipCopy.switchesOff}</p> : null}
      {top100Applies || top100Computable ? <p className={styles.note}>{top100Copy.help}</p> : null}
    </fieldset>
  );

  const carriedControls = carriedOffered ? (
    <fieldset className={styles.fieldset}>
      <legend>{carriedCopy.legend}</legend>
      <div className={styles.windows}>
        {CARRIED_CHOICES.map((choice) => (
          <label className={styles.windowOption} key={choice}>
            <input
              type="radio"
              name={CARRIED_PARAMETER}
              value={choice}
              checked={carried === choice}
              disabled={!carriedApplies}
              onChange={() => update({ [CARRIED_PARAMETER]: carriedParameter(choice) })}
              // The default reads as checked while the link carries a value the menu does
              // not offer; a click on it still has to clear that value from the link.
              onClick={() => {
                if (carriedParameter(choice) === null && searchParams.has(CARRIED_PARAMETER)) {
                  update({ [CARRIED_PARAMETER]: null });
                }
              }}
            />
            <span>{choice === "model" ? carriedCopy.model : choice}</span>
          </label>
        ))}
      </div>
      <p className={styles.note}>{carriedCopy.help}</p>
    </fieldset>
  ) : null;

  const advanced = (
    <div className={styles.controls}>
      <fieldset className={styles.fieldset}>
        <legend>{evidenceCopy.legend}</legend>
        <label className={styles.windowOption}>
          <input
            type="checkbox"
            name={EVIDENCE_PARAMETER}
            checked={selection.evidence.on}
            disabled={(!evidenceApplies && !evidenceComputable) || chipChosen}
            onChange={(event) =>
              update({ [EVIDENCE_PARAMETER]: event.target.checked ? "on" : null })
            }
          />
          <span>{evidenceCopy.switchLabel}</span>
        </label>
        {evidenceNote !== null ? <p className={styles.note}>{evidenceNote}</p> : null}
      </fieldset>

      <fieldset className={styles.fieldset} data-zone="chip-choice">
        <legend>{chipCopy.legend}</legend>
        <div className={styles.windows}>
          <label className={styles.windowOption}>
            <input
              type="radio"
              name={CHIP_PARAMETER}
              value=""
              checked={!chipChosen}
              // Nothing to choose from and nothing in the link to clear: the row is inert.
              disabled={!chipsAvailable && !searchParams.has(CHIP_PARAMETER)}
              onChange={() => update({ [CHIP_PARAMETER]: null })}
              // "None" reads as checked while the link carries a chip the page cannot
              // show; a click on it still has to clear that chip from the link.
              onClick={() => {
                if (searchParams.has(CHIP_PARAMETER)) update({ [CHIP_PARAMETER]: null });
              }}
            />
            <span>{chipStrategy ? strategyCopy.holdChips : chipCopy.none}</span>
          </label>
          {/* Off until the holding value comes from the season calendar (audit H3). */}
          {AUTOMATIC_CHIP_OFFERED && chipStrategy && (
            <label className={styles.windowOption}>
              <input
                type="radio"
                name={CHIP_PARAMETER}
                value="auto"
                checked={chip.chip === "auto"}
                disabled={chipBlocked}
                onChange={() => update({ [CHIP_PARAMETER]: "auto" })}
              />
              <span>{strategyCopy.automatic}</span>
            </label>
          )}
          {CHIP_NAMES.map((name) => (
            <label className={styles.windowOption} key={name}>
              <input
                type="radio"
                name={CHIP_PARAMETER}
                value={name}
                checked={chip.chip === name}
                disabled={!chipApplies || chipBlocked || !chipOptions.includes(name)}
                onChange={() => update({ [CHIP_PARAMETER]: name })}
              />
              <span>{copy.chipNames[name] ?? name}</span>
            </label>
          ))}
        </div>
        {chipNote !== null ? <p className={styles.note}>{chipNote}</p> : null}
        {chipReasons.length > 0 ? <p className={styles.note}>{chipReasons.join(" ")}</p> : null}
      </fieldset>
    </div>
  );

  if (part === "plan") return plan;
  if (part === "model") return modelControls;
  if (part === "top100")
    return (
      <>
        {top100Controls}
        {carriedControls}
      </>
    );
  if (part === "advanced") return advanced;
  return (
    <>
      {plan}
      {modelControls}
      {top100Controls}
      {carriedControls}
      {advanced}
    </>
  );
}
