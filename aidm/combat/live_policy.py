"""Optional live LLM intention/narration adapter for AIDM-DES-025.2.

Purpose: Supply only non-authoritative action PROPOSALS and safe-event narrative.
Usage: policy = OpenAIResponsesPolicy(api_key=secret, model="selected-model")
       CombatSessionService(intent_policy=policy)
Change Log: 2026-11-20 DAVOS — Responses API adapter (opt-in only).

No LLM may roll dice, change HP, invent rules, choose hidden targets or
authorise mutation. This adapter has no default real-network execution.
"""

from __future__ import annotations
from aidm.prompt_registry import instructions_for, fragment_for

import json
import logging
import socket
from http.client import IncompleteRead
from time import monotonic
from urllib.error import HTTPError, URLError
from braider import ModelTransportUnavailable
from urllib.request import Request, urlopen
from typing import Any, Callable
from aidm.provider_audit import (ProviderAudit, ProviderResponse, ProviderResponseError,
                                 provider_task, domain_validation, current_attempt)

_RESPONSE_URL = "https://api.openai.com/v1/responses"
_REAL_URLOPEN = urlopen
_LOG = logging.getLogger(__name__)
_RETRYABLE_HTTP = frozenset({408, 429, 500, 502, 503, 504})


class ModelResponseInvalid(ValueError):
    """A provider response arrived, but its envelope/output is unusable."""


def _transient(exc):
    if isinstance(exc, HTTPError):
        return exc.code in _RETRYABLE_HTTP
    if isinstance(exc, URLError):
        exc = exc.reason
    return (isinstance(exc, (TimeoutError, ConnectionError, IncompleteRead))
            or isinstance(exc, socket.gaierror) and exc.errno == socket.EAI_AGAIN)



def _post_json(body: bytes, api_key: str, timeout: float) -> dict[str, Any]:
    req = Request(
        _RESPONSE_URL,
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urlopen(req, timeout=timeout) as result:
        request_id = result.headers.get("x-request-id")
        status = result.status
        response = result.read(262_145)
    try:
        if len(response) > 262_144:
            raise ValueError()
        decoded = json.loads(response)
        if not isinstance(decoded, dict):
            raise ValueError()
    except (ValueError, UnicodeError):
        raise ProviderResponseError(request_id, status,
                                    raw_body=response if len(response) <= 262_144 else None) from None
    return ProviderResponse(decoded, request_id, status, raw_body=response)


class OpenAIResponsesPolicy:
    """Opt-in Responses API bridge; all outputs are untrusted text proposals.

    The provider configuration is injected, never read at module import time.
    One transient transport retry reuses the exact original inference payload.
    Neither attempt can execute a combat command.
    """

    mode = "LIVE_LLM"

    def __init__(self, *, api_key: str, model: str, timeout_seconds: float | None = None,
                 transport: Callable[[bytes, str, float], dict[str, Any]] = _post_json,
                 trace_directory=None, trace_full_payload=False, request_guard: Callable[[bytes], None] | None = None) -> None:
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("Missing live model credential")
        if not isinstance(model, str) or not model.strip():
            raise ValueError("Missing selected live model")
        # CB-06 returns evidence for every row in one response. Split the
        # existing 30s maximum evenly unless the caller specified a timeout.
        self._batch_timeout_seconds = 15 if timeout_seconds is None else timeout_seconds
        if timeout_seconds is None:
            timeout_seconds = 10
        if not callable(transport) or not 0 < timeout_seconds <= 30:
            raise ValueError("Invalid model adapter parameters")
        self._api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self._transport = transport
        if request_guard is not None and not callable(request_guard):
            raise ValueError("Invalid request guard")
        self._request_guard = request_guard
        self._audit = ProviderAudit(trace_directory, full_payload=trace_full_payload,
                                    secret=api_key if trace_full_payload else None)

    @property
    def allows_parallel_planning(self):
        # Only the stateless, existing HTTPS transport. Injected evaluators
        # and guarded probes keep their original ordered invocation contract.
        return self._transport is _post_json and urlopen is _REAL_URLOPEN and self._request_guard is None

    def __repr__(self) -> str:
        return f"OpenAIResponsesPolicy(model={self.model!r}, api_key=<redacted>)"

    def _invoke(self, *, instructions: str, input_text: str,
                max_output_tokens: int = 250, max_text_chars: int = 2000,
                response_schema: dict[str, Any] | None = None,
                response_schema_name: str = "melee_modifiers",
                reasoning_effort: str | None = None) -> str:
        if reasoning_effort not in (None, "low"):    # DES-035.8: only an owner-approved effort; None sends no field
            raise ValueError("Unapproved reasoning effort")
        batch = (response_schema_name in ("batch_melee_modifiers", "active_effect_rules", "spell_reading")
                 and response_schema is not None)
        batch = batch or (response_schema_name=="combat_round_plan" and response_schema is not None
                          and "assessment" in response_schema.get("properties",{}))
        if (type(max_output_tokens) is not int or not 1 <= max_output_tokens <= (4096 if batch else 1200)
                or type(max_text_chars) is not int or not 1 <= max_text_chars <= (32000 if batch else 12000)):
            raise ValueError("Invalid bounded response budget")
        body = {
            "model": self.model,
            "instructions": instructions,
            "input": input_text,
            "max_output_tokens": max_output_tokens,
            "store": False,
        }
        if response_schema is not None:
            body["text"] = {"format":{"type":"json_schema","name":response_schema_name,
                                       "strict":True,"schema":response_schema}}
        if reasoning_effort is not None:
            body["reasoning"] = {"effort": reasoning_effort}
        payload = json.dumps(body,separators=(",",":")).encode("utf-8")
        # Bound transport retries independently of semantic validation.
        # Each physical call retains its audit receipt and the logical attempt
        # number. The real transport obeys the remaining socket timeout.
        timeout = self._batch_timeout_seconds if batch else self.timeout_seconds
        deadline = monotonic() + min(2 * timeout, 30)
        logical_attempt = current_attempt()
        def parse(response):
            try:
                return self._parse_response(response, response_schema, max_text_chars)
            except (ValueError, TypeError, AttributeError) as exc:
                raise ModelResponseInvalid("Invalid provider output envelope") from None
        for transport_attempt in (1, 2):
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise ModelTransportUnavailable()
            # A denied admission is not a network attempt. Never bypass a
            # guard for the retry (e.g. a paid evaluation call budget).
            if self._request_guard is not None:
                self._request_guard(payload)
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise ModelTransportUnavailable()
            try:
                value = self._audit.call(model=self.model, body=body, wire_body=payload,
                    send=lambda: self._transport(payload, self._api_key,
                                                min(timeout, remaining)),
                    parse=parse, live=self._transport is _post_json and urlopen is _REAL_URLOPEN,
                    logical_attempt=logical_attempt, transport_attempt=transport_attempt)
                if monotonic() > deadline:
                    raise ModelTransportUnavailable()
                return value
            except (ProviderResponseError, ModelResponseInvalid):
                # Wire/output validation is not a transient transport failure.
                raise
            except Exception as exc:
                retry = transport_attempt == 1 and _transient(exc) and monotonic() < deadline
                _LOG.warning("provider_transport_failed transport_attempt=%d retry=%s",
                             transport_attempt, retry)
                domain_validation("ERROR", "TRANSPORT")
                if not retry:
                    raise ModelTransportUnavailable() from None
        raise ModelTransportUnavailable()

    @staticmethod
    def _parse_response(response, response_schema, max_text_chars):
        if response_schema is not None and response.get("status") != "completed":
            raise ValueError("Structured model response incomplete")
        chunks = []
        for item in response.get("output", ()):
            if isinstance(item, dict) and item.get("type") == "message":
                for text in item.get("content", ()):
                    if isinstance(text, dict) and text.get("type") == "output_text":
                        chunks.append(text.get("text", ""))
        value = "\n".join(x for x in chunks if isinstance(x, str)).strip()
        if not value:
            raise ValueError("Model produced no supported text")
        if response_schema is not None and len(value) > max_text_chars:
            raise ValueError("Structured model response exceeds budget")
        return value[:max_text_chars]

    def propose(self, *, player_text: str, actor_id: str,
                allowed_targets: tuple[str, ...]) -> tuple[str, str | None]:
        """Interpret free text into a PROPOSAL, never an approved combat effect."""
        instructions = instructions_for("LG-01")
        user = json.dumps({
            "actor_id": actor_id,
            "allowed_target_ids": allowed_targets,
            "player_statement": player_text,
        }, separators=(",", ":"))
        try:
            with provider_task("DIRECT_INTENT"):
                answer = json.loads(self._invoke(instructions=instructions, input_text=user))
        except Exception:
            domain_validation("ERROR", "INTENT")
            raise
        if not isinstance(answer, dict) or set(answer) != {"kind", "target_id"}:
            domain_validation("REJECTED", "INTENT")
            return "NEEDS_CLARIFICATION", None
        kind = answer["kind"]
        target = answer["target_id"]
        if kind == "HOLD" and target is None:
            domain_validation("PASSED", "INTENT")
            return "HOLD", None
        if kind == "ATTACK_MELEE" and isinstance(target, str) and target in allowed_targets:
            domain_validation("PASSED", "INTENT")
            return "ATTACK_MELEE", target
        domain_validation("PASSED" if kind == "NEEDS_CLARIFICATION" and target is None else "REJECTED", "INTENT")
        return "NEEDS_CLARIFICATION", None

    supports_verified_actor_identity = True

    def narrate(self, *, verified_events: tuple[str, ...],
                verified_actor_pronouns: tuple[dict[str, Any], ...] = ()) -> str | None:
        """Decorative narration only from already-redacted controller events."""
        if not verified_events:
            return None
        instructions = instructions_for("LG-02")
        task={"verified_public_events": verified_events}
        if verified_actor_pronouns:
            task["verified_actor_pronouns"]=verified_actor_pronouns
            task["identity_contract"]=fragment_for("LG-02","identity_contract")
        with provider_task("DIRECT_NARRATION"):
            value = self._invoke(instructions=instructions,
                input_text=json.dumps(task))[:500]
        domain_validation("PASSED", "NARRATION")
        return value

