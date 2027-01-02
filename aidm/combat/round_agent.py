"""AIDM-DES-004.2 bounded model-backed specialist CombatAgent policy.

The existing CombatSessionService is the Python orchestrator and CombatEngine
remains the sole authority. This adapter owns typed proposals and safe-event
narration, not initiative, dice, damage, HP, spells or Bookkeeper writes.

A single-party-round planner is NOT implemented by this first slice; that is a
separate BON-designated Build. Existing per-decision interface is preserved.
"""
from __future__ import annotations
from aidm.prompt_registry import instructions_for, fragment_for

import json
from collections.abc import Mapping
from typing import Any

from braider import Braider, BraiderErrorCode, ContextItem, ModelChoice, ModelRuntime, ModelTarget, ModelTransportUnavailable
from .condition_runtime import ConditionIntent
from .live_policy import OpenAIResponsesPolicy
from aidm.provider_audit import provider_task, domain_validation
from .narration_contract import parse_narration_response


_INSTRUCTIONS = instructions_for("CB-03")
# DES-035.8 (T07, owner approved 25 Dec 2026): the hostile side's collective CB-02 plan, repairs included.
# DES-001.4.2 (proposed, goes with its texts): also the plan of a creature that a spell has taken out of that collective plan.
# At the provider's default it could spend its whole 1,200-token answer on reasoning (two of nine live plans, 30 Dec 2026).
# Every other request sends no reasoning field and keeps the provider's default.
HOSTILE_PLAN_REASONING_EFFORT = "low"
# DES-001.4.2 (proposed, goes with its texts): what the narrator may use in a battle with spells. With the ordinary 250 tokens
# four of 68 live stories (30 Dec 2026 to 1 Jan 2027) were lost: the model had spent them on reasoning. One of the four was the
# round that should have told the players why a statue did not strike. Every other battle keeps 250.
MAGIC_NARRATION_TOKENS = 600


class ResponsesBraiderRuntime:
    """Reuse DES-025.2's single opted-in Responses transport; no second client."""

    def __init__(self, policy: OpenAIResponsesPolicy, *,
                 max_output_tokens: int = 250, max_text_chars: int = 2000,
                 response_schema: dict[str, Any] | None = None,
                 response_schema_name: str = "melee_modifiers") -> None:
        if not isinstance(policy, OpenAIResponsesPolicy):
            raise ValueError("Approved existing live-model adapter required")
        if (type(max_output_tokens) is not int or not 1 <= max_output_tokens <= 1200
                or type(max_text_chars) is not int or not 1 <= max_text_chars <= 12000):
            raise ValueError("Invalid bounded model response budget")
        self._policy = policy
        self._max_output_tokens = max_output_tokens
        self._max_text_chars = max_text_chars
        self._response_schema = response_schema
        self._response_schema_name = response_schema_name

    def invoke(self, *, model_target: ModelTarget, instructions: str,
               input_text: str, approved_context: Mapping[ContextItem, str]) -> str:
        if model_target.provider != "openai" or model_target.model != self._policy.model:
            raise ValueError("Unexpected model target")
        if set(approved_context) != {ContextItem.TASK_CONTEXT}:
            raise ValueError("Specialist context must be explicitly authorised")
        # This is the EXISTING authenticated/no-store transport; its response
        # contains untrusted model text. Braider owns allowed-context checks.
        request = json.dumps({
            "task":json.loads(input_text),
            "trusted_context":approved_context[ContextItem.TASK_CONTEXT]
        },separators=(",",":"))
        parsed_task = json.loads(input_text)
        task_name = parsed_task.get("task", parsed_task.get("operation")) if isinstance(parsed_task, dict) else None
        with provider_task(task_name if isinstance(task_name, str) else None):
            return self._invoke_policy(instructions, input_text, approved_context, request)

    def _invoke_policy(self, instructions, input_text, approved_context, request):
        if self._response_schema is not None:
            # Structured melee: submit the separated trusted input directly.
            # Retry metadata is separate from, and cannot replace, source data.
            trusted = json.loads(approved_context[ContextItem.TASK_CONTEXT])
            trusted["request"] = json.loads(input_text)
            schema=self._response_schema
            if (self._response_schema_name=="dm_combat_conversation"
                    and "intent_scope" in trusted.get("facts",{})):
                from aidm.dm.combat_queries import ROUND_SCHEMA
                schema=ROUND_SCHEMA
            if (self._response_schema_name=="dm_combat_conversation"
                    and trusted.get("facts",{}).get("active_speaker") is not None):
                from aidm.dm.combat_queries import SPEAKER_SCHEMA, SPEAKER_ROUND_SCHEMA, NPC_COMMAND_ROUND_SCHEMA
                schema=(NPC_COMMAND_ROUND_SCHEMA if "npc_order_context" in trusted["facts"]
                        else SPEAKER_ROUND_SCHEMA if "intent_scope" in trusted["facts"] else SPEAKER_SCHEMA)
            if (self._response_schema_name=="dm_combat_conversation"
                    and isinstance(trusted.get("facts",{}).get("lighting"), dict)):
                from aidm.dm.combat_queries import lit_variant    # DES-018.2.3: lit encounters only
                schema=lit_variant(schema)
            if (self._response_schema_name=="dm_combat_conversation"
                    and "weapon_switch_context" in trusted.get("facts",{})):
                from aidm.dm.combat_queries import weapon_switch_variant
                schema=weapon_switch_variant(schema)
            if (self._response_schema_name=="dm_combat_conversation"
                    and "creature_order_context" in trusted.get("facts",{})):
                from aidm.dm.combat_queries import creature_order_variant    # DES-001.4.2: a creature listens to a character
                schema=creature_order_variant(schema)
            if self._response_schema_name=="combat_round_plan" and trusted.get("movement_mode") in ("SYNTHETIC_FIXTURE","REVIEWED_DATABASE"):
                from .party_plan import MOVEMENT_SCHEMA, INDEPENDENT_MOVEMENT_SCHEMA, COLLECTIVE_SCHEMA
                schema=(COLLECTIVE_SCHEMA if trusted.get("collective_tactics") else
                        INDEPENDENT_MOVEMENT_SCHEMA if trusted["request"].get("operation")=="INDEPENDENT"
                        else MOVEMENT_SCHEMA)
            if (self._response_schema_name=="combat_round_plan" and isinstance(trusted.get("lighting"),dict)
                    and trusted["request"].get("operation")=="INDEPENDENT"):
                from .party_plan import lit_plan_variant    # DES-018.2.3: an autonomous plan in a lit encounter only
                schema=lit_plan_variant(schema)
            if self._response_schema_name=="combat_round_plan" and "spell_contract" in trusted:
                from .party_plan import spell_plan_variant    # DES-001.4.2: a player's plan with magic at hand only
                schema=spell_plan_variant(schema)
            collective=schema is not None and self._response_schema_name=="combat_round_plan" and bool(trusted.get("collective_tactics"))
            influenced=(schema is not None and self._response_schema_name=="combat_round_plan"
                        and trusted["request"].get("operation")=="INDEPENDENT"
                        and any("influence" in a for a in trusted.get("actors",())))
            return self._policy._invoke(instructions=instructions,
                input_text=json.dumps(trusted,separators=(",",":")),
                max_output_tokens=4096 if collective else self._max_output_tokens,
                max_text_chars=32000 if collective else self._max_text_chars,
                response_schema=schema,
                **({"reasoning_effort": HOSTILE_PLAN_REASONING_EFFORT} if collective or influenced else {}),
                **({"response_schema_name": self._response_schema_name}
                   if self._response_schema_name != "melee_modifiers" else {}))
        if self._max_output_tokens == 250 and self._max_text_chars == 2000:
            # Preserve the exact original intent/narration transport path.
            return self._policy._invoke(instructions=instructions,input_text=request)
        return self._policy._invoke(
            instructions=instructions,input_text=request,
            max_output_tokens=self._max_output_tokens,
            max_text_chars=self._max_text_chars)


class CombatRoundAgent(Braider):
    """Scoped Braider specialist implementing DES-025.2 IntentPolicy seam.

    A future whole-party preflight adapter can replace propose_scoped without
    touching Engine or exposing another DM parser. No automatic retries.
    """

    mode = "LIVE_LLM"
    narrate_on_round_complete = True

    def __init__(self, *, runtime: ModelRuntime, model_target: ModelTarget,
                 approved_fixture_context: str = "Synthetic approved 3v3 stationary melee fixture",
                 narration_style_ref: str = "DES-015-PRINCIPLES") -> None:
        if not isinstance(approved_fixture_context, str) or not approved_fixture_context.strip():
            raise ValueError("Trusted fixture context required")
        if not isinstance(narration_style_ref, str) or not narration_style_ref.strip():
            raise ValueError("Approved DM style reference required")
        super().__init__(
            runtime=runtime,
            model_targets={ModelChoice.BALANCED: model_target},
            model_choice=ModelChoice.BALANCED,
            allowed_context=frozenset({ContextItem.TASK_CONTEXT}),
            instructions=_INSTRUCTIONS,
        )
        self._fixture_context = approved_fixture_context
        self._style_ref = narration_style_ref

    @classmethod
    def from_live_policy(cls, policy: OpenAIResponsesPolicy) -> "CombatRoundAgent":
        """Explicit live opt-in only; the existing policy owns credentials."""
        return cls(runtime=ResponsesBraiderRuntime(policy),
                   model_target=ModelTarget("openai", policy.model))

    def create_save_resolver(self, engine):
        """Compose one dedicated save interpreter per trusted encounter."""
        from .save_agent import CombatSaveResolver, SavingThrowAgent, SAVE_SCHEMA
        runtime = self._runtime
        if isinstance(runtime, ResponsesBraiderRuntime):
            runtime = ResponsesBraiderRuntime(runtime._policy, max_output_tokens=1000,
                max_text_chars=10000, response_schema=SAVE_SCHEMA,
                response_schema_name="saving_throw_decision")
        agent = SavingThrowAgent(runtime=runtime,
                                  model_target=self._model_targets[self.model_choice])
        return CombatSaveResolver(engine, agent)

    def _call(self, task: dict[str, Any], *, trusted_context: dict[str, Any] | None = None,
              trace_id: str | None = None) -> str:
        approved = {"fixture": self._fixture_context,
                    "narration_style_ref": self._style_ref}
        if trusted_context is not None:
            approved["player_visible_state"] = trusted_context
        result = self.invoke(
            json.dumps(task, separators=(",", ":"), ensure_ascii=True),
            approved_context={ContextItem.TASK_CONTEXT: json.dumps(approved, separators=(",", ":"))},
            trace_id=trace_id,
            _instructions=instructions_for({"INTENT":"CB-03",
                "CONDITION_PROPOSAL":"CB-04","NARRATE":"CB-05"}[task["task"]]),
        )
        if result.error_code is not None or not isinstance(result.text, str):
            layer = {"INTENT":"INTENT", "CONDITION_PROPOSAL":"CONDITION", "NARRATE":"NARRATION"}.get(task.get("task"))
            if layer:
                domain_validation("ERROR", layer)
            if result.error_code is BraiderErrorCode.MODEL_TRANSPORT_UNAVAILABLE:
                raise ModelTransportUnavailable()
            # Provider reasons, API keys and raw output never reach the player.
            raise RuntimeError("Specialist model unavailable")
        return result.text.strip()

    def propose(self, *, player_text: str, actor_id: str,
                allowed_targets: tuple[str, ...]) -> tuple[str, str | None]:
        return self.propose_scoped(player_text=player_text, actor_id=actor_id,
                                   allowed_targets=allowed_targets,
                                   trusted_context=None, trace_id=None)

    def propose_scoped(self, *, player_text: str, actor_id: str,
                       allowed_targets: tuple[str, ...],
                       trusted_context: dict[str, Any] | None = None,
                       trace_id: str | None = None) -> tuple[str, str | None]:
        if (not isinstance(player_text, str) or not player_text.strip()
                or not isinstance(actor_id, str) or not actor_id
                or not isinstance(allowed_targets, tuple)
                or any(not isinstance(t, str) for t in allowed_targets)):
            return "NEEDS_CLARIFICATION", None
        raw = self._call({"task": "INTENT", "original_player_text": player_text,
                          "actor_id": actor_id, "allowed_target_ids": allowed_targets},
                         trusted_context=trusted_context, trace_id=trace_id)
        try:
            proposed = json.loads(raw)
        except (TypeError, ValueError):
            domain_validation("REJECTED", "INTENT")
            return "NEEDS_CLARIFICATION", None
        if not isinstance(proposed, dict) or set(proposed) != {"kind", "target_id"}:
            domain_validation("REJECTED", "INTENT")
            return "NEEDS_CLARIFICATION", None
        kind, target = proposed["kind"], proposed["target_id"]
        if kind == "ATTACK_MELEE" and type(target) is str and target in allowed_targets:
            domain_validation("PASSED", "INTENT")
            return "ATTACK_MELEE", target
        if kind in ("HOLD", "NEEDS_CLARIFICATION", "UNSUPPORTED_RULE") and target is None:
            domain_validation("PASSED", "INTENT")
            return kind, None
        domain_validation("REJECTED", "INTENT")
        return "NEEDS_CLARIFICATION", None

    def propose_condition(self, *, candidate: ConditionIntent,
                          original_player_text: str, trace_id: str) -> ConditionIntent:
        raw = self._call({"task":"CONDITION_PROPOSAL", "original_player_text":original_player_text},
                         trusted_context={"verified_candidate": {
                             "actor_id":candidate.actor_id,"condition_code":candidate.condition_code,
                             "operation":candidate.operation,"source_rule_ref":candidate.source_rule_ref}},
                         trace_id=trace_id)
        try:
            obj = json.loads(raw)
        except (ValueError, TypeError):
            domain_validation("REJECTED", "CONDITION")
            raise
        if (type(obj) is not dict or set(obj) != {"actor_id","condition_code","operation","source_rule_ref"}
                or any(type(v) is not str for v in obj.values())):
            domain_validation("REJECTED", "CONDITION")
            raise ValueError("Invalid condition proposal")
        decision = ConditionIntent(**obj)
        domain_validation("PASSED" if decision == candidate else "REJECTED", "CONDITION")
        return decision

    supports_verified_actor_identity = True

    def narrator_of_magic(self) -> "CombatRoundAgent":
        """The same narrator with room for its answer in a battle with spells."""
        runtime = self._runtime
        if isinstance(runtime, ResponsesBraiderRuntime):
            runtime = ResponsesBraiderRuntime(runtime._policy, max_output_tokens=MAGIC_NARRATION_TOKENS)
        return CombatRoundAgent(runtime=runtime, model_target=self._model_targets[self.model_choice],
                                approved_fixture_context=self._fixture_context, narration_style_ref=self._style_ref)

    def narrate(self, *, verified_events: tuple[str, ...],
                verified_actor_pronouns: tuple[dict[str, Any], ...] = ()) -> str | None:
        if not isinstance(verified_events, tuple) or not verified_events:
            return None
        if any(not isinstance(e, str) for e in verified_events):
            return None
        # Only the trusted Engine's player-safe projection may be passed here.
        # The model cannot write effects or replace the authoritative log.
        task={"task": "NARRATE", "verified_public_events": verified_events}
        if verified_actor_pronouns:
            task["verified_actor_pronouns"]=verified_actor_pronouns
            task["identity_contract"]=fragment_for("CB-05","identity_contract")
        raw = self._call(task)
        try:
            value = parse_narration_response(raw)
        except Exception:
            domain_validation("REJECTED", "NARRATION")
            raise
        domain_validation("PASSED" if value else "REJECTED", "NARRATION")
        return value
