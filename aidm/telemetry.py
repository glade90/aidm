"""DES-035.2 — provider-neutral synchronous diagnostic telemetry.

No real provider, game-state authority, replay engine or network dependency.
Only host-owned identifiers belong in metadata; payloads never enter normal logs.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
from time import perf_counter
from threading import RLock
from typing import Any, Callable, Mapping
from uuid import uuid4

from aidm.logging import log, _identity

UNAVAILABLE = "UNAVAILABLE"
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,159}\Z")
_DENY = re.compile(r"secret|password|credential|authorization|api.?key|token|private|hidden|prompt|instruction|reasoning|cookie|header", re.I)


def _identifier(value: str) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("Invalid telemetry identifier")
    return value


def _count(value: int | None) -> int | None:
    if value is not None and (type(value) is not int or value < 0):
        raise ValueError("Invalid reported count")
    return value


def _reported(value):
    return UNAVAILABLE if value is None else value


@dataclass(frozen=True)
class ResourceIdentity:
    resource_id: str
    revision: str
    sha256: str

    def __post_init__(self):
        _identifier(self.resource_id)
        _identifier(self.revision)
        if not isinstance(self.sha256, str) or not re.fullmatch(r"[a-f0-9]{64}", self.sha256):
            raise ValueError("Invalid resource hash")

    def fields(self):
        return {"id": self.resource_id, "revision": self.revision, "sha256": self.sha256}


@dataclass(frozen=True)
class TaskIdentity:
    """Trusted code-owned metadata, never generated from player/model text."""
    task: str
    provider: str
    model: str
    source_path: str
    source_symbol: str
    contract: str = UNAVAILABLE
    agent: str = UNAVAILABLE
    resource_set: ResourceIdentity | None = None
    persona: ResourceIdentity | None = None
    skills: tuple[ResourceIdentity, ...] = ()
    instruction_origin: str = "LEGACY_INLINE"
    request_id: str = field(default_factory=lambda: uuid4().hex)
    attempt: int = 1
    rule_refs: tuple[str, ...] = ()
    tool_refs: tuple[str, ...] = ()
    task_binding: ResourceIdentity | None = None
    task_prompt: ResourceIdentity | None = None
    fragments: tuple[ResourceIdentity, ...] = ()

    def __post_init__(self):
        for value in (self.task, self.provider, self.model, self.source_path,
                      self.source_symbol, self.contract, self.agent,
                      self.instruction_origin, self.request_id, *self.rule_refs, *self.tool_refs):
            _identifier(value)
        if type(self.attempt) is not int or self.attempt < 1:
            raise ValueError("Invalid attempt")
        if (any(r is not None and not isinstance(r, ResourceIdentity) for r in (self.resource_set, self.persona, self.task_binding, self.task_prompt))
                or any(not isinstance(r, ResourceIdentity) for r in (*self.skills, *self.fragments))):
            raise ValueError("Invalid resource identity")
        if self.instruction_origin not in ("LEGACY_INLINE", "RESOURCE", UNAVAILABLE):
            raise ValueError("Invalid instruction origin")

    def fields(self):
        return {
            "task": self.task, "agent": self.agent, "provider": self.provider, "model": self.model,
            "source_path": self.source_path, "source_symbol": self.source_symbol,
            "contract": self.contract, "resource_set": self.resource_set.fields() if self.resource_set else UNAVAILABLE,
            "persona": self.persona.fields() if self.persona else UNAVAILABLE,
            "skills": [r.fields() for r in self.skills] if self.skills else UNAVAILABLE,
            "task_binding": self.task_binding.fields() if self.task_binding else UNAVAILABLE,
            "task_prompt": self.task_prompt.fields() if self.task_prompt else UNAVAILABLE,
            "fragments": [r.fields() for r in self.fragments] if self.fragments else UNAVAILABLE,
            "instruction_origin": self.instruction_origin, "request_id": self.request_id,
            "attempt": self.attempt, "rule_refs": list(self.rule_refs) if self.rule_refs else UNAVAILABLE,
            "tool_refs": list(self.tool_refs) if self.tool_refs else UNAVAILABLE,
        }


@dataclass(frozen=True)
class Usage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: Decimal | None = None
    cost_kind: str = "UNAVAILABLE"

    def __post_init__(self):
        _count(self.input_tokens)
        _count(self.output_tokens)
        if self.cost_kind not in ("ACTUAL", "ESTIMATED", UNAVAILABLE):
            raise ValueError("Invalid cost classification")
        if self.cost_usd is None:
            if self.cost_kind != UNAVAILABLE:
                raise ValueError("Missing cost amount")
        elif (not isinstance(self.cost_usd, Decimal) or not self.cost_usd.is_finite()
              or self.cost_usd < 0 or self.cost_kind == UNAVAILABLE):
            raise ValueError("Invalid cost amount")

    def fields(self):
        return {"input_tokens": _reported(self.input_tokens),
                "output_tokens": _reported(self.output_tokens),
                "cost_usd": str(self.cost_usd) if self.cost_usd is not None else UNAVAILABLE,
                "cost_kind": self.cost_kind}


@dataclass(frozen=True, repr=False)
class ModelRequest:
    instructions: str
    payload: Mapping[str, Any]

    def __post_init__(self):
        if not isinstance(self.instructions, str) or not isinstance(self.payload, Mapping):
            raise ValueError("Invalid model request")


@dataclass(frozen=True, repr=False)
class ModelResult:
    payload: Mapping[str, Any]
    usage: Usage = field(default_factory=Usage)
    tool_call_count: int | None = None

    def __post_init__(self):
        if not isinstance(self.payload, Mapping) or not isinstance(self.usage, Usage):
            raise ValueError("Invalid model result")
        _count(self.tool_call_count)


class ValidationRejected(ValueError):
    pass


@dataclass(frozen=True)
class TraceConfig:
    """Host-only opt-in to one correlation under an owner-private local directory.

    Only explicitly permitted field names and enumerated string values survive.
    No raw prompt, free text, hidden state, credentials or arbitrary keys in
    the default projection. Separately opted-in provider_payload events alone
    may carry secret-screened diagnostic data; never ordinary logs.
    The operator is responsible for restrictive Windows ACLs on the trace root.
    """
    correlation_id: str
    directory: Path
    allowed_fields: frozenset[str] = frozenset()
    allowed_text: frozenset[str] = frozenset()
    full_provider_payload: bool = False

    def __post_init__(self):
        _identifier(self.correlation_id)
        if type(self.full_provider_payload) is not bool:
            raise ValueError("Invalid full trace opt-in")
        if not isinstance(self.directory, Path):
            raise ValueError("Invalid trace directory")
        for name in self.allowed_fields:
            _identifier(name)
            if _DENY.search(name):
                raise ValueError("Sensitive trace field not permitted")
        for value in self.allowed_text:
            _identifier(value)

    def project(self, value, depth=0):
        # No repr(), arbitrary keys, or fallback serialization of objects.
        if depth > 8:
            return "[REDACTED]"
        if isinstance(value, Mapping):
            return {k: self.project(v, depth+1) for k, v in value.items()
                    if isinstance(k, str) and k in self.allowed_fields and not _DENY.search(k)}
        if isinstance(value, (list, tuple)):
            return [self.project(v, depth+1) for v in value[:100]]
        if value is None or type(value) in (bool, int):
            return value
        if type(value) is float and math.isfinite(value):
            return value
        if isinstance(value, str) and value in self.allowed_text:
            return value
        return "[REDACTED]"


class WorkflowTelemetry:
    """One synchronous workflow; explicitly scope model/tool wrappers to it."""

    def __init__(self, correlation_id: str, *, trace: TraceConfig | None = None,
                 clock: Callable[[], float] = perf_counter, best_effort: bool = False):
        self.correlation_id = _identifier(correlation_id)
        self.trace_config = trace if trace and trace.correlation_id == correlation_id else None
        self.clock = clock
        self.best_effort = best_effort
        self.trace_path = None
        self._file = None
        self._sequence = 0
        self._active = False
        self._used = False
        self._usage: list[Usage] = []
        self._models = 0
        self._tools = 0
        self._failed = 0
        self._reported_tools = []
        self._lock = RLock()

    @contextmanager
    def scope(self):
        if self._used:
            raise ValueError("Telemetry workflow cannot be reused")
        self._used = True
        with log.correlation(self.correlation_id):
            if self.trace_config is not None:
                try:
                    self._open_trace()
                except Exception:
                    if not self.best_effort:
                        raise
                    self._diagnostic_failure()
            self._active = True
            try:
                yield self
            finally:
                try:
                    fields = self.summary()
                    self._event("workflow.telemetry", fields)
                    self._trace("workflow.summary", fields)
                finally:
                    self._active = False
                    if self._file is not None:
                        try:
                            self._file.close()
                        except Exception:
                            if not self.best_effort:
                                raise
                            self._diagnostic_failure()
                        finally:
                            self._file = None

    def _open_trace(self):
        root = self.trace_config.directory
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if root.is_symlink() or (os.name != "nt" and root.stat().st_mode & 0o077):
            raise ValueError("Trace directory must be private")
        self.trace_path = root / (uuid4().hex + ".telemetry.jsonl")
        fd = os.open(self.trace_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        self._file = os.fdopen(fd, "w", encoding="utf-8")

    @staticmethod
    def _diagnostic_failure():
        # A diagnostic sink must never cause a retry of an executed operation.
        try:
            log.warning("AIDM telemetry sink unavailable; diagnostic evidence may be incomplete")
        except Exception:
            pass
        try:
            sys.stderr.write("AIDM telemetry sink unavailable\n")
        except Exception:
            pass

    def _event(self, event, fields, *, failed=False):
        try:
            log.event(event, fields, failed=failed)
        except Exception:
            if not self.best_effort:
                raise
            self._diagnostic_failure()

    def validation(self, fields, *, failed=False):
        self._event("llm.domain_validation", fields, failed=failed)
        self._trace("llm.domain_validation", fields)

    @property
    def full_provider_trace_active(self):
        return bool(self._file is not None and self.trace_config is not None
                    and self.trace_config.full_provider_payload)

    def provider_payload(self, event, fields, payload):
        """Explicit provider-only private payload event; never ordinary logs.

        Caller supplies a bounded, secret-screened JSON payload. General model
        and tool trace projections remain allowlisted even in this mode.
        """
        if not self.full_provider_trace_active:
            return
        if event not in ("llm.debug.request", "llm.debug.response", "llm.debug.extracted",
                         "llm.debug.parse_failure", "llm.debug.domain_proposal"):
            return
        self._trace(event, fields, payload, full_provider_payload=True)

    def _require_active(self):
        if not self._active:
            raise RuntimeError("Telemetry workflow must be scoped")

    def _trace(self, event, fields, payload=None, *, full_provider_payload=False):
        with self._lock:
            try:
                self._write_trace(event, fields, payload, full_provider_payload=full_provider_payload)
            except Exception:
                if not self.best_effort:
                    raise
                self._diagnostic_failure()
                if self._file is not None:
                    try:
                        self._file.close()
                    except Exception:
                        pass
                    self._file = None

    def _write_trace(self, event, fields, payload=None, *, full_provider_payload=False):
        if self._file is None:
            return
        self._sequence += 1
        row = {"sequence": self._sequence, "timestamp": datetime.now(timezone.utc).isoformat(),
               "correlation_id": self.correlation_id, "event": event, **_identity(), **fields}
        if payload is not None:
            row["payload"] = payload if full_provider_payload and self.full_provider_trace_active else self.trace_config.project(payload)
        self._file.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
        self._file.flush()

    def model_call(self, task: TaskIdentity, request: ModelRequest,
                   invoke: Callable[[ModelRequest], ModelResult], *,
                   validate: Callable[[Mapping[str, Any]], bool] | None = None,
                   receipt: Callable[[], Mapping[str, Any]] | None = None) -> ModelResult:
        self._require_active()
        with self._lock:
            self._models += 1
        fields = {**task.fields(), "instruction_chars": len(request.instructions),
                  "instruction_sha256": hashlib.sha256(request.instructions.encode("utf-8")).hexdigest(),
                  "prompt_chars": len(request.instructions) + len(json.dumps(dict(request.payload), ensure_ascii=False, separators=(",", ":"), allow_nan=False)),
                  "correlation_id": self.correlation_id}
        self._trace("llm.request", fields, request.payload)
        start = self.clock()
        usage, count, validation, outcome = Usage(), None, "NOT_RUN", "ERROR"
        error_type = None
        try:
            result = invoke(request)
            if not isinstance(result, ModelResult):
                raise TypeError("Model adapter must return ModelResult")
            usage, count = result.usage, result.tool_call_count
            self._trace("llm.response", {**fields, **usage.fields(), "tool_call_count": _reported(count)}, result.payload)
            if validate is not None:
                validation = "ERROR"
                if validate(result.payload) is not True:
                    validation = "REJECTED"
                    raise ValidationRejected("Model response rejected")
                validation = "PASSED"
            outcome = "OK"
            return result
        except Exception as exc:
            error_type = type(exc).__name__
            outcome = "REJECTED" if isinstance(exc, ValidationRejected) else "ERROR"
            with self._lock:
                self._failed += 1
            raise
        finally:
            with self._lock:
                self._usage.append(usage)
                self._reported_tools.append(count)
            final = {**fields, **usage.fields(), "tool_call_count": _reported(count),
                     "outcome": outcome, "validation": validation,
                     "exception_type": error_type, "elapsed_ms": round((self.clock()-start)*1000, 3)}
            if receipt is not None:
                final.update(receipt())
            self._event("llm.call", final, failed=outcome != "OK")
            if validation != "NOT_RUN":
                self._trace("llm.validation", {"request_id": task.request_id, "attempt": task.attempt,
                                               "validation": validation})
            self._trace("llm.completed", final)

    def tool_call(self, tool: str, request: Mapping[str, Any],
                  invoke: Callable[[Mapping[str, Any]], Any], *, request_id: str) -> Any:
        self._require_active()
        if not isinstance(request, Mapping):
            raise ValueError("Invalid tool request")
        fields = {"tool": _identifier(tool), "request_id": _identifier(request_id),
                  "correlation_id": self.correlation_id}
        with self._lock:
            self._tools += 1
        self._trace("tool.request", fields, request)
        start = self.clock()
        outcome, error_type = "ERROR", None
        try:
            result = invoke(request)
            self._trace("tool.response", fields, result)
            outcome = "OK"
            return result
        except Exception as exc:
            error_type = type(exc).__name__
            with self._lock:
                self._failed += 1
            raise
        finally:
            final = {**fields, "outcome": outcome, "exception_type": error_type,
                     "elapsed_ms": round((self.clock()-start)*1000, 3)}
            self._event("tool.call", final, failed=outcome != "OK")
            self._trace("tool.completed", final)

    def summary(self):
        def totals(values):
            known = [v for v in values if v is not None]
            return {"known_total": sum(known), "unknown_calls": len(values)-len(known)}
        costs = [u.cost_usd for u in self._usage if u.cost_usd is not None]
        kinds = {u.cost_kind for u in self._usage if u.cost_usd is not None}
        return {"correlation_id": self.correlation_id, "llm_calls": self._models,
                "tool_calls": self._tools, "failed_calls": self._failed,
                "input_tokens": totals([u.input_tokens for u in self._usage]),
                "output_tokens": totals([u.output_tokens for u in self._usage]),
                "reported_tool_calls": totals(self._reported_tools),
                "cost_usd_known_total": str(sum(costs, Decimal(0))) if costs else UNAVAILABLE,
                "cost_kind": ("MIXED" if len(kinds)>1 else next(iter(kinds), UNAVAILABLE)),
                "cost_unknown_calls": len(self._usage)-len(costs)}
