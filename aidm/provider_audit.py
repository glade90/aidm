"""DES-035.4 — existing Responses transport audit bridge (no additional calls).

All payloads remain private; trace is a restricted per-turn projection.
"""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from contextvars import ContextVar
from datetime import datetime, timezone
import math
from pathlib import Path
import re
from threading import Lock
from time import perf_counter
from urllib.error import HTTPError
from uuid import uuid4

from aidm.telemetry import ModelRequest, ModelResult, TaskIdentity, TraceConfig, Usage, WorkflowTelemetry, UNAVAILABLE

_TURN = ContextVar("provider_audit_turn", default=None)
_OPERATION = ContextVar("provider_audit_operation", default=UNAVAILABLE)
_TASK = ContextVar("provider_audit_task", default=("DIRECT_RESPONSES", "aidm/combat/live_policy.py", "OpenAIResponsesPolicy._invoke", "UNAVAILABLE", "UNAVAILABLE"))
# Fixed host task/contract identities, not model/player-produced labels.
_TASKS = {
    "INTERPRET": ("DM-01", "aidm/dm/combat_queries.py", "CombatConversationAgent.interpret", "DungeonMaster", "dm_combat_conversation"),
    "HUMAN": ("CB-01", "aidm/combat/party_plan.py", "PartyPlanAgent.propose_plan", "CombatAgent", "combat_round_plan"),
    "INDEPENDENT": ("CB-02", "aidm/combat/party_plan.py", "PartyPlanAgent.propose_plan", "CombatAgent", "combat_round_plan"),
    "EVALUATE_MELEE_MODIFIERS": ("CB-06", "aidm/combat/simple_melee.py", "interpret_melee", "CombatAgent", "melee_modifiers"),
    "EVALUATE_MODIFIERS": ("CB-07", "aidm/combat/modifiers.py", "LegacyModelModifierAgent.interpret", "CombatAgent", "AIDM-DES-001.7.4-LLM-v3"),
    "REPAIR_MODIFIER_JSON": ("CB-08", "aidm/combat/modifiers.py", "LegacyModelModifierAgent.interpret", "CombatAgent", "AIDM-DES-001.7.4-LLM-v3"),
    "RETRY_MODIFIER_INTERPRETATION": ("CB-08", "aidm/combat/modifiers.py", "LegacyModelModifierAgent.interpret", "CombatAgent", "AIDM-DES-001.7.4-LLM-v3"),
    "SAVING_THROW": ("CB-09", "aidm/combat/save_agent.py", "SavingThrowAgent.propose_saving_throw", "CombatAgent", "saving_throw_decision"),
    "INTENT": ("CB-03", "aidm/combat/round_agent.py", "CombatRoundAgent.propose_scoped", "CombatAgent", "intent"),
    "CONDITION_PROPOSAL": ("CB-04", "aidm/combat/round_agent.py", "CombatRoundAgent.propose_condition", "CombatAgent", "condition_proposal"),
    "NARRATE": ("CB-05", "aidm/combat/round_agent.py", "CombatRoundAgent.narrate", "CombatAgent", "narration"),
    "DIRECT_INTENT": ("LG-01", "aidm/combat/live_policy.py", "OpenAIResponsesPolicy.propose", "CombatAgent", "intent"),
    "DIRECT_NARRATION": ("LG-02", "aidm/combat/live_policy.py", "OpenAIResponsesPolicy.narrate", "DungeonMaster", "text"),
}


@contextmanager
def provider_task(name):
    token = _TASK.set(_TASKS.get(name, _TASK.get()))
    operation = _OPERATION.set(name if name in _TASKS else UNAVAILABLE)
    try:
        yield
    finally:
        _OPERATION.reset(operation)
        _TASK.reset(token)


class _Turn:
    def __init__(self, correlation_id, request_id):
        self.correlation_id = correlation_id
        self.request_id = request_id
        self.encounter_id = UNAVAILABLE
        self.round_index = UNAVAILABLE
        self.attempt = 1
        self.last = None
        self.workflow = None
        self.stack = ExitStack()

    def fields(self):
        return {"turn_request_id": self.request_id, "encounter_id": self.encounter_id,
                "round_index": self.round_index}

    def get_workflow(self, audit):
        if self.workflow is None:
            trace = audit.claim_trace(self.correlation_id)
            self.workflow = self.stack.enter_context(WorkflowTelemetry(
                self.correlation_id, trace=trace, best_effort=True).scope())
        return self.workflow


@contextmanager
def audit_turn(correlation_id, request_id):
    """Lazy: no provider invocation means no receipt, summary or trace file."""
    turn = _Turn(correlation_id, request_id)
    token = _TURN.set(turn)
    try:
        with turn.stack:
            yield
    finally:
        _TURN.reset(token)


def audit_round(encounter_id, round_index):
    turn = _TURN.get()
    if turn is not None:
        turn.encounter_id = encounter_id
        turn.round_index = round_index if type(round_index) is int else UNAVAILABLE


def begin_attempt(attempt):
    turn = _TURN.get()
    if turn is not None:
        turn.attempt = attempt
        turn.last = None


# Fixed host-owned DM reason vocabulary. Never record provider text or
# arbitrary exception messages as validation metadata.
_DM_ROUTE_REASONS = frozenset((
    "RESPONSE_SIZE", "INVALID_JSON", "DUPLICATE_FIELD", "RESPONSE_SHAPE",
    "INVALID_ROUTE", "INVALID_ANSWER", "INVALID_EVIDENCE_TYPE",
    "ACTION_ANSWER_PRESENT", "ACTION_HAS_ANSWER_OR_EVIDENCE",
    "ANSWER_REQUIRED", "ACTION_AFTER_REPAIR", "MODEL_CALL_FAILED",
    "SEMANTIC_UNAVAILABLE",
))


def domain_validation(status, layer, *, reason=None):
    """Only fixed outcome, contract and allowlisted reason labels."""
    turn = _TURN.get()
    if turn is None or turn.last is None or turn.workflow is None:
        return
    if status not in ("PASSED", "REJECTED", "NEEDS_RULING", "ERROR"):
        return
    if layer not in ("DM_ROUTE", "ROUND_PLAN", "MODIFIER", "SAVING_THROW", "INTENT", "CONDITION", "NARRATION"):
        return
    fields = {**turn.last, "validation": status, "validation_layer": layer}
    if (layer == "DM_ROUTE" and status != "PASSED" and
            isinstance(reason, str) and reason in _DM_ROUTE_REASONS):
        fields["validation_reason"] = reason
    turn.workflow.validation(fields, failed=status != "PASSED")
    turn.last = None


def _id(value, pattern):
    return value if isinstance(value, str) and re.fullmatch(pattern, value) else UNAVAILABLE


def _number(value):
    return value if type(value) is int and value >= 0 else None


def _provider_model(value):
    # Provider-returned metadata is still untrusted; do not retain arbitrary strings.
    return _id(value, r"(?:gpt-|o[1-9]|chatgpt-|ft:|text-|codex-)[A-Za-z0-9_.:-]{0,140}")


class ProviderResponse(dict):
    """Original decoded JSON plus a server-only header; no change to its keys."""
    def __init__(self, data, request_id=None, http_status=None):
        super().__init__(data)
        self.request_id = request_id
        self.http_status = http_status


class ProviderResponseError(ValueError):
    def __init__(self, request_id=None, http_status=None):
        super().__init__("Invalid provider response")
        self.request_id = request_id
        self.http_status = http_status


def _detail_count(usage, group, field):
    details = usage.get(group)
    count = _number(details.get(field)) if isinstance(details, dict) else None
    return count if count is not None else UNAVAILABLE


def provider_receipt(response=None, error=None):
    data = response if isinstance(response, dict) else {}
    header_id = getattr(response, "request_id", None)
    http_status = getattr(response, "http_status", None)
    if isinstance(error, HTTPError):
        header_id = error.headers.get("x-request-id") if error.headers else None
        http_status = error.code
    elif isinstance(error, ProviderResponseError):
        header_id, http_status = error.request_id, error.http_status
    status = data.get("status")
    if not isinstance(status, str) or status not in ("completed", "incomplete", "failed", "cancelled", "queued", "in_progress"):
        status = UNAVAILABLE
    created = data.get("created_at")
    if type(created) not in (int, float) or created < 0 or created > 253402300799 or (type(created) is float and not math.isfinite(created)):
        created = UNAVAILABLE
    usage = data.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    result = {
        "provider_request_id": _id(header_id, r"(?:req_[A-Za-z0-9_-]{1,120}|[a-fA-F0-9-]{32,36})"),
        "provider_response_id": _id(data.get("id"), r"resp_[A-Za-z0-9_-]{1,120}"),
        "returned_model": _provider_model(data.get("model")),
        "provider_status": status,
        "provider_created_at": created,
        "http_status": http_status if type(http_status) is int and 100 <= http_status <= 599 else UNAVAILABLE,
        "provider_total_tokens": _number(usage.get("total_tokens")) if _number(usage.get("total_tokens")) is not None else UNAVAILABLE,
        "provider_cached_tokens": _detail_count(usage, "input_tokens_details", "cached_tokens"),
        "provider_reasoning_tokens": _detail_count(usage, "output_tokens_details", "reasoning_tokens"),
    }
    output = data.get("output")
    tool_count = (sum(isinstance(item, dict) and item.get("type") in ("function_call", "custom_tool_call")
                      for item in output) if isinstance(output, list) else None)
    return result, Usage(_number(usage.get("input_tokens")), _number(usage.get("output_tokens"))), tool_count


class ProviderAudit:
    """One instance per existing provider policy. Optional next real turn trace."""
    def __init__(self, trace_directory=None):
        self._trace_directory = Path(trace_directory) if trace_directory is not None else None
        self._lock = Lock()

    def claim_trace(self, correlation_id):
        with self._lock:
            directory, self._trace_directory = self._trace_directory, None
        if directory is None:
            return None
        return TraceConfig(correlation_id, directory,
            allowed_fields=frozenset(("store", "status", "type")),
            allowed_text=frozenset(("completed", "incomplete", "failed", "message", "output_text")))

    def call(self, *, model, body, send, parse, live):
        if _TURN.get() is None:
            with audit_turn("provider-" + uuid4().hex, UNAVAILABLE):
                return self.call(model=model, body=body, send=send, parse=parse, live=live)
        turn = _TURN.get()
        workflow = turn.get_workflow(self)
        task_name, path, symbol, agent, contract = _TASK.get()
        # Configured model IDs are host-owned; no provider text is used here.
        safe_model = _provider_model(model) if live else _id(model, r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,159}")
        from aidm.prompt_registry import ResourceInstruction, registry
        origin = {}
        if isinstance(body["instructions"], ResourceInstruction):
            origin = registry().telemetry(task_name, body["instructions"], contract)
        task = TaskIdentity(task_name, "openai", safe_model, path, symbol,
                            contract=contract, agent=agent, attempt=turn.attempt, **origin)
        turn.attempt = 1
        fields = {**turn.fields(), "task": task.task, "task_operation": _OPERATION.get(), "request_id": task.request_id,
                  "attempt": task.attempt}
        turn.last = fields
        receipt = {**turn.fields(), "task_operation": _OPERATION.get(),
                   "max_output_tokens": body["max_output_tokens"], "store": False,
                   "transport_mode": "LIVE_RESPONSES_HTTPS" if live else "INJECTED_TRANSPORT",
                   **provider_receipt()[0], "provider_elapsed_ms": UNAVAILABLE,
                   "request_utc": datetime.now(timezone.utc).isoformat(), "response_text_chars": UNAVAILABLE}
        value = None
        raw = None

        def invoke(_):
            nonlocal raw
            start = perf_counter()
            try:
                raw = send()
            except Exception as exc:
                receipt.update(provider_receipt(error=exc)[0])
                raise
            finally:
                receipt["provider_elapsed_ms"] = round((perf_counter()-start)*1000, 3)
            meta, usage, count = provider_receipt(raw)
            receipt.update(meta)
            return ModelResult(raw if isinstance(raw, dict) else {}, usage, count)

        def validate(_):
            nonlocal value
            value = parse(raw)
            receipt["response_text_chars"] = len(value)
            return True

        workflow.model_call(task, ModelRequest(body["instructions"], {k:v for k,v in body.items() if k!="instructions"}),
                            invoke, validate=validate, receipt=lambda: receipt)
        return value
