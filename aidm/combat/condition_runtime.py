"""DES-006.5 trusted, opt-in live combat composition; no species rules."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, TYPE_CHECKING

from .condition_bridge import (
    CombatConditionBridge, ConditionChangeProposal, VerifiedConditionEffect,
    ConditionBridgeResult, ConditionExpiryResult, BridgeError, BridgeErrorCode,
)
from .conditions import ConditionEventAuthority, ConditionStateService, EncounterActorIndex
from aidm.timekeeping.clock import (
    GameClock, ClockEventAuthority, ClockRead, ClockCommand, ClockRoundCompleted,
    ClockCombatSettled, ClockAdvanceReceipt,
)

if TYPE_CHECKING:
    from .engine import CombatEvent
    from .state import EncounterDefinition


@dataclass(frozen=True, slots=True)
class ConditionIntent:
    """Non-authoritative model output: no clock, instance, proof or version."""
    actor_id: str
    condition_code: str
    operation: str
    source_rule_ref: str


class CommittedHitRules(Protocol):
    """Internal deterministic rule adapter; never implemented by a model."""
    def effect_for_hit(self, event: CombatEvent, clock: ClockRead) -> VerifiedConditionEffect | None: ...


class ConditionProposalPolicy(Protocol):
    def propose_condition(self, *, candidate: ConditionIntent,
                          original_player_text: str, trace_id: str) -> ConditionIntent: ...


class CombatClockRuntime:
    """Trusted encounter time event adapter, independent of optional hit rules."""

    def __init__(self, definition: EncounterDefinition, *, clock: GameClock,
                 clock_authority: ClockEventAuthority) -> None:
        self.encounter_id = definition.encounter_id
        self.clock = clock
        self._clock_authority = clock_authority
        self._handled: set[int] = set()
        self._encounter_initial = clock.read_clock().elapsed_game_seconds

    @property
    def clock_authority(self) -> ClockEventAuthority:
        """The trusted issuer of this clock's completion evidence (host-side only; never a model or browser value)."""
        return self._clock_authority

    def event_id(self, event: CombatEvent) -> str:
        if event.encounter_id != self.encounter_id:
            raise BridgeError(BridgeErrorCode.MISMATCHED_EVIDENCE,"Foreign combat event")
        return f"{self.encounter_id}:event:{event.seq}"

    def player_clock(self) -> dict[str, int]:
        snap = self.clock.snapshot()
        rounds = next((len(e.round_ids) for e in snap.encounters
                       if e.encounter_id == self.encounter_id), 0)
        return {"elapsed_game_seconds": snap.elapsed_game_seconds,
                "encounter_initial_game_seconds": self._encounter_initial,
                "completed_combat_rounds": rounds, "clock_version": snap.version}

    def _after_advance(self, receipt: ClockAdvanceReceipt) -> ConditionExpiryResult | None:
        return None

    def after_clock_event(self, event: CombatEvent) -> tuple[ClockAdvanceReceipt | None, ConditionExpiryResult | None]:
        eid = self.event_id(event)
        if event.seq in self._handled:
            return None,None
        read = self.clock.read_clock()
        env = ClockCommand(self.clock.clock_id,"COMBAT",f"{eid}:clock",eid,
                           read.version,self.clock.profile.ref,eid)
        if event.kind in ("ROUND_COMPLETED", "TERMINAL_ROUND_ACCOUNTED"):
            if event.kind == "TERMINAL_ROUND_ACCOUNTED" and (
                    event.details.get("house_rule_ref") != "HR-004-v1.0"
                    or event.details.get("time_only") is not True):
                raise BridgeError(BridgeErrorCode.UNTRUSTED_CLOCK,
                                  "Missing approved terminal round accounting rule")
            evidence = self._clock_authority.completed_round(self.clock.clock_id,eid,
                                                            self.encounter_id,event.round_index)
            receipt = self.clock.complete_combat_round(ClockRoundCompleted(
                env,self.encounter_id,event.round_index,evidence))
        elif event.kind == "ENCOUNTER_TERMINAL":
            # HR-004 accounts the started final round before terminal closure.
            # A battle that never started still cannot create a round.
            recorded = next((e for e in self.clock.snapshot().encounters
                             if e.encounter_id == self.encounter_id),None)
            if recorded is None or event.round_index not in recorded.round_ids:
                raise BridgeError(BridgeErrorCode.UNTRUSTED_CLOCK,
                                  "Terminal battle lacks verified final-round accounting")
            evidence = self._clock_authority.closed_normal_combat(
                self.clock.clock_id,eid,self.encounter_id)
            receipt = self.clock.settle_combat(ClockCombatSettled(env,self.encounter_id,evidence))
        else:
            raise BridgeError(BridgeErrorCode.UNTRUSTED_CLOCK,"Not an authorised combat time event")
        expiry = self._after_advance(receipt)
        self._handled.add(event.seq)
        return receipt,expiry


class CombatConditionRuntime(CombatClockRuntime):
    """One shared clock and ledger for a server-composed encounter.

    A committed attack is necessary, not sufficient, for any condition.
    The independently injected rule adapter certifies the exact effect.
    The specialist may propose but cannot add an effect or duration.
    """
    def __init__(self, definition: EncounterDefinition, *, clock: GameClock,
                 clock_authority: ClockEventAuthority, rules: CommittedHitRules | None = None,
                 proposal_policy: ConditionProposalPolicy | None = None) -> None:
        # DES-006.3: without hit rules this is the same ledger and clock, used only for administered effects.
        if (rules is None) != (proposal_policy is None):
            raise ValueError("Hit rules and their proposal policy belong together")
        super().__init__(definition, clock=clock, clock_authority=clock_authority)
        self._rules = rules
        self._proposal_policy = proposal_policy
        self._facts: dict[str, VerifiedConditionEffect] = {}
        actors = EncounterActorIndex(definition.members)
        authority = ConditionEventAuthority()
        self._condition_authority = authority
        self.conditions = ConditionStateService(actors, authority, clock_id=clock.clock_id,
                                                initial_game_seconds=clock.snapshot().initial_game_seconds)
        self._visible = tuple(a.encounter_actor_id for a in definition.members
                              if a.publicly_visible or a.side_id == definition.party.side.side_id)
        self.bridge = CombatConditionBridge(self.conditions, authority, actors, clock,
                                            self, visible_actor_ids=self._visible)
        self.bridge.reconcile_clock()

    @property
    def condition_authority(self) -> ConditionEventAuthority:
        """Host side only: the trusted issuer of condition evidence (never a model or browser value)."""
        return self._condition_authority

    def player_safe_codes(self, actor_id: str) -> tuple[str, ...]:
        return self.conditions.get_player_safe(actor_id, visible_actor_ids=self._visible)

    def verified_condition_effect(self, event_id: str) -> VerifiedConditionEffect | None:
        return self._facts.get(event_id)

    def after_committed_hit(self, event: CombatEvent) -> ConditionBridgeResult | None:
        eid = self.event_id(event)
        if event.seq in self._handled:
            return None
        if (event.kind != "MELEE_RESOLVED" or event.details.get("hit") is not True
                or event.actor_id is None or self._rules is None):
            return None
        # Catch up authoritative external receipts before validating application time.
        self.bridge.reconcile_clock()
        fact = self._rules.effect_for_hit(event,self.clock.read_clock())
        if fact is None:
            self._handled.add(event.seq)
            return None
        if (not isinstance(fact,VerifiedConditionEffect) or fact.rule_verified is not True
                or fact.event_id != eid or fact.actor_id != event.details.get("target_id")
                or fact.source_actor_id != event.actor_id):
            raise BridgeError(BridgeErrorCode.MISMATCHED_EVIDENCE,"Rule fact differs from committed attack")
        self._facts[eid] = fact
        candidate = ConditionIntent(fact.actor_id,fact.condition_code,fact.operation,fact.source_rule_ref)
        text = event.details.get("private_original_player_text","")
        correlation = event.details.get("private_correlation_id",eid)
        proposal = self._proposal_policy.propose_condition(candidate=candidate,
                                                           original_player_text=text,trace_id=correlation)
        if not isinstance(proposal,ConditionIntent):
            raise BridgeError(BridgeErrorCode.INVALID_PROPOSAL,"Typed condition intent required")
        # Actor version is authoritative, not a value submitted by the model.
        version = self.conditions.get_active(fact.actor_id).condition_version
        result = self.bridge.submit(ConditionChangeProposal(
            proposal.actor_id,proposal.condition_code,proposal.operation,eid,version,
            f"{eid}:condition",correlation,proposal.source_rule_ref,text))
        self._handled.add(event.seq)
        return result


    def _after_advance(self, receipt: ClockAdvanceReceipt) -> ConditionExpiryResult:
        return self.bridge.on_clock_advance(receipt)
