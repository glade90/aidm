"""DES-001.3.2 test support: the S25 party of four from SQL doubles. Ralt's size is the owner's (28 Dec 2026)."""
from copy import deepcopy
from decimal import Decimal

from aidm.b1_live import prepare_reviewed_battles
from aidm.catalogue import (CHARACTER_BASE_AC_SQL, CHARACTER_COMBAT_FACT_SQL, CHARACTER_LEVEL_FACT_SQL,
    CHARACTER_OCCUPANCY_SQL, SPELL_BOOK_SQL, SPELL_CHARACTER_SQL, SPELL_GROUP_SQL, SPELL_VERSION_SQL)
from aidm.combat.dice import FixedRollSource
from aidm.combat.engine import CombatCommand
from aidm.combat.session import CombatSessionService
from aidm.combat.test.test_party_plan import NarrationPolicy, Transport
from aidm.illumination.reference import migration_seed_reference
from aidm.illumination.scenes import attach_lighting
from aidm.movement_live import RALT_FIXTURE_ID, prepare_playable_fixtures
from aidm.movement_review_draft import draft_ralt_review
from aidm.test.test_all_b1_movement import OrdinaryModifierDouble, approved, inputs
from aidm.test.test_movement_occupancy import character
from aidm.test.test_pequod_combat_rules import CLASS_VERSION
from aidm.test.test_spell_catalogue import Rows

G = tuple(f"b1-s25-goblin-0{n}" for n in range(1, 7))
OWNER_SIZE = dict(OccupiedD1Feet=Decimal("5"), OccupiedD2Feet=Decimal("5"), OccupiedZFeet=Decimal("6"))
RALT_ROW = dict(RecordDate="2026-10-18", CharacterName="Ralt", Active=1, Race="Human", Sex="Male", Strength=11,
                Intelligence=18, Wisdom=7, Constitution=9, Dexterity=14, Charisma=10)


def ralt_inputs(fault=None):
    """(query, base reader, approved config) for the five, the reference and the party of four."""
    query, base, config = inputs()
    spells = Rows()
    reference = config["movement_review"]
    reference["actors"]["alho"]["equipment"].append({"item_ref": "shortbow", "label": "Shortbow"})
    reference["missile"] = {"ordinary_character_shot_review_ref": "offline.shots",
                            "ammunition": [{"actor_id": "alho", "weapon_ref": "shortbow", "count": 4}]}

    def reader(sql, params):
        assert not base.closed, "No SQL after preparation"
        if sql in (SPELL_GROUP_SQL, SPELL_VERSION_SQL, SPELL_CHARACTER_SQL, SPELL_BOOK_SQL):
            return spells(sql, params)
        if params and params[0] == "Ralt":
            if sql == CHARACTER_BASE_AC_SQL:
                return [dict(RecordDate=params[1], CharacterName="Ralt", Active=1, BaseAC=9)]
            if sql == CHARACTER_COMBAT_FACT_SQL:
                return [dict(RALT_ROW)]
            if sql == CHARACTER_LEVEL_FACT_SQL:
                return [dict(RecordDate=params[1], CharacterName="Ralt", Level=1, Active=1,
                             CharacterRecordDate="2026-10-18", ClassLevelRecordDate=CLASS_VERSION,
                             RulesetCode="MentzerBECMI", Class="Magic-User", MaxHP=4)]
            if sql == CHARACTER_OCCUPANCY_SQL:
                if fault == "no approved height":       # an appearance version without approved dimensions
                    return [character(CharacterName="Ralt", RecordDate=params[2], OccupiedD1Feet=None, OccupiedD2Feet=None,
                                      OccupiedZFeet=None, OccupancyApprovalReference=None)]
                return [character(CharacterName="Ralt", RecordDate=params[2], **OWNER_SIZE,
                                  OccupancyApprovalReference="offline.owner.size")]
        return query(sql, params)
    config = draft_ralt_review(approved(config))
    review = config["movement_review_ralt"]
    review.update(scene_review_ref="offline.scene.ralt", party_review_ref="offline.party.ralt")
    review["missile"]["ordinary_character_shot_review_ref"] = "offline.shots"
    review["actors"]["ralt"].update(appearance_record_date="2026-12-27", mock_encumbrance_ref="offline.cn")
    return reader, base, config


def battles(config=None, *, reader=None, edit=None):
    query, base, default = ralt_inputs()
    config = deepcopy(default if config is None else config)
    if edit is not None:
        edit(config["movement_review_ralt"])
    _, results = prepare_reviewed_battles(reader or query, config)
    fixtures = prepare_playable_fixtures(reader or query, config, tuple(r.fixture for r in results))
    base.closed = True
    return fixtures


def ralt_battle(*, at=None, equip=(), ammunition=(), lit=False):
    """The party of four, with optional other start positions, extra test equipment and stock."""
    def edit(review):
        for ident, (x, y) in (at or {}).items():
            review["positions"][ident]["xyz"] = [x, y, 0]
        for ident, ref, label in equip:
            review["actors"][ident]["equipment"].append({"item_ref": ref, "label": label})
        review["missile"]["ammunition"] += [dict(actor_id=a, weapon_ref=w, count=n) for a, w, n in ammunition]
    fixture = next(f for f in battles(edit=edit) if f.fixture_id == RALT_FIXTURE_ID)
    return attach_lighting((fixture,), migration_seed_reference()).fixtures[0] if lit else fixture


def service(*fixtures, faces=(6, 3), source=None, **options):
    source = source or FixedRollSource((*faces, *([10] * 60)))
    return CombatSessionService(**{**dict(
        whole_party=True, party_plan_agent=Transport([]).agent(), intent_policy=NarrationPolicy(),
        roll_source_factory=lambda: source, battle_fixtures=fixtures, require_authoritative_rules=True,
        fixture_modifier_policy=OrdinaryModifierDouble()), **options}), source


def engine_for(fixture, faces=(6, 3)):
    svc, source = service(fixture, faces=faces)
    return svc._fresh_encounter("s-ralt", fixture.fixture_id).engine, source


def play_round(engine, orders, *, moves=(), ident="r"):
    """Accept one round and resolve every pending attack at its named target. orders: {actor: (action, weapon, target)}."""
    intents, targets = [], {}
    for a in engine.definition.members:
        action, weapon, target = orders.get(a.encounter_actor_id, ("HOLD", None, None))
        intents.append(engine.preflight_attack(a.encounter_actor_id, action, weapon,
                                               provenance="EXPLICIT" if a.controller.value == "HUMAN" else "AGENT"))
        targets[a.encounter_actor_id] = target
    engine.accept_managed_round(tuple(intents), targets, original_text="test", correlation_id=ident, moves=tuple(moves))
    n, number = 0, engine.round_index
    while engine.round_index == number and (d := engine.next_decision()) is not None and engine.round_index == number:
        kind = engine.declared_action(d.actor_id)
        if d.resolved_target_id is None and kind != "HOLD":
            target = targets[d.actor_id] or d.allowed_targets[0]
        else:
            target = d.resolved_target_id
        engine.submit(CombatCommand(f"{ident}-{n}", engine.session_id, d.actor_id, d.version, d.token, kind, target))
        n += 1


def journal(engine, kind):
    return [e for e in engine.journal() if e.kind == kind]
