/**
 * The member's one compute button, and every state it can land in.
 *
 * The request comes from the page's shared selection and squad context. Every state is a
 * short sentence the member can act on, or a mark that the plan is ready: queued, running,
 * done, failed. A job at the service also says how the wait is going: its place in line, how
 * much is solved as a percentage and a bar, and the workers at work, each only where the
 * service says it.
 *
 * The job itself belongs to the page: the panel asks for a computation and reports its
 * state, and the page hands the finished answer to the advice card beside it.
 *
 * The button asks the member's own device where it solves the selection (`device`), and the
 * service where it does not, or once a run on the device has ended without a plan the
 * service could still give. The member is not asked to choose between them. A device run's
 * progress stands in the middle of the screen while it counts.
 *
 * While the decision above holds the page's button (`button` false), the panel only says
 * where its request stands.
 *
 * A build with no compute service renders exactly what it always has. With one, the page
 * passes `service`: what may be computed is then the capabilities' word (`computable`), and
 * a service that is down is not mentioned.
 *
 * It is drawn compact: the button first, then the state of the request, then a note where
 * the member has to wait or to change the selection. The button and the state are one block
 * (`data-compute-dock`), the notes a second one after it.
 */

import { useEffect, useId, useRef, useState, type RefObject } from "react";

import { Badge } from "../../../design/components/Badge";
import { useLanguage } from "../../../i18n/context";
import type { AdviceRequest } from "./adviceClient";
import { COMPUTE_COPY, failureSentence, jobStanding, jobWorkersLine } from "./computeCopy";
import { DeviceProgressPanel } from "../device/DeviceProgressPanel";
import { computesOnDevice, deviceEndedWithoutPlan, type DevicePlan } from "../device/useDevicePlan";
import type { AdviceJob, WaitingPhase } from "./useAdviceJob";
import styles from "./AdviceRequestPanel.module.css";

/**
 * Where the page stands with the compute service: none configured (`static`, today's
 * site), answering with capabilities that fit this page (`ready`), configured but not
 * answering (`unreachable`), or answering from another data capture (`other-capture`).
 */
export type ComputeService = "static" | "ready" | "unreachable" | "other-capture";

/**
 * A running job's stages as one bar, filled by what is solved. A solve
 * reports nothing until it ends and nothing here follows the clock, so the only thing that
 * moves is one pulse across the stage in hand, each time the service answers that the job is
 * still going. A job of one stage, or one that has not counted yet, is that stage alone.
 */
function JobStages({
  state,
  label,
  value,
}: {
  state: WaitingPhase;
  label: string;
  /** The share solved in words; null when there is nothing to count. */
  value: string | null;
}) {
  const done = state.progress?.done ?? 0;
  const total = state.progress?.total ?? 1;
  const share = (done / total) * 100;
  const counted = value !== null;
  return (
    <div
      className={styles.stages}
      role="progressbar"
      aria-label={label}
      aria-valuemin={counted ? 0 : undefined}
      aria-valuemax={counted ? 100 : undefined}
      aria-valuenow={counted ? Math.round(share) : undefined}
      aria-valuetext={value ?? undefined}
    >
      <span className={styles.stagesDone} style={{ inlineSize: `${share}%` }} />
      {done < total ? (
        <span
          key={state.answers ?? 0}
          className={styles.stageNow}
          data-stage-now
          style={{ inlineSize: `${100 / total}%` }}
        />
      ) : null}
    </div>
  );
}

/** Where a job at the service stands: its word, then what the service says about the wait. */
function JobState({ state }: { state: WaitingPhase }) {
  const { language, messages } = useLanguage();
  const copy = messages.leagueMembers;
  const computeCopy = COMPUTE_COPY[language];
  // A wait picked up after a reload names no word until the service has said one.
  if (state.status === null) return null;
  const running = state.status === "running";
  const word = running ? copy.computeRunning : copy.computeQueued;
  const standing = jobStanding(computeCopy, state);
  const workers = jobWorkersLine(computeCopy, state);
  return (
    <>
      <p className={styles.state}>
        <Badge tone="accent">{word}</Badge>{" "}
        {/* While it runs the bar says the percentage to a screen reader. */}
        {standing === null ? null : <span aria-hidden={running || undefined}>{standing}</span>}
      </p>
      {running ? <JobStages state={state} label={word} value={standing} /> : null}
      {workers === null ? null : <p className={styles.note}>{workers}</p>}
    </>
  );
}

/**
 * Where the device solve stands; nothing while nothing was asked of it. A run the service
 * took over says so while the service works, and a run that ended without a plan says
 * nothing once the service has been asked, whose own line then speaks.
 */
function DeviceState({
  id,
  state,
  handedOver,
  serviceAsked,
}: {
  id: string;
  state: DevicePlan["state"];
  handedOver: boolean;
  serviceAsked: boolean;
}) {
  const copy = useLanguage().messages.leagueMembers;
  const ended = deviceEndedWithoutPlan(state);
  if (state.phase === "idle" || (ended && serviceAsked && !handedOver)) return null;
  return (
    <p id={id} className={styles.state} role="status" data-device-state={state.phase}>
      {state.phase === "loading" || state.phase === "solving" ? (
        copy.deviceSolving
      ) : state.phase === "done" ? (
        <Badge tone="good">{copy.computeDone}</Badge>
      ) : handedOver ? (
        copy.deviceHandedOver
      ) : state.phase === "refused" ? (
        copy.deviceRefused
      ) : (
        copy.deviceFailed
      )}
    </p>
  );
}

export function AdviceRequestPanel({
  request,
  job,
  selectionAvailable = true,
  service = "static",
  computable = false,
  chipChosen = false,
  pending = false,
  dockClassName,
  device,
  button = true,
  returnFocus,
  disabled = false,
  canStart,
}: {
  request: AdviceRequest;
  job: AdviceJob;
  /** A solve on the member's own device, offered where the publisher wrote its inputs. */
  device?: DevicePlan;
  /** Whether the page's button stands here; false while the decision holds it. */
  button?: boolean;
  /** What takes focus when a device run ends that the decision's button began. */
  returnFocus?: RefObject<HTMLElement | null>;
  /** Keep the controls visible when the page's gameweek is closed. */
  disabled?: boolean;
  /** Recheck availability at the time of a press. */
  canStart?: () => boolean;
  selectionAvailable?: boolean;
  service?: ComputeService;
  /** With a ready service: whether it can answer this exact selection now. */
  computable?: boolean;
  /** A chip is chosen: the note that sends the member to change the selection stays quiet. */
  chipChosen?: boolean;
  /**
   * The page has not learned yet what can be computed here: a configured service has not
   * said what it computes. A sentence about what Compute can do would be wrong a moment
   * later, so it waits.
   */
  pending?: boolean;
  /** The page's class for the button's block. */
  dockClassName?: string;
}) {
  const { language, messages } = useLanguage();
  const copy = messages.leagueMembers;
  const computeCopy = COMPUTE_COPY[language];
  const { state, compute } = job;
  const own = useRef<HTMLButtonElement>(null);
  const deviceStateId = useId();
  const supported =
    service === "ready" ? computable : service !== "other-capture" && selectionAvailable;
  const onDevice = computesOnDevice(device, supported);
  // A three- or five-week plan the device ended without (past its ceiling, or with no weeks
  // to read) is asked of the service at once, so one press still brings the plan. Each ended
  // run hands over once, when the service can take this selection and has not been asked
  // for it, and only while the week is still open (`canStart`, as a press checks it).
  const longWindow = request.window === 3 || request.window === 5;
  const ended = device !== undefined && deviceEndedWithoutPlan(device.state);
  const handing = useRef<DevicePlan["state"] | null>(null);
  const [handedOver, setHandedOver] = useState<DevicePlan["state"] | null>(null);
  useEffect(() => {
    if (!longWindow || !ended || device === undefined) return;
    if (handing.current === device.state) return;
    if (!supported || disabled || state.phase !== "idle" || !(canStart?.() ?? true)) return;
    handing.current = device.state;
    setHandedOver(device.state);
    compute(request);
  }, [longWindow, ended, device, supported, disabled, state.phase, canStart, compute, request]);
  const serviceAsked = state.phase !== "idle";
  const handingOver =
    device !== undefined &&
    handedOver === device.state &&
    (state.phase === "requesting" || state.phase === "waiting");
  // A selection neither the service nor the device computes: the member has to change it.
  const note =
    button && service === "ready" && !supported && !pending && !device?.available && !chipChosen
      ? computeCopy.notComputable
      : null;

  return (
    <>
      <div
        className={dockClassName ? `${styles.panel} ${dockClassName}` : styles.panel}
        data-compute-dock
        data-zone="advice-request"
      >
        {button ? (
          <button
            ref={own}
            type="button"
            className={styles.compute}
            data-device-compute={onDevice || undefined}
            // The page behind the run's cover is inert, so its state line changes unheard: the
            // button says how the run ended as it takes focus back.
            aria-describedby={
              disabled || !device?.available || device.state.phase === "idle"
                ? undefined
                : deviceStateId
            }
            disabled={
              disabled ||
              !(onDevice || supported) ||
              state.phase === "requesting" ||
              state.phase === "waiting" ||
              device?.state.phase === "loading" ||
              device?.state.phase === "solving"
            }
            onClick={() => {
              if (disabled || !(canStart?.() ?? true)) return;
              if (onDevice) device?.run();
              else if (supported) compute(request);
            }}
          >
            {copy.computeButton}
          </button>
        ) : null}
        {device?.available && !disabled ? (
          <DeviceState
            id={deviceStateId}
            state={device.state}
            handedOver={handingOver}
            serviceAsked={serviceAsked}
          />
        ) : null}
        {device?.available && !disabled ? (
          <DeviceProgressPanel state={device.state} returnFocus={button ? own : returnFocus} />
        ) : null}

        {state.phase === "requesting" ? (
          <p className={styles.state}>{copy.computeRequesting}</p>
        ) : null}
        {state.phase === "waiting" ? <JobState state={state} /> : null}
        {state.phase === "done" && state.source !== "static-fallback" ? (
          <p className={styles.state}>
            <Badge tone="good">{copy.computeDone}</Badge>
          </p>
        ) : null}
        {state.phase === "done" && state.source === "static-fallback" ? (
          <p className={styles.state}>{copy.computeStaticFallback}</p>
        ) : null}
        {state.phase === "unavailable" && state.reason != null ? (
          <p className={styles.state}>{failureSentence(computeCopy, state.reason)}</p>
        ) : null}
        {state.phase === "failed" ? (
          <p className={styles.state}>
            {state.reason == null
              ? copy.computeFailed
              : failureSentence(computeCopy, state.reason, state.retryAfterSeconds)}
          </p>
        ) : null}
      </div>

      {!disabled && (state.phase === "waiting" || note !== null) ? (
        <div className={styles.notes}>
          {state.phase === "waiting" ? (
            <p className={styles.note}>{computeCopy.leaveOpen}</p>
          ) : null}
          {note !== null ? (
            <p role="note" className={styles.note}>
              {note}
            </p>
          ) : null}
        </div>
      ) : null}
    </>
  );
}
