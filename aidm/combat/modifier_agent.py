"""DES-001.7.4 — Combat Agent's LLM rules interpretation boundary.

The Combat Agent, not the deterministic Combat Engine, obtains the source
narrative and makes an LLM request. It hands the engine a typed decision.
Only the server-injected encounter context factory supplies authority.
"""
from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Callable

from .modifiers import (LegacyModelModifierAgent, ModelModifierAgent, ModifierContext, ModifierDecision,
                        ModifierError, ModifierPolicy, ModifierRetriesExhausted)

if TYPE_CHECKING:
    from .engine import CombatCommand, CombatEngine


class CombatAgentModifierResolver:
    """Source interpretation shared by player and monster actions."""

    def __init__(self, policy: ModifierPolicy, *,
                 context_factory: Callable[["CombatCommand", "CombatEngine"], ModifierContext]) -> None:
        if not callable(getattr(policy, "interpret", None)) or not callable(context_factory):
            raise ModifierError("LLM interpreter and trusted encounter source required")
        self._policy = policy
        self._context_factory = context_factory

    def batch_ledger(self, engine):
        """Only a reviewed complete roster plan and live batch specialist activate this path."""
        from aidm.fixture_modifiers import FixtureMeleePlan
        agent = getattr(self._policy,"batch_agent",None)
        if agent is None or not isinstance(self._context_factory,FixtureMeleePlan):
            return None
        from .batch_modifiers import BatchModifierLedger
        return BatchModifierLedger(engine,self._context_factory,agent)

    def _call(self, command: "CombatCommand", engine: "CombatEngine",
              event_kind: str, group_id: str | None = None) -> ModifierDecision:
        try:
            ctx=self._context_factory(command,engine)
            if (not isinstance(ctx, ModifierContext)
                    or ctx.event_id != command.command_id
                    or ctx.event_kind != event_kind
                    or ctx.actor_id != command.actor_id
                    or ctx.target_id != command.target_id
                    or ctx.encounter_id != engine.definition.encounter_id
                    or ctx.state_version != engine.version
                    or ctx.round_index != engine.round_index
                    or ctx.rules_profile_ref != engine.profile.profile_id
                    or (group_id is not None and ctx.group_id != group_id)):
                raise ModifierError("Untrusted or stale source context")
            if event_kind == "MELEE_ATTACK":
                actor=next((item for item in engine.definition.members
                            if item.encounter_actor_id==command.actor_id),None)
                if actor is None:
                    raise ModifierError("Unknown authoritative attacking actor")
                try:
                    already=tuple((op,
                        engine.provider.strength_modifier(actor,op).amount,
                        engine.provider.strength_modifier(actor,op).source_id)
                        for op in ("MELEE_TO_HIT","MELEE_DAMAGE"))
                except Exception:
                    raise ModifierError("Baseline ability modifier source unavailable") from None
                target=next((item for item in engine.definition.members
                             if item.encounter_actor_id==command.target_id),None)
                if target is None:
                    raise ModifierError("Unknown authoritative target")
                ctx=replace(ctx,baseline_modifiers=already,attacker=actor,target=target)
            try:
                if isinstance(self._policy,LegacyModelModifierAgent):
                    # LLM retries belong to the specialist. Only safe warning
                    # metadata is sent to the private Engine journal.
                    result=self._policy.interpret(
                        ctx,on_failed_attempt=engine.record_modifier_attempt_warning)
                else:
                    result=self._policy.interpret(ctx)
            except ModifierRetriesExhausted as exc:
                engine.pause_modifier_interpretation(ctx,exc.attempts)
                raise
            if (not isinstance(result, ModifierDecision)
                    or result.context != ctx
                    or result.status == "NEEDS_RULING"):
                raise ModifierError("Source narrative needs an explicit ruling")
            return result
        except ModifierError:
            raise
        except Exception:
            raise ModifierError("Combat Agent modifier interpretation unavailable") from None

    def for_attack(self, command: "CombatCommand",
                   engine: "CombatEngine") -> ModifierDecision:
        if command.kind != "ATTACK_MELEE" or command.target_id is None:
            raise ModifierError("Attack modifier interpretation requires a concrete melee action")
        return self._call(command,engine,"MELEE_ATTACK")

    def for_verified_group_event(self, source_event_id: str, group_id: str,
                                 engine: "CombatEngine") -> ModifierDecision | None:
        """Only a real ConditionState DEAD event can reach the model here.

        It is NOT hardcoded as a leader/special-species rule. The LLM chooses
        whether a particular group death affects its morale or not.
        """
        from .engine import CombatCommand
        if engine._condition_state is None:
            raise ModifierError("Verified condition ledger is unavailable")
        ledger=engine._condition_state.snapshot()
        if source_event_id not in ledger.source_event_ids:
            raise ModifierError("Source event is not in the condition ledger")
        group=next((g for force in engine.definition.opposing_forces
                    for g in force.groups if g.group_id==group_id),None)
        if group is None:
            raise ModifierError("Unknown encounter group")
        dead=tuple(aid for aid in group.member_actor_ids
                   if engine._hp[aid]==0 and any(
                       c.code=="DEAD" for c in
                       engine._condition_state.get_active(aid).active))
        if not dead:
            return None
        source_id=("morale."+source_event_id+"."+group_id)[:127]
        command=CombatCommand(
            source_id,engine.session_id,dead[0],engine.version,
            "TRUSTED_VERIFIED_CONDITION","MORALE_RECHECK")
        return self._call(command,engine,"MORALE_RECHECK",group_id=group_id)
