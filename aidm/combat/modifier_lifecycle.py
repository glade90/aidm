"""DES-001.7.4 — generic duration and consumption of structured combat modifiers.

Does NOT interpret prose, identify species, infer events, roll dice or edit HP.
The Combat Agent produces proposals; the deterministic engine commits a plan
only after its corresponding action has actually executed.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Collection

from .modifiers import ModifierContribution, ModifierDecision, ModifierError


@dataclass(frozen=True, slots=True)
class ModifierPlan:
    """Defensive prospective effects; no side effects until commit()."""
    actor_id: str
    round_index: int
    effects: tuple[ModifierContribution, ...]
    incoming: tuple[ModifierContribution, ...]

    def total(self, operation: str) -> int:
        return sum(x.amount for x in self.effects if x.operation == operation)


class ModifierLedger:
    """Actor-scoped ONCE/ROUND/UNTIL_ROUND/COMBAT lifecycle.

    A stable effect_id identifies *one instance* of a sourced effect. Repeating
    a proposed effect does not stack, reset its expiry or renew a used charge.
    ACTION proposals are naturally limited to the current attack command.
    """

    def __init__(self) -> None:
        self._registered: dict[tuple[str, str, str], tuple[ModifierContribution, int]] = {}
        self._consumed: set[tuple[str, str, str]] = set()
        self._cancelled: set[tuple[str, str, str]] = set()

    @staticmethod
    def _key(actor_id: str, effect: ModifierContribution) -> tuple[str, str, str]:
        return actor_id, effect.source_id, effect.effect_id

    def _live(self, key: tuple[str, str, str], effect: ModifierContribution,
              start_round: int, round_index: int) -> bool:
        if key in self._cancelled or key in self._consumed or round_index < start_round:
            return False
        if effect.scope == "ROUND":
            return start_round == round_index
        if effect.scope == "UNTIL_ROUND":
            return effect.expires_round is not None and round_index <= effect.expires_round
        return True  # ONCE until used, COMBAT until cancelled.

    def prepare(self, decision: ModifierDecision) -> ModifierPlan:
        if not isinstance(decision, ModifierDecision) or decision.status == "NEEDS_RULING":
            raise ModifierError("No authoritative modifier decision")
        context = decision.context
        actor_id = context.actor_id
        round_index = context.round_index
        selected: list[ModifierContribution] = []
        incoming: list[ModifierContribution] = []
        for key, (effect, first_round) in self._registered.items():
            if key[0] == actor_id and self._live(key, effect, first_round, round_index):
                selected.append(effect)
        for effect in decision.effects:
            if effect.scope == "ACTION":
                selected.append(effect)
                continue
            if not effect.effect_id or effect.scope not in (
                    "ONCE", "ROUND", "UNTIL_ROUND", "COMBAT"):
                raise ModifierError("Persistent modifier lacks a valid identity")
            key = self._key(actor_id, effect)
            previous = self._registered.get(key)
            if previous is not None:
                if previous[0] != effect:
                    raise ModifierError("Conflicting reuse of a persistent modifier identity")
                continue  # Already included if still live, otherwise expired/consumed.
            incoming.append(effect)
            selected.append(effect)
        seen: set[tuple[str, str]] = set()
        for effect in selected:
            if effect.operation not in ("MELEE_TO_HIT", "MELEE_DAMAGE", "ATTACK_BAND"):
                raise ModifierError("Modifier operation is not supported by this attack")
            slot = (effect.operation, effect.exclusive_group)
            if slot in seen:
                raise ModifierError("Conflicting active modifiers in an exclusive group")
            seen.add(slot)
        return ModifierPlan(actor_id, round_index, tuple(selected), tuple(incoming))

    def commit(self, plan: ModifierPlan, *, rolled_operations: Collection[str]) -> None:
        """Call only AFTER the relevant legal dice/HP step has succeeded."""
        if not isinstance(plan, ModifierPlan):
            raise ModifierError("Cannot commit an unvalidated modifier plan")
        used = frozenset(rolled_operations)
        if not used.issubset({"MELEE_TO_HIT", "MELEE_DAMAGE"}):
            raise ModifierError("Unrecognised dice operation")
        for effect in plan.incoming:
            key = self._key(plan.actor_id, effect)
            if key in self._registered:
                raise ModifierError("Modifier plan already committed")
            self._registered[key] = effect, plan.round_index
        for effect in plan.effects:
            if effect.scope == "ONCE" and effect.operation in used:
                self._consumed.add(self._key(plan.actor_id, effect))

    def cancel(self, actor_id: str, source_id: str, effect_id: str,
               *, verified_source_event_id: str) -> None:
        """Trusted future potion/dispel/condition owner may end an effect early.

        An arbitrary model cannot call this; the Combat/State orchestrator
        must first authenticate the cancellation and relevant actor.
        """
        if not verified_source_event_id or not isinstance(verified_source_event_id, str):
            raise ModifierError("Cancellation requires a verified source event")
        key = actor_id, source_id, effect_id
        if key not in self._registered:
            raise ModifierError("Unknown active modifier instance")
        self._cancelled.add(key)

    def active(self, actor_id: str, round_index: int) -> tuple[ModifierContribution, ...]:
        return tuple(effect for key, (effect, began) in self._registered.items()
                     if key[0] == actor_id and self._live(key, effect, began, round_index))
