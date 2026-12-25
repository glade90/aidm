"""AIDM-DES-018.2.3 — lighting and vision reference data (SQL Server owns the values).

Purpose: Typed, immutable reference records for light sources, vision profiles and lighting rule parameters, plus the
         two ways to obtain them. Python holds NO default radius, duration or range of its own.
Usage:   reference = read_lighting_reference(reader)       # production path: reviewed read-only SELECTs (PEQUOD)
         reference = migration_seed_reference()            # TEST_ONLY path: parses the seed block of the migration
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial reference model.

Authority: values live in Rules.EquipmentDefinition (gear), Rules.LightSourceDefinition, Rules.LightVisionProfile and
Rules.LightingRuleParameter (Database/tables/migrations/LightingReference_20261222_v1_0_0.sql). The seed parser reads
THAT file, so offline tests and the UAT demo cannot drift from the reviewed migration. A parsed seed is labelled
origin MIGRATION_SEED_TEST_ONLY and is never presented as live database state.

Provenance is data: every row says whether its numbers come from the supplied Mentzer excerpts (SOURCE) or are a
provisional house assumption (HOUSE_ASSUMPTION), so the two are never conflated downstream.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
import re

from aidm.catalogue import (
    CatalogueError, LIGHT_GEAR_SQL, LIGHT_PARAMETER_SQL, LIGHT_SOURCE_SQL, LIGHT_VISION_SQL,
    RowReader, _LIGHT_GEAR_COLS, _LIGHT_PARAMETER_COLS, _LIGHT_SOURCE_COLS, _LIGHT_VISION_COLS,
    _bit, _date, _int,
)

RULESET = "MentzerBECMI"
RECORD_DATE = "2026-12-22"
MIGRATION_PATH = (Path(__file__).resolve().parents[2]
                  / "Database" / "tables" / "migrations" / "LightingReference_20261222_v1_0_0.sql")

ORIGIN_SQL = "SQL_READBACK"
ORIGIN_SEED = "MIGRATION_SEED_TEST_ONLY"
BASIS_SOURCE = "SOURCE"
BASIS_HOUSE = "HOUSE_ASSUMPTION"
BEHAVIOUR_STATUSES = ("SOURCE", "OWNER_APPROVED_ASSUMPTION")
EMISSION_PHYSICAL = "PHYSICAL"
EMISSION_MAGICAL = "MAGICAL"
KIND_TORCH, KIND_LANTERN, KIND_LIGHT_SPELL = "TORCH", "LANTERN", "LIGHT_SPELL"
CATEGORY_LIGHT, CATEGORY_FUEL = "LIGHT_SOURCE", "FUEL"
HEAT_WARM, HEAT_COLD, HEAT_UNKNOWN = "WARM", "COLD", "UNKNOWN"
PARAM_REACH = "INTERACTION_REACH_FEET"
PARAM_HANDS = "HANDS_AVAILABLE"

_CODE = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,79}\Z")


class LightingReferenceError(ValueError):
    """Safe error: never carries SQL text, connection details or source prose."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise LightingReferenceError(message)


def _code(value: object, label: str) -> str:
    _require(isinstance(value, str) and _CODE.fullmatch(value) is not None, f"Invalid {label}")
    return value  # type: ignore[return-value]


def _text(value: object, label: str, limit: int = 600) -> str:
    _require(isinstance(value, str) and 0 < len(value.strip()) and len(value) <= limit, f"Missing {label}")
    return value  # type: ignore[return-value]


def _optional_code(value: object, label: str) -> str | None:
    return None if value is None else _code(value, label)


def _optional_int(value: object, label: str, low: int, high: int) -> int | None:
    if value is None:
        return None
    _require(type(value) is int and low <= value <= high, f"Invalid {label}")
    return value  # type: ignore[return-value]


def _positive_int(value: object, label: str, high: int) -> int:
    _require(type(value) is int and 0 < value <= high, f"Invalid {label}")
    return value  # type: ignore[return-value]


@dataclass(frozen=True, slots=True)
class GearItem:
    """Light-related equipment row. Cost and encumbrance are None = source pending, never guessed."""
    equipment_code: str
    runtime_alias: str
    category: str
    hands_required: int | None
    source_reference: str
    cost_copper_pieces: int | None = None
    encumbrance_coins: int | None = None

    def __post_init__(self) -> None:
        _code(self.equipment_code, "equipment code")
        _require(isinstance(self.runtime_alias, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,79}", self.runtime_alias) is not None,
                 "Invalid runtime alias")
        _require(self.category in (CATEGORY_LIGHT, CATEGORY_FUEL), "Unsupported gear category")
        _require(self.hands_required in (None, 1, 2), "Invalid hands requirement")
        _require(self.category != CATEGORY_LIGHT or self.hands_required is not None, "A held light needs a hand requirement")
        _text(self.source_reference, "gear provenance", 300)
        for value, label in ((self.cost_copper_pieces, "cost"), (self.encumbrance_coins, "encumbrance")):
            _optional_int(value, label, 0, 1_000_000)


@dataclass(frozen=True, slots=True)
class LightProfile:
    """Reusable light-source rule row; radius is the INCLUSIVE rule radius in feet."""
    profile_code: str
    source_kind: str
    emission: str
    radius_ft: int
    burn_turns: int
    burn_seconds: int
    equipment_code: str | None
    fuel_equipment_code: str | None
    spell_class: str | None
    spell_level: int | None
    spell_code: str | None
    casting_range_ft: int | None
    attachable_to_object: bool
    extinguishable: bool
    relight_after_extinguish: bool
    spent_is_permanent: bool
    refuelable: bool
    basis_status: str
    behaviour_status: str
    source_reference: str
    provenance_note: str

    def __post_init__(self) -> None:
        _code(self.profile_code, "light profile code")
        _require(self.source_kind in (KIND_TORCH, KIND_LANTERN, KIND_LIGHT_SPELL), "Unsupported light kind")
        _require(self.emission in (EMISSION_PHYSICAL, EMISSION_MAGICAL), "Unsupported emission")
        _require((self.source_kind == KIND_LIGHT_SPELL) == (self.emission == EMISSION_MAGICAL),
                 "Emission does not match the light kind")
        _positive_int(self.radius_ft, "radius", 300)
        _positive_int(self.burn_turns, "burn turns", 10_000)
        _positive_int(self.burn_seconds, "burn seconds", 10_000_000)
        _optional_code(self.equipment_code, "equipment code")
        _optional_code(self.fuel_equipment_code, "fuel code")
        _require((self.emission == EMISSION_PHYSICAL) == (self.equipment_code is not None),
                 "Physical lights need equipment; magical ones must not have it")
        if self.emission == EMISSION_MAGICAL:
            _require(None not in (self.spell_class, self.spell_level, self.spell_code, self.casting_range_ft)
                     and self.fuel_equipment_code is None, "A magical light needs its spell source")
            _positive_int(self.casting_range_ft, "casting range", 10_000)
        else:
            _require(None is self.spell_class is self.spell_level is self.spell_code is self.casting_range_ft,
                     "A physical light carries no spell source")
        for flag in (self.attachable_to_object, self.extinguishable, self.relight_after_extinguish,
                     self.spent_is_permanent, self.refuelable):
            _require(type(flag) is bool, "Invalid light flag")
        _require(not self.refuelable or self.fuel_equipment_code is not None, "Refuelable light needs a fuel item")
        _require(self.extinguishable or not self.relight_after_extinguish, "Relight needs extinguishing")
        _require(self.basis_status in (BASIS_SOURCE, BASIS_HOUSE), "Invalid basis status")
        _require(self.behaviour_status in BEHAVIOUR_STATUSES, "Invalid behaviour status")
        _text(self.source_reference, "light provenance", 300)
        _text(self.provenance_note, "light provenance note")

    @property
    def magical(self) -> bool:
        return self.emission == EMISSION_MAGICAL


@dataclass(frozen=True, slots=True)
class VisionProfile:
    """Darkness-vision capability and heat signature. infravision_ft is meaningful only when known."""
    profile_code: str
    subject_kind: str
    infravision_known: bool
    infravision_ft: int
    heat_signature: str
    basis_status: str
    source_reference: str
    provenance_note: str

    def __post_init__(self) -> None:
        _code(self.profile_code, "vision profile code")
        _require(self.subject_kind in ("RACE", "MONSTER", "DEFAULT"), "Invalid vision subject")
        _require(type(self.infravision_known) is bool, "Invalid infravision flag")
        _require(type(self.infravision_ft) is int and 0 <= self.infravision_ft <= 300
                 and (self.infravision_known or self.infravision_ft == 0), "Invalid infravision range")
        _require(self.heat_signature in (HEAT_WARM, HEAT_COLD, HEAT_UNKNOWN), "Invalid heat signature")
        _require(self.basis_status in (BASIS_SOURCE, BASIS_HOUSE), "Invalid basis status")
        _text(self.source_reference, "vision provenance", 300)
        _text(self.provenance_note, "vision provenance note")


@dataclass(frozen=True, slots=True)
class RuleParameter:
    parameter_code: str
    value: int
    basis_status: str
    source_reference: str

    def __post_init__(self) -> None:
        _code(self.parameter_code, "parameter code")
        _require(type(self.value) is int and 0 <= self.value <= 1000, "Invalid parameter value")
        _require(self.basis_status in (BASIS_SOURCE, BASIS_HOUSE), "Invalid basis status")
        _text(self.source_reference, "parameter provenance", 300)


@dataclass(frozen=True, slots=True)
class LightingReference:
    """One immutable, cross-checked reference set."""
    ruleset_code: str
    record_date: str
    origin: str
    gear: tuple[GearItem, ...]
    light_profiles: tuple[LightProfile, ...]
    vision_profiles: tuple[VisionProfile, ...]
    parameters: tuple[RuleParameter, ...]

    def __post_init__(self) -> None:
        _require(self.origin in (ORIGIN_SQL, ORIGIN_SEED), "Unknown reference origin")
        _require(self.ruleset_code == RULESET, "Unsupported ruleset")
        _require(_date(self.record_date) == self.record_date, "Invalid record date")
        for rows, cls, key in ((self.gear, GearItem, lambda r: r.equipment_code),
                               (self.light_profiles, LightProfile, lambda r: r.profile_code),
                               (self.vision_profiles, VisionProfile, lambda r: r.profile_code),
                               (self.parameters, RuleParameter, lambda r: r.parameter_code)):
            _require(isinstance(rows, tuple) and rows and all(isinstance(r, cls) for r in rows),
                     "Typed immutable reference rows required")
            _require(len({key(r) for r in rows}) == len(rows), "Duplicate reference row")
        gear = {g.equipment_code: g for g in self.gear}
        for profile in self.light_profiles:
            if profile.equipment_code is not None:
                _require(profile.equipment_code in gear and gear[profile.equipment_code].category == CATEGORY_LIGHT,
                         "Light profile equipment is not a light-source gear row")
            if profile.fuel_equipment_code is not None:
                _require(profile.fuel_equipment_code in gear and gear[profile.fuel_equipment_code].category == CATEGORY_FUEL,
                         "Light profile fuel is not a fuel gear row")

    # ---- lookups: an unknown code is an error, never a default -------------------------------------------------
    def light(self, code: str) -> LightProfile:
        for row in self.light_profiles:
            if row.profile_code == code:
                return row
        raise LightingReferenceError("Unknown light profile")

    def vision(self, code: str) -> VisionProfile:
        for row in self.vision_profiles:
            if row.profile_code == code:
                return row
        raise LightingReferenceError("Unknown vision profile")

    def gear_item(self, code: str) -> GearItem:
        for row in self.gear:
            if row.equipment_code == code:
                return row
        raise LightingReferenceError("Unknown gear item")

    def parameter(self, code: str) -> int:
        for row in self.parameters:
            if row.parameter_code == code:
                return row.value
        raise LightingReferenceError("Unknown lighting parameter")

    def hands_required(self, profile_code: str) -> int:
        """Hands a carried source occupies: its gear row's requirement, or 0 for a magical source."""
        profile = self.light(profile_code)
        if profile.equipment_code is None:
            return 0
        hands = self.gear_item(profile.equipment_code).hands_required
        _require(hands is not None, "Held light has no hand requirement")
        return hands  # type: ignore[return-value]

    def check_clock(self, dungeon_turn_seconds: int) -> None:
        """Burn seconds must equal turns on the GameClock's own exploration-turn length (no hidden 600)."""
        _require(type(dungeon_turn_seconds) is int and dungeon_turn_seconds > 0, "Invalid clock turn length")
        for row in self.light_profiles:
            _require(row.burn_seconds == row.burn_turns * dungeon_turn_seconds,
                     "Burn seconds disagree with the GameClock turn length")

    @property
    def identity(self) -> str:
        return f"lighting-reference:{self.record_date}:{self.origin}"


# ---------------------------------------------------------------------------------------------------------------
# Production path: reviewed read-only SELECTs
# ---------------------------------------------------------------------------------------------------------------
def _exact(row: object, columns: tuple[str, ...]) -> Mapping:
    if not isinstance(row, Mapping) or set(row) != set(columns):
        raise CatalogueError("Incompatible lighting row schema")
    return row


def _approved(row: Mapping, record_date: str) -> None:
    if (_date(row["RecordDate"]) != record_date or row["RulesetCode"] != RULESET
            or not _bit(row["Active"], "Active") or row["SourceStatus"] != "Approved"):
        raise CatalogueError("Wrong lighting reference version or approval")


def _rows_to_reference(gear_rows, source_rows, vision_rows, parameter_rows, record_date: str, origin: str) -> LightingReference:
    try:
        gear = []
        for raw in gear_rows:
            row = _exact(raw, _LIGHT_GEAR_COLS)
            _approved(row, record_date)
            gear.append(GearItem(row["EquipmentCode"], row["RuntimeAlias"], row["Category"], row["HandsRequired"],
                                 row["SourceReference"], row["CostCopperPieces"], row["EncumbranceCoins"]))
        sources = []
        for raw in source_rows:
            row = _exact(raw, _LIGHT_SOURCE_COLS)
            _approved(row, record_date)
            sources.append(LightProfile(
                row["LightProfileCode"], row["SourceKind"], row["Emission"], row["RadiusFeet"], row["BurnTurns"],
                row["BurnSeconds"], row["EquipmentCode"], row["FuelEquipmentCode"], row["SpellClass"],
                row["SpellLevel"], row["SpellCode"], row["CastingRangeFeet"],
                _bit(row["AttachableToObject"], "flag"), _bit(row["Extinguishable"], "flag"),
                _bit(row["RelightAfterExtinguish"], "flag"), _bit(row["SpentIsPermanent"], "flag"),
                _bit(row["Refuelable"], "flag"), row["BasisStatus"], row["BehaviourStatus"],
                row["SourceReference"], row["ProvenanceNote"]))
        vision = []
        for raw in vision_rows:
            row = _exact(raw, _LIGHT_VISION_COLS)
            _approved(row, record_date)
            vision.append(VisionProfile(row["VisionProfileCode"], row["SubjectKind"],
                                        _bit(row["InfravisionKnown"], "flag"), row["InfravisionFeet"],
                                        row["HeatSignature"], row["BasisStatus"], row["SourceReference"],
                                        row["ProvenanceNote"]))
        parameters = []
        for raw in parameter_rows:
            row = _exact(raw, _LIGHT_PARAMETER_COLS)
            _approved(row, record_date)
            parameters.append(RuleParameter(row["ParameterCode"], row["IntegerValue"], row["BasisStatus"],
                                            row["SourceReference"]))
        return LightingReference(RULESET, record_date, origin, tuple(gear), tuple(sources), tuple(vision),
                                 tuple(parameters))
    except LightingReferenceError as exc:
        raise CatalogueError(f"Lighting reference rejected: {exc}") from None


def read_lighting_reference(reader: RowReader, *, record_date: str = RECORD_DATE) -> LightingReference:
    """Read the active approved lighting reference through the reviewed read-only reader.

    Four fixed SELECTs (see aidm.catalogue); a missing table, a pre-migration schema or any malformed row fails closed.
    """
    version = _date(record_date)
    params = (RULESET, version)
    return _rows_to_reference(reader(LIGHT_GEAR_SQL, params), reader(LIGHT_SOURCE_SQL, params),
                              reader(LIGHT_VISION_SQL, params), reader(LIGHT_PARAMETER_SQL, params),
                              version, ORIGIN_SQL)


# ---------------------------------------------------------------------------------------------------------------
# TEST_ONLY path: the seed block of the reviewed migration file itself
# ---------------------------------------------------------------------------------------------------------------
_TOKEN = re.compile(r"N'(?:''|[^'])*'|NULL|-?\d+")


def _decode(token: str):
    if token == "NULL":
        return None
    if token.startswith("N'"):
        return token[2:-1].replace("''", "'")
    return int(token)


def _seed_rows(text: str, marker: str, width: int) -> list[list]:
    """Rows of one `INSERT <marker> VALUES` block: one tuple per line, ended by the first line ending with ';'."""
    start = text.find(f"INSERT {marker} VALUES\n")
    if start < 0:
        raise LightingReferenceError("Migration seed block missing")
    rows = []
    for line in text[start:].splitlines()[1:]:
        if not line.startswith("(N'"):
            raise LightingReferenceError("Unexpected migration seed line")
        values = [_decode(t) for t in _TOKEN.findall(line)]
        if len(values) != width:
            raise LightingReferenceError("Migration seed row has the wrong column count")
        rows.append(values)
        if line.rstrip().endswith(");"):
            return rows
    raise LightingReferenceError("Migration seed block is not terminated")


def migration_seed_rows(path: Path | None = None) -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    """The seed rows of the committed migration, shaped exactly like the four reviewed SELECTs return them.

    Lets a test drive `read_lighting_reference` through a fake reader and prove that the production read path and the
    migration describe the same data.
    """
    try:
        text = (path or MIGRATION_PATH).read_text(encoding="utf-8")
    except OSError:
        raise LightingReferenceError("Migration seed file unavailable") from None
    base = {"RecordDate": RECORD_DATE, "RulesetCode": RULESET, "Active": 1, "SourceStatus": "Approved"}
    gear = [dict(base, EquipmentCode=r[0], RuntimeAlias=r[1], Category=r[2], HandsRequired=r[3], SourceReference=r[4],
                 CostCopperPieces=None, EncumbranceCoins=None) for r in _seed_rows(text, "@gear", 5)]
    source_cols = ("LightProfileCode", "SourceKind", "Emission", "RadiusFeet", "BurnTurns", "BurnSeconds",
                   "EquipmentCode", "FuelEquipmentCode", "SpellClass", "SpellLevel", "SpellCode", "CastingRangeFeet",
                   "AttachableToObject", "Extinguishable", "RelightAfterExtinguish", "SpentIsPermanent", "Refuelable",
                   "BasisStatus", "BehaviourStatus", "SourceReference", "ProvenanceNote")
    sources = [dict(base, **dict(zip(source_cols, r, strict=True))) for r in _seed_rows(text, "@l", len(source_cols))]
    vision_cols = ("VisionProfileCode", "SubjectKind", "InfravisionKnown", "InfravisionFeet", "HeatSignature",
                   "BasisStatus", "SourceReference", "ProvenanceNote")
    vision = [dict(base, **dict(zip(vision_cols, r, strict=True))) for r in _seed_rows(text, "@vis", len(vision_cols))]
    parameter_cols = ("ParameterCode", "IntegerValue", "BasisStatus", "SourceReference")
    parameters = [dict(base, **dict(zip(parameter_cols, r, strict=True)))
                  for r in _seed_rows(text, "@par", len(parameter_cols))]
    return gear, sources, vision, parameters


def migration_seed_reference(path: Path | None = None) -> LightingReference:
    """TEST_ONLY: build the reference from the committed migration's seed rows (never a database read)."""
    gear, sources, vision, parameters = migration_seed_rows(path)
    return _rows_to_reference(gear, sources, vision, parameters, RECORD_DATE, ORIGIN_SEED)
