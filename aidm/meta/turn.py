"""Player-turn HTTP boundary, built on COSTA's Meta runtime and message contracts.

Purpose: Validate one local player turn and project only player-safe typed outcomes.
Usage: The Meta create_app factory mounts router at POST /api/turn.
Change Log: 2026-11-20 DAVOS — AIDM-DES-013.2 initial mock-first vertical slice.
            2026-11-20 DAVOS — AIDM-DES-025.2 additive typed combat turn/view.

No real combat mechanics or game state lives here. The typed combat view is
strictly an allowlisted projection; an injected Combat Session owns state.
"""

from __future__ import annotations

import asyncio
import json
from collections import OrderedDict
from dataclasses import dataclass
from time import perf_counter
from aidm.logging import log
import re
from typing import Any, Literal

from fastapi import APIRouter, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from aidm.internal_messages import (
    ErrorCode, InternalRequest, InternalResult, ResultStatus, make_request,
    safe_call, safe_failure, make_result,
)
from aidm.meta.geoviewer_view import GeoViewerView
from aidm.meta.runtime import MissingServiceError
from aidm.turn_trace import TraceCompletion, trace_turn

_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")
router = APIRouter()


class CombatTurnIntent(BaseModel):
    """Additive, player-supplied CLAIMS only; server verifies every token/ID."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["START", "ACTION", "DECLARE", "VIEW_LOG", "RESET"]
    fixture_id: str | None = None  # Authoritative server registry verifies eligibility.
    encounter_id: str | None = None
    actor_id: str | None = None
    decision_token: str | None = None
    expected_encounter_version: int | None = Field(default=None, ge=0)
    client_action_id: str | None = None
    log_since_sequence: int | None = Field(default=None, ge=0)
    reconcile_correlation_id: str | None = None  # Read-only receipt for an earlier ACTION/DECLARE.

    @field_validator("fixture_id", "encounter_id", "actor_id", "decision_token", "client_action_id",
                     "reconcile_correlation_id")
    @classmethod
    def safe_combat_identifier(cls, value: str | None) -> str | None:
        if value is not None and _IDENTIFIER.fullmatch(value) is None:
            raise ValueError("Invalid combat identifier")
        return value

    @model_validator(mode="after")
    def require_action_fields(self):
        if self.reconcile_correlation_id is not None and (
            self.kind != "VIEW_LOG" or any(v is not None for v in (
                self.actor_id, self.decision_token, self.expected_encounter_version,
                self.client_action_id, self.fixture_id))
        ):
            raise ValueError("Reconciliation is read-only")
        if self.kind == "ACTION" and any(
            value is None for value in (
                self.encounter_id, self.actor_id, self.decision_token,
                self.expected_encounter_version, self.client_action_id,
            )
        ):
            raise ValueError("Combat ACTION requires current decision metadata")
        if self.kind == "DECLARE" and any(value is None for value in (
                self.encounter_id, self.decision_token,
                self.expected_encounter_version, self.client_action_id)):
            raise ValueError("Combat DECLARE requires current round metadata")
        if self.kind in ("VIEW_LOG", "RESET") and self.encounter_id is None:
            raise ValueError("Combat VIEW_LOG or RESET requires encounter identifier")
        if self.kind in ("ACTION", "DECLARE", "VIEW_LOG") and self.fixture_id is not None:
            raise ValueError("Fixture selection is allowed only for START or RESET")
        return self


class TurnRequest(BaseModel):
    """Existing message-only turns plus optional typed combat intent."""

    model_config = ConfigDict(extra="forbid")
    message: str | None = Field(default=None, max_length=4000)
    session_id: str | None = None
    correlation_id: str | None = None
    speaker_actor_id: str | None = None  # Claim, not combat decision actor/target.
    combat: CombatTurnIntent | None = None

    @field_validator("message")
    @classmethod
    def nonblank_message(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("session_id", "correlation_id", "speaker_actor_id")
    @classmethod
    def safe_identifier(cls, value: str | None) -> str | None:
        if value is not None and _IDENTIFIER.fullmatch(value) is None:
            raise ValueError("Invalid identifier")
        return value

    @model_validator(mode="after")
    def require_text_at_action_time(self):
        if self.speaker_actor_id is not None and (self.combat is None or self.combat.kind not in ("ACTION", "DECLARE")):
            raise ValueError("Character speaker requires a current encounter message")
        # Preserve strict legacy request validation. START/VIEW_LOG are the
        # only permitted typed control turns without player prose.
        if self.combat is not None and self.combat.reconcile_correlation_id is not None and (
            self.session_id is None or self.message
        ):
            raise ValueError("Reconciliation requires the original session and no player message")
        if (self.combat is None or self.combat.kind in ("ACTION", "DECLARE")) and not self.message:
            raise ValueError("Player message required")
        return self


class CombatRollView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attack_face: int | None = None
    attack_die_id: str | None = None
    attack_modifier: int | None = None
    attack_total: int | None = None
    damage_face: int | None = None
    damage_die_id: str | None = None
    damage_modifier: int | None = None
    damage_total: int | None = None
    damage_floor_applied: bool = False
    hit: bool | None = None


class CombatLogView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seq: int = Field(ge=1)
    round: int = Field(ge=1)
    phase: str = Field(max_length=80)
    kind: str = Field(max_length=80)
    text: str = Field(max_length=1000)
    cue: Literal["HIT", "MISS", "FALL", "HOLD", "ROUND", "INITIATIVE",
                 "VICTORY", "DEFEAT", "END", "MORALE"] | None = None
    roll: CombatRollView | None = None


class CombatDecisionView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    actor_id: str | None
    prompt: str = Field(max_length=1000)
    decision_token: str
    allowed_targets: list[str]
    input_kind: Literal["PARTY_DECLARATION", "PARTY_CLARIFICATION", "ACTOR_CLARIFICATION",
                        "REPLACEMENT_TARGET"] | None = None
    input_label: str | None = Field(default=None, max_length=160)


class SpeakerView(BaseModel):
    """Server-projected stable encounter actor identity, never a client name."""
    model_config = ConfigDict(extra="forbid")
    actor_id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=160)


class PartyMemberView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    actor_id: str
    name: str
    hp_current: int = Field(ge=0)
    hp_max: int = Field(ge=0)
    conditions: list[str] = Field(default_factory=list)
    prepared_spells: list[str] = Field(default_factory=list)


class CombatClockView(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    elapsed_game_seconds: int = Field(ge=0)
    encounter_initial_game_seconds: int = Field(ge=0)
    completed_combat_rounds: int = Field(ge=0)
    clock_version: int = Field(ge=0)

    @model_validator(mode="after")
    def consistent(self):
        if self.elapsed_game_seconds < self.encounter_initial_game_seconds:
            raise ValueError("Invalid clock projection")
        return self


class PlayerCombatView(BaseModel):
    """Deliberately narrow public allowlist. No opponent exact HP/AC/secrets."""

    model_config = ConfigDict(extra="forbid")
    encounter_id: str
    fixture_id: str | None = None  # Test/admin scenario code, never an unverified B1 roster.
    fixture_label: str | None = None
    fixture_status: Literal["TEST_ONLY", "READY"] | None = None
    intent_mode: Literal["OFFLINE_SCRIPTED", "LIVE_LLM", "INJECTED_POLICY"] = "OFFLINE_SCRIPTED"
    state_version: int = Field(ge=0)
    current_round: int = Field(ge=1)
    clock: CombatClockView | None = None
    phase_label: str = Field(max_length=80)
    terminal: bool
    outcome: str | None
    awaiting_player: bool
    next_decision: CombatDecisionView | None = None
    new_log_entries: list[CombatLogView]
    log_next_cursor: int = Field(ge=0)
    party_status: list[PartyMemberView] = Field(default_factory=list)
    available_speakers: list[SpeakerView] = Field(default_factory=list)
    geoviewer: GeoViewerView | None = None  # DES-018.2.2 allowlisted battlefield scene
    surviving_party_summary: list[PartyMemberView] | None = None
    deferred_labels: list[str]


class TurnError(BaseModel):
    code: ErrorCode
    message: str


class TurnRecovery(BaseModel):
    correlation_id: str
    state: Literal["PENDING", "RESOLVED", "UNAVAILABLE"]


class TurnResponse(BaseModel):
    status: ResultStatus
    message: str
    request_id: str
    correlation_id: str
    session_id: str | None = None
    simulated: bool = False
    tool_outcome: dict[str, bool] | None = None
    error: TurnError | None = None
    combat: PlayerCombatView | None = None
    player_speaker: SpeakerView | None = None
    response_speaker: SpeakerView | None = None
    recovery: TurnRecovery | None = None


_FALLBACK = {
    ResultStatus.COMPLETED: "The request was processed.",
    ResultStatus.NEEDS_PLAYER_INPUT: "Please clarify your request.",
    ResultStatus.BLOCKED: "That action is not available.",
    ResultStatus.NEEDS_RULING: "That action needs a ruling.",
    ResultStatus.ERROR: "The request could not be completed.",
    ResultStatus.HANDOFF: "The request was handed off; no action is confirmed complete.",
}


def _response(request: InternalRequest, result: InternalResult) -> TurnResponse:
    """Explicit allowlist; never serialize arbitrary result data or event claims."""
    mock = result.status is ResultStatus.COMPLETED and result.data.get("mock") is True
    combat_view = None
    raw_view = result.data.get("combat_view")
    if raw_view is not None:
        try:
            combat_view = PlayerCombatView.model_validate(raw_view)
        except (ValueError, TypeError, ValidationError):
            # Never forward arbitrary or malformed specialist private data.
            return TurnResponse(
                status=ResultStatus.ERROR,
                message="The combat result could not be safely displayed.",
                request_id=request.request_id,
                correlation_id=request.correlation_id,
                session_id=request.session_id,
                error=TurnError(code=ErrorCode.INTERNAL_ERROR,
                                message="The operation could not be completed."),
            )
    player_speaker = response_speaker = None
    try:
        # Only a trusted encounter result can attach an identity. The player
        # claim cannot supply a name or an NPC response label.
        if combat_view is not None:
            roster = {a.actor_id: a.name for a in combat_view.party_status}
            for key in ("player_speaker", "response_speaker"):
                raw = result.data.get(key)
                if raw is None:
                    continue
                ident = SpeakerView.model_validate(raw)
                if roster.get(ident.actor_id) != ident.name:
                    raise ValueError("Speaker is not in the verified party")
                if key == "player_speaker":
                    if request.payload.get("speaker_actor_id") != ident.actor_id:
                        raise ValueError("Speaker mismatch")
                    player_speaker = ident
                else:
                    if ident.actor_id in {a.actor_id for a in combat_view.available_speakers}:
                        raise ValueError("NPC reply cannot impersonate a player speaker")
                    response_speaker = ident
    except (ValueError, TypeError, ValidationError):
        return TurnResponse(status=ResultStatus.ERROR,
            message="The speaker attribution could not be safely displayed.",
            request_id=request.request_id, correlation_id=request.correlation_id,
            session_id=request.session_id,
            error=TurnError(code=ErrorCode.INTERNAL_ERROR, message="The operation could not be completed."))
    return TurnResponse(
        status=result.status,
        message=result.safe_summary or (result.error.message if result.error else _FALLBACK[result.status]),
        request_id=result.request_id,
        correlation_id=result.correlation_id,
        session_id=request.session_id,
        simulated=mock,
        tool_outcome={"mock": True} if mock else None,
        error=TurnError(code=result.error.code, message=result.error.message) if result.error else None,
        combat=combat_view,
        player_speaker=player_speaker, response_speaker=response_speaker,
    )


def _http_status(result: InternalResult) -> int:
    if result.status is ResultStatus.ERROR:
        return 504 if result.error and result.error.code is ErrorCode.TIMEOUT else 503
    return 200


def _json(request: InternalRequest, result: InternalResult, *, status_code: int | None = None) -> JSONResponse:
    public = _response(request, result)
    code = _http_status(result) if status_code is None else status_code
    if public.status is ResultStatus.ERROR and result.status is not ResultStatus.ERROR:
        code = 503  # A malformed proposed public combat view failed projection.
    return JSONResponse(status_code=code, content=public.model_dump(mode="json", exclude={"recovery"}))


async def turn_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Never expose Pydantic's input echo, invalid JSON fragments or tracebacks."""
    boundary = make_request(caller="Meta", capability="dm", operation="player_turn", payload={})
    return _json(
        boundary,
        safe_failure(boundary, ErrorCode.INVALID_INPUT, status=ResultStatus.NEEDS_PLAYER_INPUT),
        status_code=422,
    )


# Retain only the latest ACTION/DECLARE receipt per session, bounded globally.
# This is an ephemeral HTTP receipt, NOT combat state or a resumption API.
# Pending worker protection is independent; eviction never enables a mutation.
_RECEIPT_LIMIT = 256


@dataclass(frozen=True)
class _CombatReceipt:
    boundary: InternalRequest
    encounter_id: str
    task: asyncio.Task


def _recover_combat(boundary, intent, pending, receipts) -> JSONResponse:
    original = intent.reconcile_correlation_id
    receipt = receipts.get(boundary.session_id)

    def reply(state, message, code):
        result = make_result(boundary, ResultStatus.BLOCKED,
                             error_code=code, safe_summary=message)
        public = _response(boundary, result)
        public.recovery = TurnRecovery(correlation_id=original, state=state)
        return JSONResponse(status_code=200, content=public.model_dump(mode="json"),
                            headers={"Cache-Control": "no-store"})

    if (receipt is None or receipt.boundary.correlation_id != original
            or receipt.encounter_id != intent.encounter_id):
        return reply("UNAVAILABLE",
                     "The original combat receipt is unavailable. Inspect the journal; do not repeat the declaration.",
                     ErrorCode.STATE_VERSION_CONFLICT)
    worker = pending.get(boundary.session_id)
    if not receipt.task.done() or (worker is not None and not worker.done()):
        return reply("PENDING", "The original combat request is still running.",
                     ErrorCode.TIMEOUT)
    try:
        result = receipt.task.result()
        public = _response(receipt.boundary, result)
    except (Exception, asyncio.CancelledError):
        public = None
    if (public is None or public.status is ResultStatus.ERROR or public.combat is None
            or public.combat.encounter_id != intent.encounter_id):
        return reply("UNAVAILABLE",
                     "The original worker ended without a verified combat view. Inspect the journal before further play.",
                     ErrorCode.STATE_VERSION_CONFLICT)
    # Project the exact original outcome, not another DM invocation. Identify
    # this read by its own request/correlation ID and separately attest which
    # earlier turn its snapshot and journal delta belong to.
    public.request_id = boundary.request_id
    public.correlation_id = boundary.correlation_id
    public.recovery = TurnRecovery(correlation_id=original, state="RESOLVED")
    return JSONResponse(status_code=200, content=public.model_dump(mode="json"),
                        headers={"Cache-Control": "no-store"})


@router.post("/api/turn", response_model=TurnResponse)
async def player_turn(payload: TurnRequest, request: Request) -> Any:
    """One bounded call to an injected DM; no retries or game-state authority."""
    runtime = request.app.state.meta_runtime
    boundary = make_request(
        caller="Meta", capability="dm", operation="player_turn",
        payload={
            "message": payload.message if payload.message is not None else "",
            **({"speaker_actor_id": payload.speaker_actor_id} if payload.speaker_actor_id is not None else {}),
            **({"combat": payload.combat.model_dump(mode="json", exclude_none=True)}
               if payload.combat is not None else {}),
        },
        correlation_id=payload.correlation_id,
        session_id=payload.session_id,
    )
    pending = getattr(request.app.state, "combat_turn_workers", None)
    if pending is None:
        pending = request.app.state.combat_turn_workers = {}
    receipts = getattr(request.app.state, "combat_turn_receipts", None)
    if receipts is None:
        receipts = request.app.state.combat_turn_receipts = OrderedDict()
    if payload.combat is not None and payload.combat.reconcile_correlation_id is not None:
        # No new trace tab, specialist call, or provider call for receipt polls.
        if not runtime.ready:
            return _json(boundary, safe_failure(boundary, ErrorCode.DEPENDENCY_UNAVAILABLE))
        return _recover_combat(boundary, payload.combat, pending, receipts)

    with runtime.correlation(boundary.correlation_id):
        admitted=perf_counter()
        # Only host startup configuration controls tracing; never browser input.
        archive=request.app.state.html_trace_archive
        live_key=request.headers.get("X-AIDM-Trace-Key")
        # The browser cannot enable tracing on an unarmed host. A per-turn
        # secret capability allows only the originating browser to poll it.
        from aidm.turn_trace import _LIVE_KEY
        live_key=live_key if live_key and _LIVE_KEY.fullmatch(live_key) else None
        enabled=bool(archive is not None and (payload.message or payload.combat))
        reservation=None
        if enabled:
            try:
                reservation=archive.reserve_for(request.headers.get("X-AIDM-Trace-Session-Key"),boundary.session_id)
            except Exception:
                pass
        enabled=reservation is not None
        trace_session,sequence=reservation if enabled else (None,None)
        completion=TraceCompletion(trace_session,sequence) if enabled else None
        trace_operation=payload.combat.kind if payload.combat else "MESSAGE"
        trace_comment=payload.message or (payload.combat.kind if payload.combat else "")
        secret = None
        if enabled:
            try:
                secret=runtime.settings.get_secret("OPENAI_API_KEY")
            except Exception:
                pass
        async def trace_reply(result):
            reply=_json(boundary,result)
            if completion is not None:
                try:
                    # Observe the actual public HTTP response, including a
                    # timeout that can precede the worker's late completion.
                    await asyncio.to_thread(completion.http_finished,json.loads(reply.body),
                                            reply.status_code,round((perf_counter()-admitted)*1000,3))
                except Exception:
                    pass
            return reply

        async def rejected(result):
            # A valid comment refused before dispatch is still a comment tab.
            with trace_turn(boundary.correlation_id,enabled,secret=secret,archive=archive,
                            comment=trace_comment,sequence=sequence,live_key=live_key,
                            session=trace_session,completion=completion,request_id=boundary.request_id,
                            operation=trace_operation) as report:
                if report is not None:
                    try:
                        step=report.start("Meta.player_turn",boundary.payload)
                        report.finish(step,result)
                        report.record_worker(result)
                    except Exception:
                        pass
            return await trace_reply(result)
        if not runtime.ready:
            return await rejected(safe_failure(boundary, ErrorCode.DEPENDENCY_UNAVAILABLE))
        try:
            handler = runtime.registry.get("dm")
        except MissingServiceError:
            return await rejected(safe_failure(boundary, ErrorCode.DEPENDENCY_UNAVAILABLE))
        if not callable(handler):
            return await rejected(safe_failure(boundary, ErrorCode.DEPENDENCY_UNAVAILABLE))
        # Keep the real worker task alive across the HTTP deadline. A timeout
        # cancels waiting, not the synchronous combat operation. Serialize typed
        # combat requests per session at the HTTP boundary so a journal read can
        # report a pending worker immediately rather than queue behind its lock.
        # Combat remains the sole owner of state, decision IDs and roll receipts.
        session_key = boundary.session_id if payload.combat is not None else None
        if session_key is not None:
            previous = pending.get(session_key)
            if previous is not None and not previous.done():
                return await rejected(make_result(boundary, ResultStatus.BLOCKED,
                    error_code=ErrorCode.TIMEOUT,
                    safe_summary="A combat request is still running. Your last verified journal remains available. Check the combat log again before issuing another action."))
        started=perf_counter()
        def timing(event, **fields):
            try:
                log.event(event,{"request_id":boundary.request_id,
                    "elapsed_ms":round((perf_counter()-started)*1000,3),**fields})
            except Exception:
                # Diagnostics must not change the authoritative turn outcome.
                pass

        def worker():
            timing("turn.worker.started")
            with trace_turn(boundary.correlation_id,enabled,secret=secret,archive=archive,
                            comment=trace_comment,sequence=sequence,live_key=live_key,
                            session=trace_session,completion=completion,request_id=boundary.request_id,
                            operation=trace_operation) as report:
                step=None
                if report is not None:
                    try:
                        step=report.start("Meta.player_turn",boundary.payload)
                    except Exception:
                        pass
                try:
                    result=safe_call(boundary,handler,supported_operations=("player_turn",))
                    if report is not None:
                        try:
                            report.finish(step,result)
                            report.record_worker(result)
                        except Exception:
                            pass
                    return result
                finally:
                    timing("turn.worker.finished")

        try:
            # Thread offload keeps ASGI responsive. State-changing combat work
            # may CONTINUE after timeout: no rollback/retry is implied. Clients
            # must VIEW_LOG before reissuing a potentially completed action.
            task = asyncio.create_task(asyncio.to_thread(worker))
            if session_key is not None:
                pending[session_key] = task
                kind = payload.combat.kind
                if kind in ("START", "RESET", "ACTION", "DECLARE"):
                    # Any subsequent mutation invalidates older snapshots.
                    receipts.pop(session_key, None)
                    if kind in ("ACTION", "DECLARE"):
                        receipts[session_key] = _CombatReceipt(
                            boundary, payload.combat.encounter_id, task)
                        while len(receipts) > _RECEIPT_LIMIT:
                            receipts.popitem(last=False)

                def release(completed):
                    # Identity check prevents an old completion from removing a
                    # subsequent request. Consume any exception even if HTTP left.
                    if pending.get(session_key) is completed:
                        pending.pop(session_key, None)
                    if not completed.cancelled():
                        completed.exception()

                task.add_done_callback(release)
            result = await asyncio.wait_for(
                asyncio.shield(task) if session_key is not None else task,
                timeout=runtime.settings.request_timeout_seconds,
            )
        except TimeoutError:
            timing("turn.http.deadline",deadline_seconds=runtime.settings.request_timeout_seconds)
            result = safe_failure(boundary, ErrorCode.TIMEOUT)
        except Exception:
            result = safe_failure(boundary, ErrorCode.INTERNAL_ERROR)
        timing("turn.http.finished",status=result.status.value)
        # The shared safe_call rejects mismatched IDs and fabricated write receipts.
        return await trace_reply(result)
