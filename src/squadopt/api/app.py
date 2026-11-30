"""FastAPI entry point for SquadOpt's read-only HTTP surface."""

from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Final

from fastapi import FastAPI, Query, Request
from fastapi import Path as ApiPath
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHttpException

from squadopt.api.llmopt import intent_routes
from squadopt.api.views import (
    FilePublishedViewStore,
    JsonDocument,
    PublishedViewIntegrityError,
    PublishedViewNotFoundError,
    PublishedViewStore,
)
from squadopt.application.advice_capabilities import MEMBER_WINDOWS, PREDICTION_MODELS
from squadopt.platform import BACKEND_API_VERSION, ApiError, ApiErrorResponse, ApiServiceInfo
from squadopt.platform.advice_documents import AdviceDocumentError
from squadopt.platform.advice_job_spec import AdviceJobSpecConflictError
from squadopt.platform.advice_observability import AdviceMetrics
from squadopt.platform.advice_read import (
    AdviceBackendNotReadyError,
    AdviceNotComputedError,
    AdviceReadStore,
    ChipUnavailableError,
    LeagueNotConnectedError,
    ManagersWordUnavailableError,
    ModelInputsUnavailableError,
    Top100InputsUnavailableError,
    UnknownEntryError,
    UnknownStrategyError,
    UnsupportedAdviceRequestError,
)
from squadopt.platform.advice_submit import (
    AdviceSubmitService,
    DeadlinePassedError,
    IdempotencyConflictError,
    MalformedIdempotencyKeyError,
    OpenJobLimitedError,
    RateLimitedError,
    RunAdmissionError,
    RunReference,
)
from squadopt.platform.api_contract import (
    ADVISE_CHIPS,
    ADVISE_TOP100_WEIGHTS,
    BackendApiContractError,
    DecisionPreferences,
    PreferenceBundle,
)
from squadopt.platform.contributions import ContributionStore
from squadopt.platform.public_entry_advice import PublicEntryAdviceReader
from squadopt.platform.queue_contracts import (
    AdviceQueueError,
    AdviceQueueIntegrityError,
    QueueLockTimeout,
)

DEFAULT_SITE_DATA_ROOT: Final = Path("web") / "public" / "data"
_SEASON_PATTERN: Final = r"^[0-9]{4}-[0-9]{2}$"
# One pattern for the GET query and the POST body: a strategy is a short slug, and
# anything else is refused before it can reach the menu or be echoed in an error.
_STRATEGY_PATTERN: Final = r"^[a-z][a-z0-9._-]{0,63}$"
# Four KiB covers every advice field at its web-client maximum, including up to 45
# preference ids. A larger body is refused unparsed.
ADVICE_BODY_MAX_BYTES: Final = 4096
# A queue transaction holds its lock for milliseconds and gives up after five seconds, so
# a client told to come back in a couple of seconds finds it free.
_QUEUE_BUSY_RETRY_AFTER_SECONDS: Final = 2
# The advice GET's answer when nothing is stored for the request, as its schema states it.
_NOTHING_STORED: Final[dict[int | str, dict[str, Any]]] = {
    204: {"description": "Nothing is stored for this request. The body is empty."}
}
_LOGGER = logging.getLogger(__name__)

SeasonPath = Annotated[str, ApiPath(pattern=_SEASON_PATTERN)]
GameweekPath = Annotated[int, ApiPath(ge=1)]


def _contract_error(
    status_code: int, code: str, message: str, *, retry_after_seconds: int | None = None
) -> JSONResponse:
    document = ApiErrorResponse(ApiError(code=code, message=message)).to_dict()
    headers = None if retry_after_seconds is None else {"Retry-After": str(retry_after_seconds)}
    return JSONResponse(status_code=status_code, content=document, headers=headers)


def _view_response(document: JsonDocument) -> JSONResponse:
    return JSONResponse(content=document, headers={"Cache-Control": "no-cache"})


def _log_exception(message: str, request: Request, error: Exception) -> None:
    _LOGGER.error(
        message,
        exc_info=(type(error), error, error.__traceback__),
        extra={"fields": {"method": request.method, "path": request.url.path}},
    )


@dataclass(frozen=True, slots=True)
class AdviceSelection:
    """One member's advice request, as both advice routes read it."""

    strategy: str
    window: int
    rival_entry_id: int | None
    top100_weight: int
    managers_word: bool
    chip: str | None
    model: str
    preferences: DecisionPreferences
    run: RunReference | None = None
    preference_bundle: PreferenceBundle | None = None


def parse_advice_selection(fields: Mapping[str, Any]) -> AdviceSelection:
    """The AdviseRequestBody schema, enforced in one place for the GET and the POST.

    The POST passes its JSON body and the GET its query values under the body's names, so
    a value both routes hand to this parser is refused with the same message. The GET's
    query declarations still act first: a strategy outside the pattern, a rival below 1, a
    window, top100_weight or rival that is not an integer, a managers_word that is not a
    boolean, or a preferences string over 3000 characters is refused there with the
    framework's contract message ("The request did not match the API contract."). Exactly the
    declared keys (additionalProperties: false), a string strategy, a window the member
    menu offers with bool explicitly refused, and a rival that is null or a positive
    integer. The windows and the models are the application's (``advice_capabilities``).
    Every refusal is a contract error the routes map onto 422: a malformed request is the
    client's mistake, never this process's 500.

    The switches are optional and absent means off: ``top100_weight`` is one of the
    offered settings (an integer, never a bool), ``managers_word`` a boolean.
    """

    allowed = {
        "strategy",
        "window",
        "rival_entry_id",
        "top100_weight",
        "managers_word",
        "chip",
        "model",
        "preferences",
        "run",
        "preference_bundle",
    }
    unexpected = set(fields) - allowed
    if unexpected:
        raise BackendApiContractError(f"Unexpected body fields: {sorted(unexpected)!r}.")
    strategy = fields.get("strategy")
    if not isinstance(strategy, str) or not re.fullmatch(_STRATEGY_PATTERN, strategy):
        raise BackendApiContractError(
            "strategy must be a lowercase slug of at most 64 letters, digits, '.', '_' or '-'."
        )
    window = fields.get("window")
    if isinstance(window, bool) or window not in MEMBER_WINDOWS:
        raise BackendApiContractError("window must be 1, 3, or 5.")
    rival = fields.get("rival_entry_id")
    if rival is not None and (isinstance(rival, bool) or not isinstance(rival, int) or rival < 1):
        raise BackendApiContractError("rival_entry_id must be null or a positive integer.")
    weight = fields.get("top100_weight", 0)
    if (
        isinstance(weight, bool)
        or not isinstance(weight, int)
        or weight not in (ADVISE_TOP100_WEIGHTS)
    ):
        raise BackendApiContractError(
            f"top100_weight must be one of {list(ADVISE_TOP100_WEIGHTS)}."
        )
    word = fields.get("managers_word", False)
    if not isinstance(word, bool):
        raise BackendApiContractError("managers_word must be true or false.")
    chip = fields.get("chip")
    if chip is not None and chip not in ADVISE_CHIPS:
        raise BackendApiContractError("Unknown chip choice.")
    model = fields.get("model", "current")
    if model not in PREDICTION_MODELS:
        raise BackendApiContractError("Unknown prediction model.")
    try:
        preferences = DecisionPreferences.parse(fields.get("preferences", {}))
        preferences.validate_selection(strategy, word, chip, top100_weight=weight)
        run = RunReference.parse(fields["run"]) if "run" in fields else None
        bundle = (
            PreferenceBundle.parse(fields["preference_bundle"])
            if "preference_bundle" in fields
            else None
        )
        if run is not None and window not in (1, 3):
            raise ValueError("Planning runs support one or three weeks.")
    except ValueError as error:
        raise BackendApiContractError(str(error)) from error
    return AdviceSelection(
        strategy, window, rival, weight, word, chip, model, preferences, run, bundle
    )


def create_app(
    *,
    data_root: str | Path = DEFAULT_SITE_DATA_ROOT,
    llmopt_vnext: bool = False,
    llmopt_vnext_three_week: bool = False,
    view_store: PublishedViewStore | None = None,
    advice_store: AdviceReadStore | None = None,
    advice_submit: AdviceSubmitService | None = None,
    public_advice_store: PublicEntryAdviceReader | None = None,
    public_advice_submit: AdviceSubmitService | None = None,
    allowed_origins: tuple[str, ...] = (),
    metrics: AdviceMetrics | None = None,
    queue_depth: Callable[[], int] | None = None,
    jobs_by_status: Callable[[], Mapping[str, int]] | None = None,
    readiness: Callable[[], tuple[bool, Mapping[str, bool]]] | None = None,
    utc_now: Callable[[], datetime] | None = None,
    contributions: ContributionStore | None = None,
) -> FastAPI:
    """Build the API with an injectable read adapter and no solver startup work.

    ``advice_store`` is the on-demand read side; without one (the default, and the
    whole app before this existed) the advice routes answer 503 with an explicit
    code rather than pretending an empty cache is a computed absence.
    """

    store = view_store if view_store is not None else FilePublishedViewStore(data_root)
    application = FastAPI(
        title="SquadOpt API",
        description="Read-only access to published SquadOpt application views.",
        version=BACKEND_API_VERSION,
    )
    identity_store = advice_store if advice_store is not None else public_advice_store
    application.include_router(
        intent_routes(
            llmopt_vnext=llmopt_vnext,
            llmopt_vnext_three_week=llmopt_vnext_three_week,
            server_data_id=identity_store.plan_data_id if identity_store is not None else None,
        )
    )

    @application.exception_handler(RunAdmissionError)
    async def planning_run_error(_request: Request, error: RunAdmissionError) -> JSONResponse:
        return _contract_error(409, error.code, str(error))

    @application.post("/api/v1/llmopt/runs/{run_id}/cancel")
    def cancel_planning_run(run_id: str, request: Request) -> JSONResponse:
        if advice_submit is None:
            return _contract_error(503, "ADVICE_BACKEND_DISABLED", "No advice backend here.")
        current = datetime.now(UTC) if utc_now is None else utc_now()
        try:
            advice_submit.cancel_run(
                run_id,
                at_utc=current.astimezone(UTC).isoformat(),
                client_bucket=request.client.host if request.client else "unknown",
            )
        except ValueError as error:
            if isinstance(error, (RunAdmissionError, RateLimitedError)):
                raise
            return _contract_error(422, "VALIDATION_FAILED", str(error))
        return JSONResponse(
            {"contract_version": "llmopt_run_v1", "run_id": run_id, "closed": True},
            headers={"Cache-Control": "no-store"},
        )

    if contributions is not None:
        from squadopt.api.contributions import ContributionError, contribution_routes

        application.include_router(contribution_routes(contributions, Path(data_root)))

        @application.exception_handler(ContributionError)
        async def contribution_error(_request: Request, error: ContributionError) -> JSONResponse:
            response = _contract_error(
                error.status_code, "CONTRIBUTION_REJECTED", str(error.detail)
            )
            response.headers.update(error.headers or {})
            response.headers["Cache-Control"] = "no-store"
            return response

    if allowed_origins:
        # An allowlist, never a wildcard: the origins are the Pages domains, read from
        # configuration by the composition root. No origins configured means no CORS
        # headers at all, which fails closed.
        if "*" in allowed_origins:
            raise ValueError("The CORS allowlist may not contain a wildcard.")
        from starlette.middleware.cors import CORSMiddleware

        application.add_middleware(
            CORSMiddleware,
            allow_origins=list(allowed_origins),
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type", "Idempotency-Key"],
            # A browser hides every response header it was not told it may read, so
            # without this the page sees the 429 or the 503 and cannot see how long the
            # refusal asked it to wait.
            expose_headers=["Retry-After"],
        )

    @application.exception_handler(PublishedViewNotFoundError)
    async def published_view_not_found(
        _request: Request,
        _error: PublishedViewNotFoundError,
    ) -> JSONResponse:
        return _contract_error(404, "NOT_FOUND", "The requested published view was not found.")

    @application.exception_handler(PublishedViewIntegrityError)
    async def published_view_invalid(
        request: Request,
        error: PublishedViewIntegrityError,
    ) -> JSONResponse:
        _log_exception("api.published_view_invalid", request, error)
        return _contract_error(500, "INTERNAL_ERROR", "The published view is unavailable.")

    @application.exception_handler(RequestValidationError)
    async def request_invalid(
        _request: Request,
        _error: RequestValidationError,
    ) -> JSONResponse:
        return _contract_error(
            422,
            "VALIDATION_FAILED",
            "The request did not match the API contract.",
        )

    @application.exception_handler(StarletteHttpException)
    async def http_error(
        _request: Request,
        error: StarletteHttpException,
    ) -> JSONResponse:
        if error.status_code == 404:
            return _contract_error(404, "NOT_FOUND", "The requested API route was not found.")
        return _contract_error(400, "BAD_REQUEST", "The HTTP request is not supported.")

    @application.exception_handler(Exception)
    async def unexpected_error(request: Request, error: Exception) -> JSONResponse:
        _log_exception("api.unexpected_error", request, error)
        return _contract_error(500, "INTERNAL_ERROR", "The request failed unexpectedly.")

    @application.exception_handler(LeagueNotConnectedError)
    async def league_not_connected(
        _request: Request, error: LeagueNotConnectedError
    ) -> JSONResponse:
        return _contract_error(404, "LEAGUE_NOT_CONNECTED", str(error))

    @application.exception_handler(UnknownEntryError)
    async def unknown_entry(_request: Request, error: UnknownEntryError) -> JSONResponse:
        return _contract_error(404, "UNKNOWN_ENTRY", str(error))

    @application.exception_handler(UnknownStrategyError)
    async def unknown_strategy(_request: Request, error: UnknownStrategyError) -> JSONResponse:
        return _contract_error(404, "UNKNOWN_STRATEGY", str(error))

    @application.exception_handler(AdviceNotComputedError)
    async def advice_not_computed(_request: Request, error: AdviceNotComputedError) -> JSONResponse:
        return _contract_error(404, "NOT_COMPUTED", str(error))

    @application.exception_handler(UnsupportedAdviceRequestError)
    async def unsupported_advice(
        _request: Request, error: UnsupportedAdviceRequestError
    ) -> JSONResponse:
        return _contract_error(422, "UNSUPPORTED_ADVICE_REQUEST", str(error))

    @application.exception_handler(ModelInputsUnavailableError)
    async def model_unavailable(_request: Request, error: ModelInputsUnavailableError) -> Response:
        return _contract_error(422, "MODEL_INPUTS_UNAVAILABLE", str(error))

    @application.exception_handler(Top100InputsUnavailableError)
    async def top100_unavailable(
        _request: Request, error: Top100InputsUnavailableError
    ) -> JSONResponse:
        return _contract_error(422, "TOP100_INPUTS_UNAVAILABLE", str(error))

    @application.exception_handler(ManagersWordUnavailableError)
    async def managers_word_unavailable(
        _request: Request, error: ManagersWordUnavailableError
    ) -> JSONResponse:
        return _contract_error(422, "MANAGERS_WORD_UNAVAILABLE", str(error))

    @application.exception_handler(ChipUnavailableError)
    async def chip_unavailable(_request: Request, error: ChipUnavailableError) -> JSONResponse:
        return _contract_error(422, error.code, str(error))

    @application.exception_handler(MalformedIdempotencyKeyError)
    async def idempotency_key_malformed(
        _request: Request, error: MalformedIdempotencyKeyError
    ) -> JSONResponse:
        return _contract_error(422, "VALIDATION_FAILED", str(error))

    @application.exception_handler(QueueLockTimeout)
    async def queue_busy(_request: Request, _error: QueueLockTimeout) -> JSONResponse:
        # Contention, not a fault: another queue transaction held the lock for the whole
        # bounded wait. Nothing was written, so the same request may simply be sent again.
        return _contract_error(
            503,
            "NOT_READY",
            "The advice queue is busy; try again shortly.",
            retry_after_seconds=_QUEUE_BUSY_RETRY_AFTER_SECONDS,
        )

    @application.exception_handler(AdviceJobSpecConflictError)
    async def spec_conflict(request: Request, error: AdviceJobSpecConflictError) -> JSONResponse:
        _log_exception("api.advice_job_spec_conflict", request, error)
        return _contract_error(
            409,
            "REQUEST_CONFLICT",
            "This request's address already records a different request.",
        )

    @application.exception_handler(AdviceQueueError)
    async def queue_unavailable(request: Request, error: AdviceQueueError) -> JSONResponse:
        # The integrity subclass has its own handler; what reaches here is a queue write
        # that was refused (a job id already taken by a concurrent submission, say).
        _log_exception("api.advice_queue_unavailable", request, error)
        return _contract_error(
            503,
            "QUEUE_UNAVAILABLE",
            "The advice queue could not accept the request; try again shortly.",
            retry_after_seconds=_QUEUE_BUSY_RETRY_AFTER_SECONDS,
        )

    @application.exception_handler(AdviceQueueIntegrityError)
    async def queue_integrity(_request: Request, _error: AdviceQueueIntegrityError) -> JSONResponse:
        return _contract_error(503, "QUEUE_INTEGRITY_ERROR", "The stored job is unavailable.")

    @application.exception_handler(AdviceDocumentError)
    async def advice_document_invalid(request: Request, error: AdviceDocumentError) -> JSONResponse:
        _log_exception("api.advice_document_invalid", request, error)
        return _contract_error(500, "INTERNAL_ERROR", "The stored advice is unavailable.")

    @application.exception_handler(AdviceBackendNotReadyError)
    async def advice_not_ready(
        _request: Request, error: AdviceBackendNotReadyError
    ) -> JSONResponse:
        return _contract_error(503, "NOT_READY", str(error))

    @application.exception_handler(IdempotencyConflictError)
    async def idempotency_conflict(
        _request: Request, error: IdempotencyConflictError
    ) -> JSONResponse:
        return _contract_error(409, "IDEMPOTENCY_CONFLICT", str(error))

    @application.exception_handler(RateLimitedError)
    async def rate_limited(_request: Request, error: RateLimitedError) -> JSONResponse:
        return _contract_error(
            429, "RATE_LIMITED", str(error), retry_after_seconds=error.retry_after_seconds
        )

    @application.exception_handler(OpenJobLimitedError)
    async def open_job_limited(_request: Request, _error: OpenJobLimitedError) -> JSONResponse:
        if metrics is not None:
            metrics.increment("advice_open_job_refused_total")
        message = (
            "This connection already has several computations open. "
            "Wait for one to finish, then try again."
        )
        document = ApiErrorResponse(
            ApiError(
                code="OPEN_JOB_LIMITED",
                message=message,
                details={
                    "public_reason": {
                        "en": message,
                        "tr": (
                            "Bu bağlant\u0131da zaten birkaç hesaplama aç\u0131k. "
                            "Birinin bitmesini bekleyip yeniden dene."
                        ),
                    }
                },
            )
        ).to_dict()
        return JSONResponse(status_code=429, content=document)

    @application.exception_handler(DeadlinePassedError)
    async def deadline_passed(_request: Request, _error: DeadlinePassedError) -> JSONResponse:
        if metrics is not None:
            metrics.increment("advice_deadline_refused_total")
        message = "This gameweek's deadline has passed. Previously computed plans remain available."
        document = ApiErrorResponse(
            ApiError(
                code="DEADLINE_PASSED",
                message=message,
                details={
                    "public_reason": {
                        "en": message,
                        "tr": (
                            "Bu oyun haftas\u0131n\u0131n son tarihi geçti. "
                            "Önceden hesaplanan planlara erişebilirsin."
                        ),
                    }
                },
            )
        ).to_dict()
        return JSONResponse(status_code=422, content=document)

    @application.get("/api/v1/leagues/{league_id}", response_class=JSONResponse)
    def league_state(league_id: Annotated[int, ApiPath(ge=1)]) -> JSONResponse:
        if advice_store is None:
            return _contract_error(503, "ADVICE_BACKEND_DISABLED", "No advice backend here.")
        return JSONResponse(
            content=advice_store.league_state(league_id),
            headers={"Cache-Control": "no-cache"},
        )

    @application.get("/api/v1/leagues/{league_id}/capabilities", response_class=JSONResponse)
    def league_capabilities(league_id: Annotated[int, ApiPath(ge=1)]) -> JSONResponse:
        """What may be asked right now, so a page enables only the controls that answer."""

        if advice_store is None:
            return _contract_error(503, "ADVICE_BACKEND_DISABLED", "No advice backend here.")
        return JSONResponse(
            content=advice_store.league_capabilities(league_id),
            headers={"Cache-Control": "no-cache"},
        )

    @application.get(
        "/api/v1/public/leagues/{league_id}/entries/{entry_id}/capabilities",
        response_class=JSONResponse,
    )
    def public_capabilities(
        league_id: Annotated[int, ApiPath(ge=0)], entry_id: Annotated[int, ApiPath(ge=1)]
    ) -> JSONResponse:
        """What may be asked for a team outside the published leagues; league 0 is a team alone."""

        if public_advice_store is None:
            return _contract_error(503, "ADVICE_BACKEND_DISABLED", "No advice backend here.")
        return JSONResponse(
            content=public_advice_store.public_capabilities(league_id, entry_id),
            headers={"Cache-Control": "no-cache"},
        )

    @application.get(
        "/api/v1/public/leagues/{league_id}/entries/{entry_id}/advice",
        response_class=Response,
        responses=_NOTHING_STORED,
    )
    @application.get(
        "/api/v1/leagues/{league_id}/entries/{entry_id}/advice",
        response_class=Response,
        responses=_NOTHING_STORED,
    )
    def read_advice(
        request: Request,
        league_id: Annotated[int, ApiPath(ge=0)],
        entry_id: Annotated[int, ApiPath(ge=1)],
        strategy: Annotated[str, Query(pattern=_STRATEGY_PATTERN)],
        window: Annotated[int, Query()],
        rival: Annotated[int | None, Query(ge=1)] = None,
        top100_weight: Annotated[int, Query()] = 0,
        managers_word: Annotated[bool, Query()] = False,
        chip: Annotated[str | None, Query()] = None,
        model: Annotated[str, Query()] = "current",
        preferences: Annotated[str | None, Query(max_length=3000)] = None,
        preference_bundle: Annotated[str | None, Query(max_length=ADVICE_BODY_MAX_BYTES)] = None,
    ) -> Response:
        if league_id == 0 and not request.url.path.startswith("/api/v1/public/"):
            return _contract_error(422, "VALIDATION_FAILED", "A league id must be positive.")
        reader = (
            public_advice_store if request.url.path.startswith("/api/v1/public/") else advice_store
        )
        if reader is None:
            return _contract_error(503, "ADVICE_BACKEND_DISABLED", "No advice backend here.")
        try:
            selection = parse_advice_selection(
                {
                    "strategy": strategy,
                    "window": window,
                    "rival_entry_id": rival,
                    "top100_weight": top100_weight,
                    "managers_word": managers_word,
                    "chip": chip,
                    "model": model,
                    "preferences": json.loads(preferences) if preferences is not None else {},
                    **(
                        {"preference_bundle": json.loads(preference_bundle)}
                        if preference_bundle is not None
                        else {}
                    ),
                }
            )
        except ValueError as error:
            return _contract_error(422, "VALIDATION_FAILED", str(error))
        try:
            payload = reader.read_advice(
                league_id=league_id,
                entry_id=entry_id,
                strategy=selection.strategy,
                window=selection.window,
                rival_entry_id=selection.rival_entry_id,
                top100_weight=selection.top100_weight,
                managers_word=selection.managers_word,
                chip=selection.chip,
                model=selection.model,
                preferences=selection.preferences,
                preference_bundle=selection.preference_bundle,
            )
        except AdviceNotComputedError:
            # Nothing stored for this request, a public team whose inputs are not prepared
            # yet included, is an answer and not a failure: 204 with no body. The browser
            # logged the 404 this used to be as a failed load on every member tool page that
            # reads the store on open. Every other route that meets this error keeps its 404.
            if metrics is not None:
                metrics.cache_miss()
            return Response(status_code=204, headers={"Cache-Control": "no-cache"})
        except (LeagueNotConnectedError, UnknownEntryError, UnknownStrategyError) as error:
            if metrics is not None:
                metrics.rejected(type(error).__name__)
            raise
        if metrics is not None:
            metrics.cache_hit()
        # The cache holds the exact published bytes; serving them unparsed keeps the
        # api a reader and the answer identical wherever it is read from.
        return Response(
            content=payload,
            media_type="application/json",
            headers={"Cache-Control": "no-cache"},
        )

    @application.post(
        "/api/v1/public/leagues/{league_id}/entries/{entry_id}/advice", response_class=Response
    )
    @application.post(
        "/api/v1/leagues/{league_id}/entries/{entry_id}/advice",
        response_class=Response,
    )
    async def request_advice(
        request: Request,
        league_id: Annotated[int, ApiPath(ge=0)],
        entry_id: Annotated[int, ApiPath(ge=1)],
    ) -> Response:
        if league_id == 0 and not request.url.path.startswith("/api/v1/public/"):
            return _contract_error(422, "VALIDATION_FAILED", "A league id must be positive.")
        submitter = (
            public_advice_submit
            if request.url.path.startswith("/api/v1/public/")
            else advice_submit
        )
        if submitter is None:
            return _contract_error(503, "ADVICE_BACKEND_DISABLED", "No advice backend here.")
        # A cross-site form can send text/plain without a CORS preflight; only a JSON body
        # is read, so such a request files no job. Media types ignore case and parameters.
        media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if media_type != "application/json":
            return _contract_error(
                415, "UNSUPPORTED_MEDIA_TYPE", "The POST body must be sent as application/json."
            )
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > ADVICE_BODY_MAX_BYTES:
                return _contract_error(
                    413,
                    "PAYLOAD_TOO_LARGE",
                    f"The POST body may be at most {ADVICE_BODY_MAX_BYTES} bytes.",
                )
            raw.extend(chunk)
        try:
            body = json.loads(raw)
        except (ValueError, RecursionError):
            return _contract_error(422, "VALIDATION_FAILED", "The POST body must be JSON.")
        if not isinstance(body, dict):
            return _contract_error(422, "VALIDATION_FAILED", "The POST body must be an object.")
        try:
            selection = parse_advice_selection(body)
        except BackendApiContractError as error:
            return _contract_error(422, "VALIDATION_FAILED", str(error))
        current = datetime.now(UTC) if utc_now is None else utc_now()
        if current.tzinfo is None or current.utcoffset() is None:
            raise ValueError("utc_now must return a timezone-aware datetime.")

        # submit reads the cache and writes the queue on disk. Called directly from this
        # async route it ran on the event loop and held every other request, /health
        # included, until it returned; the plain-def routes already run in the thread pool.
        outcome = await run_in_threadpool(
            submitter.submit,
            league_id=league_id,
            entry_id=entry_id,
            strategy=selection.strategy,
            window=selection.window,
            rival_entry_id=selection.rival_entry_id,
            idempotency_key=request.headers.get("Idempotency-Key"),
            client_bucket=request.client.host if request.client else "unknown",
            at_utc=current.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            top100_weight=selection.top100_weight,
            managers_word=selection.managers_word,
            chip=selection.chip,
            model=selection.model,
            preferences=selection.preferences,
            preference_bundle=selection.preference_bundle,
            run=selection.run,
        )
        if outcome.kind == "hit" and outcome.payload is not None:
            if metrics is not None:
                metrics.cache_hit()
            return Response(
                content=outcome.payload,
                media_type="application/json",
                headers={"Cache-Control": "no-cache"},
            )
        assert outcome.job is not None
        if metrics is not None:
            metrics.cache_miss()
            metrics.increment("advice_jobs_submitted_total")
        return JSONResponse(
            status_code=202,
            content={"job_id": outcome.job.job_id, "status": outcome.job.status},
        )

    @application.get("/api/v1/advice-jobs/{job_id}", response_class=JSONResponse)
    def advice_job(job_id: str) -> JSONResponse:
        if advice_submit is None:
            return _contract_error(503, "ADVICE_BACKEND_DISABLED", "No advice backend here.")
        try:
            view = advice_submit.public_job_view(job_id)
        except AdviceQueueIntegrityError:
            raise
        except AdviceQueueError:
            return _contract_error(404, "NOT_FOUND", "No such advice job.")
        if view is None:
            return _contract_error(404, "NOT_FOUND", "No such advice job.")
        return JSONResponse(content=view, headers={"Cache-Control": "no-cache"})

    @application.get("/metrics", response_class=Response)
    def metrics_endpoint() -> Response:
        if metrics is None:
            return _contract_error(404, "NOT_FOUND", "Metrics are not enabled here.")
        statuses = jobs_by_status() if jobs_by_status is not None else None
        depth: int | None
        if statuses is not None:
            depth = statuses.get("queued", 0) + statuses.get("running", 0)
        else:
            depth = queue_depth() if queue_depth is not None else None
        return Response(
            content=metrics.render(queue_depth=depth, jobs_by_status=statuses),
            media_type="text/plain; version=0.0.4",
        )

    @application.get("/ready", response_class=JSONResponse)
    def ready() -> JSONResponse:
        """Readiness, apart from liveness: folded into one, a full disk looks healthy.

        Without an injected probe the endpoint still looks before it answers: the
        read-only deployment serves the published tree, so an unreadable data root
        means not ready, whatever the process's own health says. Deployments with an
        advice backend inject the full probe (context, cache, league tree, a live worker,
        a queue that moves) and this default never applies to them.

        The body is the verdict and one boolean per check, never a path, an age or a
        count: it is served publicly, beside ``/health``. ``/health`` stays liveness only
        and touches no dependency, because the container probes and the logon watcher act
        on it.
        """

        if readiness is None:
            root = Path(data_root)
            data_root_readable = root.is_dir() and os.access(root, os.R_OK)
            return JSONResponse(
                status_code=200 if data_root_readable else 503,
                content={
                    "ready": data_root_readable,
                    "mode": "static",
                    "checks": {"site_data_root": data_root_readable},
                },
            )
        ok, checks = readiness()
        return JSONResponse(
            status_code=200 if ok else 503,
            content={"ready": ok, "checks": dict(checks)},
        )

    @application.get("/health", response_class=JSONResponse)
    def health() -> JSONResponse:
        return JSONResponse(content=ApiServiceInfo().to_dict())

    @application.get("/api/v1/info", response_class=JSONResponse)
    def info() -> JSONResponse:
        return JSONResponse(content=ApiServiceInfo().to_dict())

    @application.get("/api/v1/seasons", response_class=JSONResponse)
    def seasons() -> JSONResponse:
        return _view_response(store.seasons())

    @application.get("/api/v1/seasons/{season}/status", response_class=JSONResponse)
    def season_status(season: SeasonPath) -> JSONResponse:
        return _view_response(store.season_status(season))

    @application.get("/api/v1/seasons/{season}/league", response_class=JSONResponse)
    def league(season: SeasonPath) -> JSONResponse:
        return _view_response(store.league(season))

    @application.get("/api/v1/seasons/{season}/ledger", response_class=JSONResponse)
    def ledger(season: SeasonPath) -> JSONResponse:
        return _view_response(store.ledger(season))

    @application.get(
        "/api/v1/seasons/{season}/gameweeks/{gameweek}/recommendation",
        response_class=JSONResponse,
    )
    def recommendation(season: SeasonPath, gameweek: GameweekPath) -> JSONResponse:
        return _view_response(store.recommendation(season, gameweek))

    @application.get(
        "/api/v1/seasons/{season}/gameweeks/{gameweek}/pool",
        response_class=JSONResponse,
    )
    def pool(season: SeasonPath, gameweek: GameweekPath) -> JSONResponse:
        return _view_response(store.pool(season, gameweek))

    return application


app = create_app()

__all__ = ["DEFAULT_SITE_DATA_ROOT", "app", "create_app"]
