"""DES-003.1 version-pinned approved decision and profile reader.

Storage and resolution only. No SQL writes, runtime activation by the model,
replacement of ReferenceProvider, or claim that existing Combat algorithms
can already switch off embedded house rules. Load at trusted bootstrap.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
import re
from typing import Any

from .catalogue import (
    CatalogueError, RowReader, RULE_PROFILE_SQL, RULE_SELECTION_SQL,
    _RULE_PROFILE_COLS, _RULE_DECISION_COLS, _date, _fields, _id, _int, _text,
)


def _revision(value):
    if not isinstance(value, str) or re.fullmatch(r"v[1-9][0-9]{0,3}\.[0-9]{1,4}", value) is None:
        raise CatalogueError("Invalid decision/profile revision")
    return value


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise CatalogueError("Duplicate rule parameter")
        result[key] = value
    return result


def _decode(value):
    if not isinstance(value, str) or len(value) > 4000:
        raise CatalogueError("Invalid rule parameters")
    try:
        return json.loads(value, object_pairs_hook=_pairs)
    except (TypeError, ValueError, RecursionError):
        raise CatalogueError("Invalid rule parameters") from None


def _shape(obj, keys):
    if type(obj) is not dict or set(obj) != set(keys.split()):
        raise CatalogueError("Invalid typed rule parameters")


def _positive(value, limit=10000):
    if type(value) not in (int, float) or not 0 < value <= limit or not math.isfinite(value):
        raise CatalogueError("Invalid rule parameter magnitude")


def _enum(value, options):
    if type(value) is not str or value not in options:
        raise CatalogueError("Unsupported rule parameter")


def _exact_policy(actual,expected):
    # JSON encoding preserves the distinction between true/false and 1/0.
    try:
        matches=_canonical(actual)==_canonical(expected)
    except (ValueError,TypeError):
        matches=False
    if not matches:
        raise CatalogueError("Unsupported typed movement policy")


MOVEMENT_PROFILE = ("MentzerBECMI","AIDM_BASIC_APPROVED","v1.1")
MOVEMENT_PINS = frozenset({
    ("HR-001","v1.0"),("HR-002","v1.1"),("HR-003","v1.1"),
    ("HR-004","v1.0"),("HR-005","v1.0"),("HR-006","v1.0"),
    ("HR-007","v1.1"),("HR-008","v1.0"),("HR-009","v1.0"),
    ("RI-001","v1.0"),("RI-002","v1.0"),("RI-003","v1.0"),("RI-004","v1.0"),
})


DEAD_MOVEMENT_PROFILE = (*MOVEMENT_PROFILE[:2],"v1.2")
DEAD_MOVEMENT_PINS = (MOVEMENT_PINS-{("HR-009","v1.0")})|{("HR-009","v1.1")}
TACTICAL_MOVEMENT_PROFILE = (*MOVEMENT_PROFILE[:2],"v1.3")
TACTICAL_MOVEMENT_PINS = DEAD_MOVEMENT_PINS|{("HR-010","v1.0")}
MOVEMENT_PROFILE_PINS = {MOVEMENT_PROFILE:MOVEMENT_PINS,DEAD_MOVEMENT_PROFILE:DEAD_MOVEMENT_PINS,
                         TACTICAL_MOVEMENT_PROFILE:TACTICAL_MOVEMENT_PINS}

_MOVEMENT_KEYS = {
    "ENCUMBRANCE_RATE_SOURCE":("RI-003","v1.0"),
    "SHORT_CREATURE_EXCEPTION":("RI-004","v1.0"),
    "MOVE_ATTACK_COMBINATION":("HR-006","v1.0"),
    "SIMULTANEOUS_CONTACT":("HR-008","v1.0"),
}

def _validate(property_code, target, kind, base, selected):
    # Bounded typed data contract for this approved slice; not a rule engine.
    # Numeric rule values come from reviewed records, never from this registry.
    if property_code == "AREA_SHAPE" and target == "SPELL_MU_L1_SLEEP" and kind == "HOUSE_RULE":
        _shape(base, "shape width_ft height_ft")
        _enum(base["shape"], ("SQUARE",))
        _positive(base["width_ft"])
        _positive(base["height_ft"])
        if base["width_ft"] != base["height_ft"]:
            raise CatalogueError("Inconsistent square source")
        _shape(selected, "shape radius_ft")
        _enum(selected["shape"], ("CIRCLE",))
        _positive(selected["radius_ft"])
    elif property_code == "ADDED_WEAPON" and target == "FLAIL_GENERAL" and kind == "HOUSE_RULE":
        if base != {"availability": "NOT_IN_BASE_LIST"}:
            raise CatalogueError("Invalid added-weapon base provenance")
        _shape(selected, "allowed attack_damage")
        if selected["allowed"] is not True or type(selected["attack_damage"]) is not str:
            raise CatalogueError("Invalid added-weapon selection")
        match = re.fullmatch(r"([1-9][0-9]{0,2})d([1-9][0-9]{0,3})", selected["attack_damage"])
        if match is None or not 1 <= int(match[1]) <= 100 or not 2 <= int(match[2]) <= 1000:
            raise CatalogueError("Invalid selected weapon damage")
    elif property_code == "DELAYED_LANES" and target == "COMBAT_ATTACK_PHASES" and kind == "HOUSE_RULE":
        if base != {"trait": "ALWAYS_LOSES_INITIATIVE"}:
            raise CatalogueError("Invalid initiative base provenance")
        _shape(selected, "phase_order lane_order side_order tie")
        if (selected["phase_order"] != ["MISSILE", "MELEE"]
                or selected["lane_order"] != ["NORMAL", "DELAYED"]):
            raise CatalogueError("Unsupported attack scheduling policy")
        _enum(selected["side_order"], ("ORIGINAL_D6",))
        _enum(selected["tie"], ("SIMULTANEOUS",))
    elif property_code == "DEVICE_CLOSE_RANGE" and target == "MISSILE_DEVICE_SHOT" and kind == "HOUSE_RULE":
        if base != {"rule": "SOURCE_CLOSE_RANGE"}:
            raise CatalogueError("Invalid close-range source reference")
        _shape(selected, "minimum_ft mobile_action immobile_exception")
        _positive(selected["minimum_ft"])
        _enum(selected["mobile_action"], ("REJECT_BEFORE_DRAW_OR_AMMO",))
        if selected["immobile_exception"] is not True:
            raise CatalogueError("Unsupported close-range policy")
    elif property_code == "TERMINAL_ROUND" and target == "NORMAL_COMBAT" and kind == "HOUSE_RULE":
        _shape(base, "round_seconds minimum_combat_seconds")
        _shape(selected, "round_seconds minimum_combat_seconds count_started_partial_once")
        for value in (base, selected):
            _int(value["round_seconds"], "Round seconds", minimum=1, maximum=86400)
            _int(value["minimum_combat_seconds"], "Minimum combat seconds", minimum=1, maximum=86400)
        if (selected["count_started_partial_once"] is not True
                or any(selected[k] != base[k] for k in base)):
            raise CatalogueError("Invalid terminal-round selection")
    elif property_code == "SAVE_TARGET" and target == "NORMAL_MAN_RSW" and kind == "INTERPRETATION":
        _shape(base, "pm_target dmrb_target")
        _shape(selected, "target")
        for value in (*base.values(), selected["target"]):
            _int(value, "Save target", minimum=2, maximum=20)
        if selected["target"] != base["dmrb_target"]:
            raise CatalogueError("Source precedence conflict")
    elif property_code == "DURATION" and target == "SPELL_MU_L1_MAGIC_MISSILE" and kind == "INTERPRETATION":
        _shape(base, "raw_rounds conflicting_turns")
        _shape(selected, "turns")
        for value in (*base.values(), selected["turns"]):
            _int(value, "Duration", minimum=1, maximum=10000)
        if selected["turns"] != base["conflicting_turns"]:
            raise CatalogueError("Unreviewed duration selection")
    elif property_code == "ENCUMBRANCE_RATE_SOURCE" and target == "CHARACTER_MOVEMENT" and kind == "INTERPRETATION":
        if base != {"pm56":"SIMPLIFIED_ARMOUR_EXAMPLE","pm61":"BASIC_ENCUMBRANCE_TABLE"}:
            raise CatalogueError("Invalid movement source provenance")
        _shape(selected, "source rate_unit encumbrance_unit bands")
        if (selected["source"]!="PM61_BASIC_ENCUMBRANCE" or selected["rate_unit"]!="FEET_PER_ROUND"
                or selected["encumbrance_unit"]!="COINS"):
            raise CatalogueError("Invalid movement units/source")
        bands=selected["bands"]
        if type(bands) is not list or not 2<=len(bands)<=20:
            raise CatalogueError("Invalid encumbrance bands")
        prior_max=-1
        prior_rate=None
        for index, band in enumerate(bands):
            _shape(band, "max_cn feet")
            maximum, rate=band["max_cn"],band["feet"]
            _int(rate,"Movement feet",minimum=0,maximum=10000)
            if index==len(bands)-1:
                if maximum is not None or rate!=0:
                    raise CatalogueError("Missing terminal overloaded band")
            else:
                _int(maximum,"Encumbrance coins",minimum=0,maximum=10000000)
                if maximum<=prior_max:
                    raise CatalogueError("Nonincreasing encumbrance limits")
                prior_max=maximum
            if prior_rate is not None and rate>prior_rate:
                raise CatalogueError("Increasing encumbered movement")
            prior_rate=rate
    elif property_code == "SHORT_CREATURE_EXCEPTION" and target == "CREATURE_LOS" and kind == "INTERPRETATION":
        _exact_policy(base,{"source":"PM54_MARCHING_ORDER"})
        _exact_policy(selected,{"intervening_classes":["HALFLING","DWARF"],
                                "requires_taller_observer":True,"allows":["SEE","CAST","SHOOT"]})
    elif property_code == "MOVE_ATTACK_COMBINATION" and target == "COMBAT_MOVEMENT" and kind == "HOUSE_RULE":
        _exact_policy(base,{"source":"PM56_ONE_ACTION_DMRB3_PHASES"})
        _exact_policy(selected,{"normal_move_then":["MELEE","MISSILE"],
            "additional_attack_allowance":False,"move_and_cast":False,
            "withdrawal":"SOURCE_RULE","retreat":"SOURCE_RULE"})
    elif property_code == "DEFEND_POSITION" and target == "COMBAT_MELEE" and kind == "HOUSE_RULE":
        _exact_policy(base,{"source":"NO_EXPLICIT_RESERVED_DEFENCE_ALGORITHM"})
        baseline={"declare_before_initiative":True,"hold_ground":True,
            "reserve_normal_melee":True,"yield_initiative":True,
            "approaching_opponent_attacks_first":True,"requires_current_eligibility":True,
            "expires":"ROUND_END","extra_attacks":False}
        revised=baseline | {"delayed_approacher_first":True,"tied_approacher_first":True,
                            "ordinary_lanes":"UNCHANGED"}
        try:
            valid=_canonical(selected) in (_canonical(baseline),_canonical(revised))
        except (ValueError,TypeError):
            valid=False
        if not valid:
            raise CatalogueError("Unsupported reserved defence policy")
    elif property_code == "SIMULTANEOUS_CONTACT" and target == "COMBAT_MOVEMENT" and kind == "HOUSE_RULE":
        _exact_policy(base,{"source":"PM58_SIMULTANEOUS_INITIATIVE"})
        _exact_policy(selected,{"priority":"NONE","moving_contact":"STOP_BOTH_AT_FIRST_CONTACT",
            "overlap":False,"recheck_third_actors":True,"attack_positions":"RESULTING_POSITIONS"})
    elif property_code == "OCCUPANCY" and target == "CREATURE_GEOMETRY" and kind == "HOUSE_RULE":
        _exact_policy(base,{"source":"PM54_MARCHING_ORDER_PM60_WITHDRAWAL_SPACE"})
        baseline={"footprint_source":"APPROVED_DATABASE","block_movement":True,
            "block_los":True,"all_sides":True,"overlap":False,"solid_obstacles_block":True,
            "los_exception":"RI-004","source_ability_exceptions":True,"runtime_default":False}
        if isinstance(selected,dict) and "dead_combatants" in selected:
            _exact_policy(selected,baseline|{"dead_combatants":{"block_movement":False,
                "block_los":False,"melee_engagement":False,"targetable_in_combat":False,
                "retain_body_position":True}})
        else:
            _exact_policy(selected,baseline)
    elif property_code == "DEFAULT_ATTACK_MODE" and target == "HOSTILE_MONSTER_TACTICS" and kind == "HOUSE_RULE":
        _exact_policy(base,{"source":"OWNER_DIRECTED_AI_TACTICAL_DOCTRINE_NOT_PRINTED_RULE"})
        _exact_policy(selected,{"active_combat":True,"hostile":True,"alignment":"CHAOTIC",
            "requires_source_supported_aggression":True,"default_mode":"ATTACK",
            "when_out_of_reach":["ADVANCE","REPOSITION","SUPPORTED_ALTERNATIVE_ATTACK"],
            "stationary_hold":"SPECIFIC_TACTICAL_ADVANTAGE_OR_MECHANICAL_CONSTRAINT",
            "higher_priority":["SOURCE_TACTICS","MORALE","SURRENDER","RETREAT","CONDITIONS"],
            "force_attack_or_move":False})
    else:
        raise CatalogueError("Unsupported scoped decision")


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


@dataclass(frozen=True, slots=True)
class RuleDecision:
    ruleset: str
    rule_id: str
    revision: str
    kind: str
    target: str
    property_code: str
    base_json: str
    selected_json: str
    source_reference: str
    approval_reference: str
    approved_on: str
    record_date: str
    legacy_ref: str
    approval_status: str

    def __post_init__(self):
        for value in (self.ruleset, self.rule_id, self.target, self.property_code):
            _id(value, "Decision identity")
        _revision(self.revision)
        _enum(self.kind, ("HOUSE_RULE", "INTERPRETATION"))
        _enum(self.approval_status, ("APPROVED",))
        for value in (self.source_reference, self.approval_reference, self.legacy_ref):
            _text(value, "Decision provenance")
        if (_date(self.approved_on) != self.approved_on
                or _date(self.record_date) != self.record_date
                or self.record_date < self.approved_on):
            raise CatalogueError("Invalid decision dates")
        base, selected = _decode(self.base_json), _decode(self.selected_json)
        _validate(self.property_code, self.target, self.kind, base, selected)
        if self.property_code in _MOVEMENT_KEYS and self.key!=_MOVEMENT_KEYS[self.property_code]:
            raise CatalogueError("Wrong movement decision identity/revision")
        if self.property_code=="DEFAULT_ATTACK_MODE" and self.key!=("HR-010","v1.0"):
            raise CatalogueError("Tactical doctrine identity/revision mismatch")
        if self.property_code=="OCCUPANCY":
            expected=("HR-009","v1.1" if "dead_combatants" in selected else "v1.0")
            if self.key!=expected:
                raise CatalogueError("Occupancy revision/payload mismatch")
        if self.property_code=="DEFEND_POSITION":
            expected=("HR-007","v1.1" if "delayed_approacher_first" in selected else "v1.0")
            if self.key!=expected:
                raise CatalogueError("Reserved defence revision/payload mismatch")
        object.__setattr__(self, "base_json", _canonical(base))
        object.__setattr__(self, "selected_json", _canonical(selected))

    @property
    def key(self):
        return self.rule_id, self.revision

    @property
    def scope(self):
        return self.target, self.property_code

    @property
    def selected_value(self):
        # Fresh decoded value: cannot mutate the immutable pinned snapshot.
        return json.loads(self.selected_json)

    @property
    def base_value(self):
        return json.loads(self.base_json)


@dataclass(frozen=True, slots=True)
class ResolvedRule:
    value_json: str
    source_reference: str
    decisions: tuple[RuleDecision, ...]

    @property
    def value(self):
        return json.loads(self.value_json)


@dataclass(frozen=True, slots=True)
class RuleProfileSnapshot:
    ruleset: str
    profile_code: str
    revision: str
    base_edition: str
    source_precedence: str
    damage_mode: str
    approval_reference: str
    approval_status: str
    decisions: tuple[RuleDecision, ...]

    def __post_init__(self):
        _enum(self.ruleset, ("MentzerBECMI",))
        _id(self.profile_code, "ProfileCode")
        _revision(self.revision)
        _enum(self.base_edition, ("MENTZER_BASIC_1983",))
        _enum(self.source_precedence, ("BASIC_DMRB_OVER_PM",))
        _enum(self.damage_mode, ("STANDARD_DAMAGE", "VARIABLE_DAMAGE"))
        _text(self.approval_reference, "Profile approval")
        _enum(self.approval_status, ("APPROVED",))
        if (type(self.decisions) is not tuple or len(self.decisions) > 100
                or any(not isinstance(d, RuleDecision) or d.ruleset != self.ruleset for d in self.decisions)):
            raise CatalogueError("Invalid selected decisions")
        if (len({d.rule_id for d in self.decisions}) != len(self.decisions)
                or len({(d.scope, d.kind) for d in self.decisions}) != len(self.decisions)
                or len({d.legacy_ref for d in self.decisions}) != len(self.decisions)):
            raise CatalogueError("Conflicting or duplicate selected decisions")
        pins=MOVEMENT_PROFILE_PINS.get((self.ruleset,self.profile_code,self.revision))
        if pins is not None:
            if (frozenset(d.key for d in self.decisions)!=pins
                    or len(self.decisions)!=len(pins)
                    or self.damage_mode!="VARIABLE_DAMAGE"):
                raise CatalogueError("Exact approved movement profile pins required")
        # Current supported Basic interpretation contract is mandatory.
        if not {("NORMAL_MAN_RSW", "SAVE_TARGET"), ("SPELL_MU_L1_MAGIC_MISSILE", "DURATION")} <= {
                d.scope for d in self.decisions if d.kind == "INTERPRETATION"}:
            raise CatalogueError("Missing selected source interpretation")

    def selected(self, target, property_code):
        _id(target, "TargetCode")
        _id(property_code, "PropertyCode")
        return tuple(d for kind in ("INTERPRETATION", "HOUSE_RULE") for d in self.decisions
                     if d.scope == (target, property_code) and d.kind == kind)

    def require(self, rule_id, revision):
        _id(rule_id, "RuleId")
        _revision(revision)
        matches = [d for d in self.decisions if d.key == (rule_id, revision)]
        if len(matches) != 1:
            raise CatalogueError("Required decision not selected")
        return matches[0]

    def resolve(self, target, property_code, *, verified_base_json=None, source_reference=None):
        decisions = self.selected(target, property_code)
        if decisions:
            last = decisions[-1]
            return ResolvedRule(last.selected_json, last.source_reference, decisions)
        # An inactive optional override does not invent a base rule.
        if verified_base_json is None or not source_reference:
            raise CatalogueError("No selected decision or verified base")
        _text(source_reference, "Base source")
        try:
            value = _canonical(_decode(verified_base_json))
        except (ValueError, TypeError):
            raise CatalogueError("Invalid verified base value") from None
        return ResolvedRule(value, source_reference, ())


def _row_decision(row):
    _fields(row, _RULE_DECISION_COLS)
    return RuleDecision(
        row["RulesetCode"], row["RuleId"], row["Revision"], row["RuleKind"],
        row["TargetCode"], row["PropertyCode"], row["BaseValueJson"],
        row["SelectedValueJson"], row["SourceReference"], row["ApprovalReference"],
        _date(row["ApprovedOn"]), _date(row["RecordDate"]), row["LegacyRef"], row["ApprovalStatus"],
    )


class RuleProfileRepository:
    def __init__(self, query: RowReader):
        if not callable(query):
            raise CatalogueError("Missing rule profile reader")
        self._query = query

    def load(self, profile_code: str, revision: str, *, ruleset="MentzerBECMI"):
        _enum(ruleset, ("MentzerBECMI",))
        _id(profile_code, "ProfileCode")
        _revision(revision)
        params = (ruleset, profile_code, revision)
        rows = self._query(RULE_PROFILE_SQL, params)
        if len(rows) != 1:
            raise CatalogueError("Exact profile missing or ambiguous")
        header = rows[0]
        _fields(header, _RULE_PROFILE_COLS)
        if tuple(header[k] for k in ("RulesetCode", "ProfileCode", "ProfileRevision")) != params:
            raise CatalogueError("Profile identity mismatch")
        count = _int(header["SelectedCount"], "SelectedCount", maximum=100)
        raw = self._query(RULE_SELECTION_SQL, params)
        if len(raw) != count:
            raise CatalogueError("Profile selection missing or inconsistent")
        decisions = tuple(sorted((_row_decision(row) for row in raw), key=lambda d: d.key))
        return RuleProfileSnapshot(
            ruleset, profile_code, revision, header["BaseEditionCode"],
            header["SourcePrecedenceCode"], header["DamageMode"],
            header["ApprovalReference"], header["ApprovalStatus"], decisions,
        )
