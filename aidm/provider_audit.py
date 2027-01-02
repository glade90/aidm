"""DES-035.4 — existing Responses transport audit bridge (no additional calls).

All payloads remain private; trace is a restricted per-turn projection.
"""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from contextvars import ContextVar
from datetime import datetime, timezone
import math
import json
from pathlib import Path
import re
from threading import Lock
from time import perf_counter
from urllib.error import HTTPError
from uuid import uuid4

from aidm.turn_trace import current as html_trace
from aidm.telemetry import ModelRequest, ModelResult, TaskIdentity, TraceConfig, Usage, WorkflowTelemetry, UNAVAILABLE

_TURN = ContextVar("provider_audit_turn", default=None)
_OPERATION = ContextVar("provider_audit_operation", default=UNAVAILABLE)
_TASK = ContextVar("provider_audit_task", default=("DIRECT_RESPONSES", "aidm/combat/live_policy.py", "OpenAIResponsesPolicy._invoke", "UNAVAILABLE", "UNAVAILABLE"))
# Fixed host task/contract identities, not model/player-produced labels.
_TASKS = {
    "INTERPRET": ("DM-01", "aidm/dm/combat_queries.py", "CombatConversationAgent.interpret", "DungeonMaster", "dm_combat_conversation"),
    "HUMAN": ("CB-01", "aidm/combat/party_plan.py", "PartyPlanAgent.propose_plan", "CombatAgent", "combat_round_plan"),
    "INDEPENDENT": ("CB-02", "aidm/combat/party_plan.py", "PartyPlanAgent.propose_plan", "CombatAgent", "combat_round_plan"),
    "EVALUATE_BATCH_MODIFIERS": ("CB-06", "aidm/combat/batch_modifiers.py", "BatchModifierAgent.assess", "CombatAgent", "melee_modifiers"),
    "EVALUATE_MELEE_MODIFIERS": ("CB-06", "aidm/combat/simple_melee.py", "interpret_melee", "CombatAgent", "melee_modifiers"),
    "EVALUATE_MODIFIERS": ("CB-07", "aidm/combat/modifiers.py", "LegacyModelModifierAgent.interpret", "CombatAgent", "AIDM-DES-001.7.4-LLM-v3"),
    "REPAIR_MODIFIER_JSON": ("CB-08", "aidm/combat/modifiers.py", "LegacyModelModifierAgent.interpret", "CombatAgent", "AIDM-DES-001.7.4-LLM-v3"),
    "RETRY_MODIFIER_INTERPRETATION": ("CB-08", "aidm/combat/modifiers.py", "LegacyModelModifierAgent.interpret", "CombatAgent", "AIDM-DES-001.7.4-LLM-v3"),
    "SAVING_THROW": ("CB-09", "aidm/combat/save_agent.py", "SavingThrowAgent.propose_saving_throw", "CombatAgent", "saving_throw_decision"),
    "INTERPRET_ACTIVE_EFFECTS": ("CB-10", "aidm/combat/effect_rules.py", "EffectInterpreter.interpret", "CombatAgent", "active_effect_rules"),
    "READ_SPELL": ("CB-11", "aidm/combat/spell_rules.py", "SpellReader.read", "CombatAgent", "spell_reading"),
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


def prepare_parallel_audit(audit):
    """Initialize the parent workflow in its owning context before fan-out."""
    parent=_TURN.get()
    if parent is not None:
        parent.get_workflow(audit)
    return parent


@contextmanager
def independent_audit_branch(parent):
    """Isolate attempts and validation receipts; share only the scoped sink.

    Caller must join all branches before the parent workflow exits. No
    provider trace is re-armed and no parallel branch closes the shared sink.
    """
    if parent is None:
        yield
        return
    child=_Turn(parent.correlation_id,parent.request_id)
    child.encounter_id=parent.encounter_id
    child.round_index=parent.round_index
    child.workflow=parent.workflow
    token=_TURN.set(child)
    try:
        yield
    finally:
        _TURN.reset(token)


def audit_round(encounter_id, round_index):
    turn = _TURN.get()
    if turn is not None:
        turn.encounter_id = encounter_id
        turn.round_index = round_index if type(round_index) is int else UNAVAILABLE


def current_attempt():
    turn = _TURN.get()
    return turn.attempt if turn is not None else 1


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


_ROUND_PLAN_REASONS = frozenset((
    "PROPOSAL_BUDGET_EXHAUSTED", "DUPLICATE_FIELD", "INVALID_JSON", "PROPOSAL_SHAPE",
    "PROPOSAL_FIELDS", "PLAN_HAS_CLARIFICATION", "EXPLANATION_REQUIRED",
    "UNSUPPORTED_HAS_ORDERS", "ORDER_SHAPE", "ORDER_FIELDS", "DUPLICATE_ACTOR",
    "MODEL_UNAVAILABLE", "ACTOR_NOT_AUTHORISED", "HUMAN_PROVENANCE",
    "INHERITANCE_NOT_EXACT", "EXPLICIT_HAS_INHERITANCE", "AGENT_PROVENANCE",
    "UNAUTHORISED_DELAY_SOURCE", "ILLEGAL_WEAPON_OR_ACTION", "MOVEMENT_PATH_REJECTED", "MOVEMENT_REPAIR_CHANGED_ACTION", "HOLD_HAS_TARGET",
    "ILLEGAL_TARGET", "UNTYPED_PROPOSAL", "INVALID_CLARIFICATION_ACTOR",
    "DRAFT_ACTOR_CHANGED", "INCOMPLETE_PLAN", "AUTONOMOUS_AMBIGUITY",
    "CLARIFICATION_ALREADY_RESOLVED", "INDEPENDENT_RULE_UNRESOLVED",
    "INDEPENDENT_ACTION_UNAVAILABLE", "UNJUSTIFIED_HOLD",
    "COLLECTIVE_OBSTRUCTION", "STRATEGIC_ASSESSMENT_REQUIRED", "INVALID_STRATEGIC_ASSESSMENT", "COLLECTIVE_PATH_REQUIRED",
    # DES-018.2.3: an autonomous combatant's light handling (fixed labels only; no ids, quotes or reasons are recorded).
    "INVALID_LIGHT_COMMANDS", "INVALID_LIGHT_COMMAND", "DUPLICATE_LIGHT_COMMAND", "LIGHT_ACTOR_NOT_AUTHORISED",
    "LIGHT_COMMAND_LIMIT", "LIGHT_SOURCE_CONFLICT", "LIGHT_COMMAND_REFUSED", "LIGHT_ACTION_REPLACES_ATTACK",
    # DES-001.4.2: a player's order to cast or release a spell, and what a creature under somebody's influence owes.
    "SPELL_DETAILS_REQUIRED", "SPELL_IS_THE_WHOLE_ACTION", "SPELL_ORDER_REQUIRED",
    "INFLUENCED_ACTOR_NAMES_ITS_TARGET", "NPC_MANDATE_REASON_REQUIRED",
    # The rest of what the round planner can be sent back for: without these the log said REJECTED and not why.
    "CLARIFICATION_NO_PROGRESS", "RESOLVED_INTENT_REJECTED", "RESOLVED_TARGET_CHANGED", "UNAUTHORISED_WEAPON_PROPOSAL",
    "WEAPON_SWITCH_REQUIRES_EXPLICIT_CHOICE", "INVALID_TARGET_POLICY", "INVALID_TACTICAL_MANEUVER",
    "UNJUSTIFIED_TACTICAL_MANEUVER", "UNBOUND_OFFENSIVE_MOVEMENT",
))


# Why the host did not use what the model read from a rule text. Without these the log said REJECTED and not why.
_READING_REASONS = frozenset(("NEEDS_RULING", "NOT_ACCEPTED", "NOT_READABLE"))


def domain_validation(status, layer, *, reason=None, host_refusal=None):
    """Only fixed outcome, contract and allowlisted reason labels.

    host_refusal: the referee's own code for an order that was understood and is not possible now (the DM asks again).
    """
    turn = _TURN.get()
    if turn is None or turn.last is None or turn.workflow is None:
        return
    if status not in ("PASSED", "REJECTED", "NEEDS_RULING", "ERROR"):
        return
    if layer not in ("DM_ROUTE", "ROUND_PLAN", "MODIFIER", "SAVING_THROW", "INTENT", "CONDITION", "NARRATION", "TRANSPORT",
                     "ACTIVE_EFFECT", "SPELL_READING"):
        return
    fields = {**turn.last, "validation": status, "validation_layer": layer}
    reasons = {"DM_ROUTE": _DM_ROUTE_REASONS, "ROUND_PLAN": _ROUND_PLAN_REASONS,
               "ACTIVE_EFFECT": _READING_REASONS, "SPELL_READING": _READING_REASONS}
    if (status != "PASSED" and isinstance(reason, str) and
            reason in reasons.get(layer, ())):
        fields["validation_reason"] = reason
    if isinstance(host_refusal, str) and re.fullmatch(r"[A-Z][A-Z_]{2,39}", host_refusal):
        fields["host_refusal"] = host_refusal
    turn.workflow.validation(fields, failed=status != "PASSED")
    report=html_trace()
    if report is not None:
        try:
            report.provider("Domain validation",fields,fields)
        except Exception:
            pass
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
    def __init__(self, data, request_id=None, http_status=None, *, raw_body=None):
        super().__init__(data)
        self.request_id = request_id
        self.http_status = http_status
        self.raw_body = raw_body


class ProviderResponseError(ValueError):
    def __init__(self, request_id=None, http_status=None, *, raw_body=None):
        super().__init__("Invalid provider response")
        self.request_id = request_id
        self.http_status = http_status
        self.raw_body = raw_body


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
    def __init__(self, trace_directory=None, *, full_payload=False, secret=None):
        if type(full_payload) is not bool or (full_payload and (
                trace_directory is None or not isinstance(secret, str) or not secret)):
            raise ValueError("Invalid private provider trace configuration")
        self._full_payload = full_payload
        self._secret = secret if full_payload else None
        self._trace_directory = Path(trace_directory) if trace_directory is not None else None
        self._lock = Lock()

    def claim_trace(self, correlation_id):
        with self._lock:
            directory, self._trace_directory = self._trace_directory, None
        if directory is None:
            return None
        return TraceConfig(correlation_id, directory,
            allowed_fields=frozenset(("store", "status", "type")),
            allowed_text=frozenset(("completed", "incomplete", "failed", "message", "output_text")),
            full_provider_payload=self._full_payload)

    def _private_payload(self, workflow, event, fields, payload):
        """Capture bounded replay data only in an armed private trace.

        Never pass headers, request objects, environment or exception text.
        If the configured credential or recognizable credential material
        occurs in payload content, omit that payload rather than corrupting
        an ostensibly exact replay. Diagnostic failure never repeats a call.
        """
        report=html_trace()
        if report is None and (not self._full_payload or not workflow.full_provider_trace_active):
            return
        try:
            serialized = json.dumps(payload, ensure_ascii=False, allow_nan=False)
            if len(serialized.encode("utf-8")) > 2_000_000:
                payload = {"capture_status": "SIZE_LIMIT"}
            elif ((self._secret and (
                        self._secret in serialized or
                        json.dumps(self._secret, ensure_ascii=False)[1:-1] in serialized))
                  or re.search(r"(?i)\bBearer\s+[^\s\"\\]+|\bsk-[A-Za-z0-9_-]{12,}|"
                               r"\b(?:password|api[_ -]?key|authorization)\s*[:=]\s*\S+",
                               serialized)):
                payload = {"capture_status": "SECRET_OMITTED"}
            if report is not None:
                report.provider(event,fields,payload)
            if self._full_payload and workflow.full_provider_trace_active:
                workflow.provider_payload(event, fields, payload)
        except Exception:
            # No payload or exception message in ordinary diagnostics.
            workflow._diagnostic_failure()

    @staticmethod
    def _wire_text(raw):
        if not isinstance(raw, bytes):
            return None
        try:
            return raw.decode("utf-8")
        except UnicodeError:
            return None

    def call(self, *, model, body, send, parse, live, wire_body=None,
             logical_attempt=None, transport_attempt=1):
        if _TURN.get() is None:
            with audit_turn("provider-" + uuid4().hex, UNAVAILABLE):
                return self.call(model=model, body=body, send=send, parse=parse, live=live, wire_body=wire_body,
                                 logical_attempt=logical_attempt, transport_attempt=transport_attempt)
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
                            contract=contract, agent=agent,
                            attempt=turn.attempt if logical_attempt is None else logical_attempt, **origin)
        turn.attempt = 1
        fields = {**turn.fields(), "task": task.task, "task_operation": _OPERATION.get(), "request_id": task.request_id,
                  "attempt": task.attempt, "transport_attempt": transport_attempt}
        turn.last = fields
        debug_fields = {**task.fields(), **turn.fields(), "task_operation": _OPERATION.get(), "transport_attempt": transport_attempt}
        if workflow.full_provider_trace_active or html_trace() is not None:
            wire_text = self._wire_text(wire_body)
            self._private_payload(workflow, "llm.debug.request", debug_fields, {
                "capture_status": "CAPTURED", "rendered_instructions": body["instructions"],
                "input_text": body["input"], "request_body": wire_text,
                "wire_body_available": wire_text is not None,
            })
        receipt = {**turn.fields(), "task_operation": _OPERATION.get(), "transport_attempt": transport_attempt,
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
                if workflow.full_provider_trace_active or html_trace() is not None:
                    # Only bounded successful HTTP response bodies retained
                    # on decode failure, not provider HTTP error bodies.
                    raw_text = self._wire_text(exc.raw_body) if (
                        isinstance(exc, ProviderResponseError) and
                        type(exc.http_status) is int and 200 <= exc.http_status < 300) else None
                    self._private_payload(workflow, "llm.debug.parse_failure", debug_fields, {
                        "stage": "TRANSPORT_OR_WIRE_DECODE", "exception_type": type(exc).__name__,
                        "raw_response_body": raw_text,
                        "wire_body_available": raw_text is not None,
                    })
                raise
            finally:
                receipt["provider_elapsed_ms"] = round((perf_counter()-start)*1000, 3)
            meta, usage, count = provider_receipt(raw)
            receipt.update(meta)
            if workflow.full_provider_trace_active or html_trace() is not None:
                raw_text = self._wire_text(getattr(raw, "raw_body", None))
                self._private_payload(workflow, "llm.debug.response", {**debug_fields, **meta}, {
                    "capture_status": "CAPTURED", "raw_response_body": raw_text,
                    "wire_body_available": raw_text is not None,
                    "decoded_response": raw if isinstance(raw, dict) else None,
                })
            return ModelResult(raw if isinstance(raw, dict) else {}, usage, count)

        def validate(_):
            nonlocal value
            try:
                value = parse(raw)
            except Exception as exc:
                if workflow.full_provider_trace_active or html_trace() is not None:
                    self._private_payload(workflow, "llm.debug.parse_failure", debug_fields, {
                        "stage": "OUTPUT_EXTRACTION", "exception_type": type(exc).__name__,
                    })
                raise
            if workflow.full_provider_trace_active or html_trace() is not None:
                proposal = None
                parse_status = "NOT_STRUCTURED"
                if "text" in body:
                    try:
                        proposal = json.loads(value)
                        parse_status = "DECODED"
                    except (ValueError, TypeError, RecursionError):
                        parse_status = "INVALID_JSON"
                self._private_payload(workflow, "llm.debug.extracted", debug_fields, {
                    "extracted_text": value, "json_decode_status": parse_status,
                    "decoded_proposal": proposal,
                })
            receipt["response_text_chars"] = len(value)
            return True

        try:
            workflow.model_call(task, ModelRequest(body["instructions"], {k:v for k,v in body.items() if k!="instructions"}),
                                invoke, validate=validate, receipt=lambda: receipt)
        finally:
            report=html_trace()
            if report is not None:
                try:
                    report.provider("Provider receipt",debug_fields,receipt)
                except Exception:
                    pass
        return value

