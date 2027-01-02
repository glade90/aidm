"""HR-003 v1.1: actor-level initiative lanes within an attack phase.

Pure scheduler. The caller supplies trusted, prevalidated declarations and the
original side dice. No dice, model calls, species-name tests or state mutation.
"""
from dataclasses import dataclass
from typing import Mapping

from .rules_reference import ReferenceProvider, RuleProfile, UnsupportedRule, resolve_wielded_weapon
from .state import Combatant

DELAY_RULE = "HR-003-v1.1"
SHIELD_RULE = "BASIC83-TWO-HANDED-NO-SHIELD"
SHIELD_REFS = frozenset(("ordinary-shield", "plus-one-shield"))
# DES-001.4.2: casting a spell, or releasing one that is kept ready. Both are the whole action, resolved in the magic phase;
# the details of the spell travel beside the declaration (aidm.combat.casting.SpellOrder). HR-003 delays neither.
CAST, RELEASE = "CAST", "RELEASE"
MAGIC_ACTIONS = (CAST, RELEASE)
NO_WEAPON = ("HOLD", *MAGIC_ACTIONS)


@dataclass(frozen=True, slots=True)
class AttackIntent:
    actor_id: str
    side_id: str
    action: str
    weapon_ref: str | None = None
    hands_required: int | None = None
    inherent_delay_source: str | None = None
    provenance: str = "EXPLICIT"

    def __post_init__(self):
        if not self.actor_id or not self.side_id:
            raise UnsupportedRule("Missing actor or side")
        if self.provenance not in ("EXPLICIT", "INHERITED", "AGENT"):
            raise UnsupportedRule("Invalid intention provenance")
        if self.action not in ("ATTACK_MELEE", "ATTACK_MISSILE", *NO_WEAPON):
            raise UnsupportedRule("Unsupported initiative declaration")
        if self.hands_required is not None and (
                type(self.hands_required) is not int or self.hands_required not in (1, 2)):
            raise UnsupportedRule("Invalid handedness")
        if self.action in NO_WEAPON and (self.weapon_ref is not None or self.hands_required is not None):
            raise UnsupportedRule("Hold cannot declare an attacking weapon")
        if self.action not in NO_WEAPON and not self.weapon_ref:
            raise UnsupportedRule("Attack requires a verified weapon or innate attack reference")
        if self.inherent_delay_source is not None and not self.inherent_delay_source.strip():
            raise UnsupportedRule("Missing inherent-delay provenance")

    @property
    def delay_sources(self) -> tuple[str, ...]:
        if self.action in NO_WEAPON:
            return ()
        return ((DELAY_RULE,) if self.hands_required == 2 else ()) + (
            (self.inherent_delay_source,) if self.inherent_delay_source is not None else ())

    @property
    def delayed(self) -> bool:
        return bool(self.delay_sources)


@dataclass(frozen=True, slots=True)
class InitiativeLane:
    phase: str
    delayed: bool
    actor_ids: tuple[str, ...]
    simultaneous: bool


def validate_shield(actor: Combatant, hands: int | None, provider=None) -> None:
    # The prototype only supports these two authored shield definitions.
    # A carried, unequipped shield does not appear in equipped_items.
    is_shield = getattr(provider, "is_shield", None)
    if is_shield is None:
        is_shield = SHIELD_REFS.__contains__  # legacy synthetic harness only
    if hands == 2 and any(is_shield(item.item_ref) for item in actor.equipped_items):
        raise UnsupportedRule(f"{SHIELD_RULE}: two-handed attack cannot use an equipped shield")


def melee_intent(provider: ReferenceProvider, actor: Combatant, profile: RuleProfile,
                 action: str, *, inherent_delay_source: str | None = None) -> AttackIntent:
    if action == "HOLD":
        return AttackIntent(actor.encounter_actor_id, actor.side_id, action)
    if action != "ATTACK_MELEE":
        raise UnsupportedRule("This adapter accepts melee or hold only")
    weapon = resolve_wielded_weapon(provider, actor, profile)
    if weapon.attack_mode == "missile":
        raise UnsupportedRule("Missile device cannot be used as melee weapon")
    if weapon.hands_required == 2 and actor.wielded_weapon_ref is None:
        raise UnsupportedRule("Two-handed attack requires explicit wielded weapon")
    validate_shield(actor, weapon.hands_required, provider)
    return AttackIntent(actor.encounter_actor_id, actor.side_id, action,
                        weapon.weapon_id, weapon.hands_required, inherent_delay_source)


def acts_in(intent: AttackIntent, phase: str) -> bool:
    """Whether this declaration is carried out in that phase. HOLD is admitted only to the melee decision phase."""
    return intent.action in {"MISSILE": ("ATTACK_MISSILE",), "MAGIC": MAGIC_ACTIONS, "MELEE": ("ATTACK_MELEE", "HOLD")}[phase]


def schedule_attack_phase(intents: tuple[AttackIntent, ...],
                          side_rolls: Mapping[str, int], phase: str) -> tuple[InitiativeLane, ...]:
    """Return normal then delayed lane, each using the same original side order.

    Mapping insertion order is the stable cursor for ties, not a winning side.
    The caller must commit tied effects separately per lane before advancing.
    HOLD is admitted only to the melee decision phase; it never causes delay.
    """
    if phase not in ("MELEE", "MAGIC", "MISSILE"):
        raise UnsupportedRule("Unknown attack phase")
    if len(side_rolls) != 2 or any(type(v) is not int or not 1 <= v <= 6 for v in side_rolls.values()):
        raise UnsupportedRule("Exactly two original d6 side results required")
    if any(not isinstance(x, AttackIntent) for x in intents):
        raise UnsupportedRule("Typed initiative declarations required")
    if len({x.actor_id for x in intents}) != len(intents) or any(x.side_id not in side_rolls for x in intents):
        raise UnsupportedRule("Duplicate actor or unknown side")
    order = sorted(side_rolls, key=side_rolls.__getitem__, reverse=True)
    eligible = tuple(x for x in intents if acts_in(x, phase))
    tie = len(set(side_rolls.values())) == 1
    lanes = []
    for delayed in (False, True):
        actors = tuple(x.actor_id for side in order for x in eligible
                       if x.side_id == side and x.delayed == delayed)
        if actors:
            lanes.append(InitiativeLane(phase, delayed, actors, tie))
    return tuple(lanes)
