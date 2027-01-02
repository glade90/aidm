"""AIDM-DES-001.4.2 and AIDM-DES-001.7.1.2 — Ralt casts in the reviewed B1 battles, from database records alone.

First the spell his review names, as in any reviewed battle; then the five battles of the party of four, in which he begins
with two spells drawn at random. SQL and model doubles only.
"""
from dataclasses import replace
from datetime import date
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from aidm.catalogue import (_SPELL_COLS, CatalogueError, NotPlayable, SPELL_BOOK_SQL, SPELL_CHARACTER_SQL, SPELL_GROUP_SQL,
                            SPELL_VERSION_SQL)
from aidm.combat.test import ralt_support
from aidm.combat.test.ralt_support import G, ralt_inputs, service
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.combat.test.spell_support import PARTY_FIRST, RulesModel, events, hp, public, spell, states
from aidm.combat.test import spell_support
from aidm.combat.test.test_party_plan import start
from aidm.combat.test.test_read_only_queries import reply as dm_reply
from aidm.combat.test.test_sensible_intentions import envelope
from aidm.combat.test.test_spell_conversation import Table, cast, hold, plan
from aidm.bookkeeper.test.test_light_completion_live import also_reported
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.modifiers import ModelModifierAgent
from aidm.combat.casting import CastRefused
from aidm.combat.dice import FixedRollSource
from aidm.combat.round_agent import CombatRoundAgent
from aidm.combat.spell_rules import SpellError
from aidm.config import load_config
from aidm.illumination.reference import migration_seed_reference
from aidm.illumination.scenes import attach_lighting
from aidm.movement_live import RALT_FIXTURE_IDS
from aidm.reviewed_casting import attach_reviewed_casting, casting_setup, spell_rulings
from aidm.spell_catalogue import seed_definitions
from aidm.web.app import create_chat_app

NOW = dict(way="release-at-once")


def approved_rows():
    """The committed catalogue seed as the rows PEQUOD returns for it."""
    rows = []
    for s in seed_definitions():
        k = s.key
        values = (date.fromisoformat(k.record_date), k.ruleset, k.spell_class, k.level, k.code, 1, s.name, s.list_position, s.range_text,
                  s.range_feet, s.duration_text, s.duration_turns, s.duration_rounds, s.effect_text, s.damage_healing_text,
                  s.saving_throw_text, int(s.reversible_in_expert), s.rules_markdown, s.source_reference)
        rows.append(dict(zip(_SPELL_COLS, values, strict=True)))
    return rows


@pytest.fixture(scope="module")
def s25():
    """A reviewed battle whose caster brings the spell that his review names. The test set draws instead: see below."""
    return replace(next(f for f in ralt_support.battles() if f.fixture_id == "reviewed-s25-ralt-v1"), spells_at_random=0)


@pytest.fixture
def reader(monkeypatch):
    query, base, _ = ralt_inputs()
    rows, asked = approved_rows(), []

    def read(sql, params):
        asked.append(sql)
        if sql == SPELL_GROUP_SQL:
            return [r for r in rows if (r["RulesetCode"], r["SpellClass"], r["SpellLevel"]) == params]
        if sql == SPELL_VERSION_SQL:
            return [r for r in rows if (r["SpellCode"], str(r["RecordDate"])) == params[3:]]
        return query(sql, params)
    read.asked = asked
    return read


def test_without_the_owners_approval_or_the_test_switch_nothing_is_read_and_nothing_changes(s25, reader):
    fixtures, (line,) = attach_reviewed_casting(reader, (s25,), acceptance_test=False)
    assert fixtures == (s25,) and reader.asked == [] and s25.casting is None
    assert line == "SPELLCASTING NOT ACTIVE: the spell texts (CB-11) wait for the owner's approval; battles play without casting."


def test_ralt_brings_the_one_spell_his_review_names(s25, reader):
    others = tuple(f for f in ralt_support.battles() if not any(a.prepared_spells for a in f.definition.party.members))
    fixtures, lines = attach_reviewed_casting(reader, (*others, s25), acceptance_test=True)
    setup = fixtures[-1].casting
    caster, = setup.casters
    assert (caster.actor_id, caster.level, [p.spell.code for p in caster.prepared]) == ("ralt", 1, ["MAGIC_MISSILE"])
    assert {k.code for k in caster.book.known_keys} == {"MAGIC_MISSILE", "READ_MAGIC"} and len(setup.spells) == 12
    kinds = {k.kind_id: k for k in setup.creatures}
    assert set(kinds) == {"goblin", "alho", "evro", "sho-rembo", "ralt"} and kinds["goblin"].counted_hit_dice == 1
    assert (kinds["ralt"].name, kinds["ralt"].hit_dice, kinds["ralt"].intelligence) == ("Human magic-user, level 1", "1", 18)
    assert kinds["sho-rembo"].name == "Halfling, level 1"
    assert {(c, r.ruling_id, r.subject, r.value) for c, r in setup.rulings} == {
        ("SLEEP", "HR-001@v1.0", "AREA", 22.5), ("MAGIC_MISSILE", "RI-002@v1.0", "DURATION", 1)}
    assert all(f.casting is None for f in fixtures[:-1])
    assert lines == (f"SPELLCASTING ACTIVE FOR ACCEPTANCE TESTING ONLY (AIDM_SPELL_LAB): 1 of {len(fixtures)} battles have a caster",
                     "  reviewed-s25-ralt-v1: ralt (MAGIC_MISSILE)")


def test_he_casts_it_in_s25_and_the_party_is_told(s25, reader):
    fixture = attach_reviewed_casting(reader, (s25,), acceptance_test=True)[0][0]
    model = RulesModel()
    svc, dice = service(fixture, faces=(*PARTY_FIRST, 4), casting_host=model.host())
    engine = svc._fresh_encounter("s-ralt", fixture.fixture_id).engine
    assert next(a for a in engine.player_query_actors() if a["actor_id"] == "ralt")["prepared_spells"] == ["Magic Missile"]
    before = hp(engine, G[0])
    spell_support.play(engine, {"ralt": spell("MAGIC_MISSILE", target_id=G[0], **NOW)})
    row, = events(engine, "SPELL_RESOLVED")
    assert row.details["damage"] == 5 and hp(engine, G[0]) == max(0, before - 5) and dice.cursor == 3
    assert f"Magic Missile hits {engine._actors[G[0]].display_name} for 5 damage" in public(engine)
    assert engine.casting.ready("ralt") == ()


def test_the_whole_s25_round_with_the_combat_modifiers_step_and_a_caster(s25, reader):
    """CB-06 judges blows. It is told of a caster only that he strikes nobody this round, in the words it already knows."""
    fixture, asked = attach_reviewed_casting(reader, (s25,), acceptance_test=True)[0][0], []

    def modifiers(body, key, timeout):
        packet = json.loads(json.loads(body)["input"])
        asked.append(packet)
        ids = packet["evaluation_ids"]
        return envelope({"evaluation_ids": ids, "hit_modifiers": [0] * len(ids), "damage_modifiers": [0] * len(ids), "rows": [
            {"evaluation_id": i, "status": "OK", "reason": "", "effects": [], "reassess_on": []} for i in ids]})
    agent = ModelModifierAgent.from_live_policy(OpenAIResponsesPolicy(api_key="offline", model="offline", transport=modifiers))
    words = "Ralt casts Magic Missile at Goblin 1. Alho and Sho hold."
    three = ("ralt", "alho", "sho-rembo")
    table = Table(None, [plan(cast("MAGIC_MISSILE", "release-at-once", G[0]), hold("alho"), hold("sho-rembo"))], fixture=fixture,
                  dm=[{**dm_reply("ACTION"), "intent_updates": [also_reported(i, words) for i in three]}], dice=(4,),
                  require_authoritative_rules=True, fixture_modifier_policy=agent)
    with table.open():
        out = table.say(words)
        name = table.engine._actors[G[0]].display_name
        assert f"Magic Missile hits {name} for 5 damage" in out["message"] and out["combat"]["current_round"] == 2
    standing, round_one = asked
    assert (standing["assessment_scope"], round_one["assessment_scope"]) == ("STANDING", "ROUND")
    ralt = next(s for s in round_one["subjects"] if s["actor_id"] == "ralt")
    assert (ralt["state"]["action"], ralt["state"]["target_identity"]) == ("HOLD", None)


def test_a_battle_with_casters_plays_as_before_on_a_host_without_the_spell_texts(s25, reader):
    fixture = attach_reviewed_casting(reader, (s25,), acceptance_test=True)[0][0]
    svc, _ = service(fixture)
    engine = svc._fresh_encounter("s-ralt", fixture.fixture_id).engine
    assert engine.casting is None and engine.effects is None
    ralt = next(a for a in engine.player_query_actors() if a["actor_id"] == "ralt")
    assert ralt["prepared_spells"] == ["MAGIC_MISSILE"] and "spells_can_be_cast_now" not in ralt


@pytest.mark.parametrize("broken, why", [(SPELL_GROUP_SQL, "Spell group missing"), (SPELL_CHARACTER_SQL, "Character missing"),
                                         (SPELL_BOOK_SQL, "not in the character's spellbook")])
def test_a_missing_record_leaves_every_battle_without_casting_and_says_why(s25, reader, broken, why):
    def read(sql, params):
        return [] if sql == broken else reader(sql, params)
    fixtures, (line,) = attach_reviewed_casting(read, (s25,), acceptance_test=True)
    assert fixtures == (s25,) and line.startswith("SPELLCASTING NOT ACTIVE: the spell records could not be used") and why in line

    def down(sql, params):
        raise ConnectionError("secret server name")
    fixtures, (line,) = attach_reviewed_casting(down, (s25,), acceptance_test=True)
    assert fixtures == (s25,) and "ConnectionError" in line and "secret" not in line


def test_only_decisions_the_engine_can_administer_are_used(s25):
    sleep = next(d for d in s25.movement_snapshot.profile.decisions if d.target == "SPELL_MU_L1_SLEEP")
    for changes in (dict(selected_value={"shape": "SQUARE", "width_ft": 40, "height_ft": 40}), dict(property_code="RANGE")):
        odd = SimpleNamespace(**{**dict(target=sleep.target, rule_id=sleep.rule_id, revision=sleep.revision,
                                        property_code=sleep.property_code, selected_value=sleep.selected_value), **changes})
        with pytest.raises(CatalogueError, match="cannot be administered"):
            spell_rulings(SimpleNamespace(decisions=(odd,)))


def test_a_higher_level_character_has_no_reviewed_hit_dice(s25, reader):
    party = s25.definition.party
    veteran = replace(party.members[0], class_level_ref="human.fighter.2")
    definition = replace(s25.definition, party=replace(party, side=replace(party.side, members=(veteran, *party.members[1:]))))

    battle = SimpleNamespace(fixture_id=s25.fixture_id, movement_snapshot=s25.movement_snapshot, definition=definition,
                             spells_at_random=0)
    kinds = {k.kind_id: k for k in casting_setup(reader, battle).creatures}
    assert kinds[veteran.encounter_actor_id].hit_dice is None and kinds["ralt"].hit_dice == "1"


def test_an_authoritative_server_offers_the_reviewed_battle_and_never_the_spell_lab(s25, reader):
    fixture, = attach_reviewed_casting(reader, (s25,), acceptance_test=True)[0]
    policy = RulesModel().policy()
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test", "AIDM_SPELL_LAB": "1"}), logger=FakeLogger(),
                          battle_fixtures=(fixture,), require_authoritative_rules=True,
                          intent_policy=CombatRoundAgent.from_live_policy(policy),
                          fixture_modifier_policy=ModelModifierAgent.from_live_policy(policy))
    with TestClient(app) as client:
        page = client.get("/chat").text
        assert f'value="{s25.fixture_id}"' in page and "spell-lab-" not in page


# ---- the five battles of the party of four: two spells drawn at random (the owner, 2 January 2027) --------------------------
SIX = {"CHARM_PERSON": "Charm Person", "LIGHT": "Light", "MAGIC_MISSILE": "Magic Missile",
       "PROTECTION_FROM_EVIL": "Protection from Evil", "SHIELD": "Shield", "SLEEP": "Sleep"}


@pytest.fixture(scope="module")
def lit():
    """S12, S15, S16, S20 and S25 with Alho, Evro, Sho-Rembo and Ralt, in the light they have in play."""
    return attach_lighting(tuple(f for f in ralt_support.battles() if f.fixture_id in RALT_FIXTURE_IDS),
                           migration_seed_reference()).fixtures


@pytest.fixture
def five(lit, reader):
    return {f.fixture_id[9:12]: f for f in attach_reviewed_casting(reader, lit, acceptance_test=True)[0]}


def drawing(*pairs, model=None):
    """A host on which the draws fall as the test says: the codes of each battle's spells, in the order the battles begin."""
    host, left = (model or RulesModel()).host(), list(pairs)

    def draw(pool, number):
        wanted = left.pop(0)
        assert number == len(wanted) and {p.spell.code for p in pool} == set(SIX), "two of all six are drawn"
        return [p for p in pool if p.spell.code in wanted]
    host.draw = draw
    return host


def test_each_of_the_five_battles_has_all_four_characters_and_ralt_two_random_spells(lit, reader):
    fixtures, lines = attach_reviewed_casting(reader, lit, acceptance_test=True)
    assert {f.fixture_id for f in fixtures} == RALT_FIXTURE_IDS and len(fixtures) == 5
    assert lines[0] == "SPELLCASTING ACTIVE FOR ACCEPTANCE TESTING ONLY (AIDM_SPELL_LAB): 5 of 5 battles have a caster"
    assert lines[1:] == tuple(f"  {f.fixture_id}: ralt (2 drawn at each start from {', '.join(SIX)})" for f in fixtures)
    drawn = []
    for f in fixtures:
        assert [a.encounter_actor_id for a in f.definition.party.members] == ["alho", "evro", "sho-rembo", "ralt"]
        svc, _ = service(f, casting_host=RulesModel().host())                       # the real draw
        for n in range(8):
            engine = svc._fresh_encounter(f"s{n}", f.fixture_id).engine
            drawn.append(engine.casting.ready("ralt"))
            assert public(engine)[0] == f"Ralt has prepared {' and '.join(drawn[-1])}"
        # Only the test battle's own spell book and preparation are invented: his record and his review say what they said.
        caster, = f.casting.casters
        assert f.definition.party.members[3].prepared_spells == ("MAGIC_MISSILE",)
        assert {e.definition.key.code for e in caster.book.entries if e.description != "Test battle only"
                and e.notes_markdown != "Test battle only"} == {"READ_MAGIC", "MAGIC_MISSILE"}
        assert (caster.level, caster.drawn, len(caster.prepared)) == (1, 2, 6)
    assert all(len(set(pair)) == 2 and set(pair) <= set(SIX.values()) for pair in drawn)
    assert {name for pair in drawn for name in pair} == set(SIX.values()) and len(set(drawn)) > 5      # 40 draws, 15 pairs


HIS = {"PROTECTION_FROM_EVIL": "PROTECTED FROM EVIL", "SHIELD": "SHIELDED"}
THEIRS = {"CHARM_PERSON": "CHARMED", "LIGHT": "BLINDED", "SLEEP": "ASLEEP"}


@pytest.mark.parametrize("code", SIX)
@pytest.mark.parametrize("where", ["s12", "s15", "s16", "s20", "s25"])
def test_every_spell_he_can_draw_works_in_every_one_of_the_five_battles(five, where, code):
    other = "SHIELD" if code == "SLEEP" else "SLEEP"
    # Initiative; a saving throw that fails, or 1 + 1 damage, or 2d8 and 4d4 for Sleep; then morale, which holds.
    svc, _ = service(five[where], source=FixedRollSource((*PARTY_FIRST, 1, 4, 4, 4, 4, 4, *[1] * 20)),
                     casting_host=drawing((code, other)))
    engine = svc._fresh_encounter("s1", five[where].fixture_id).engine
    party = {a.encounter_actor_id for a in engine.definition.party.members}
    foe = next(a.encounter_actor_id for a in engine.definition.members
               if a.encounter_actor_id not in party and engine.sight_of("ralt", a.encounter_actor_id).visible)
    how = {"CHARM_PERSON": dict(way="charm", target_id=foe), "LIGHT": dict(way="at-the-eyes", target_id=foe),
           "MAGIC_MISSILE": dict(way="release-at-once", target_id=foe), "PROTECTION_FROM_EVIL": dict(way="protect"),
           "SHIELD": dict(way="shield"), "SLEEP": dict(way="sleep", cover=(foe,))}[code]
    before = hp(engine, foe)
    spell_support.play(engine, {"ralt": spell(code, **how)})
    assert f"Ralt casts {SIX[code]}" in " ".join(public(engine)) and engine._blocked_reason is None
    assert engine.casting.ready("ralt") == (SIX[other],) and engine.round_index == 2
    assert hp(engine, foe) == (max(0, before - 2) if code == "MAGIC_MISSILE" else before)
    if code in HIS:
        assert HIS[code] in states(engine, "ralt")
    if code in THEIRS:
        assert THEIRS[code] in states(engine, foe) and not any(states(engine, a) for a in party)


def test_every_start_draws_anew_the_player_is_told_and_what_is_left_is_shown(five):
    words = "Ralt casts Shield. Alho and Sho hold."
    table = Table(None, [plan(cast("SHIELD", "shield"), hold("alho"), hold("sho-rembo"))] * 2, fixture=five["s20"],
                  spoken=("ralt", "alho", "sho-rembo"), dice=(PARTY_FIRST * 4), require_authoritative_rules=True,
                  fixture_modifier_policy=ralt_support.OrdinaryModifierDouble())
    table.svc._casting_host.draw = drawing(("LIGHT", "SHIELD"), ("CHARM_PERSON", "SLEEP")).draw
    his = lambda view: next(a for a in view["party_status"] if a["actor_id"] == "ralt")["prepared_spells"]

    def send(kind, **fields):
        return table.client.post("/api/turn", json={"session_id": "s1", "combat": {
            "kind": kind, "fixture_id": table.fixture.fixture_id, **fields}}).json()
    with table.open():
        first, entry = table.view, table.view["new_log_entries"][0]
        assert (entry["kind"], entry["phase"], entry["text"]) == (
            "SPELLS_PREPARED", "PRE_INITIATIVE", "Ralt has prepared Light and Shield") and his(first) == ["Light", "Shield"]
        again = send("START")                                       # the same battle, so the same spells
        assert again["combat"]["encounter_id"] == first["encounter_id"] and his(again["combat"]) == ["Light", "Shield"]
        assert "begins.\n\nRalt has prepared Light and Shield.\n\nParty: declare round 1" in again["message"]
        out = table.say(words)
        assert "Ralt: Shielded takes effect." in out["message"] and his(out["combat"]) == ["Light"]
        assert not any("prepared" in e for call in table.svc._policy.calls for e in call), "no news for the storyteller"
        out = table.say(words)                                      # once prepared, once cast
        assert "Ralt prepared Shield once, and has none left." in out["message"] and his(out["combat"]) == ["Light"]
        reset = send("RESET", encounter_id=first["encounter_id"])
        assert "Ralt has prepared Charm Person and Sleep." in reset["message"]
        assert his(reset["combat"]) == ["Charm Person", "Sleep"] and reset["combat"]["encounter_id"] != first["encounter_id"]
        assert send("START", fixture_id=table.fixture.fixture_id)["combat"]["encounter_id"] == reset["combat"]["encounter_id"]


def test_only_the_two_drawn_spells_are_read_and_the_others_are_known_but_not_prepared(five):
    model = RulesModel()
    table = Table(None, [], fixture=five["s16"], model=model, dice=PARTY_FIRST, require_authoritative_rules=True,
                  fixture_modifier_policy=ralt_support.OrdinaryModifierDouble())
    table.svc._casting_host.draw = drawing(("MAGIC_MISSILE", "SLEEP")).draw
    with table.open():
        assert sorted(p["spell"]["code"] for p in model.requests if p["task"] == "READ_SPELL") == ["MAGIC_MISSILE", "SLEEP"]
        for code, why in (("LIGHT", "Ralt knows Light but has not prepared it."),
                          ("READ_MAGIC", "Read Magic cannot be cast in combat yet.")):
            with pytest.raises(CastRefused) as refused:
                table.engine.casting.check(spell(code, target_id="ralt"))
            assert refused.value.fact == why
        ralt = next(a for a in table.engine.player_query_actors() if a["actor_id"] == "ralt")
        assert (ralt["prepared_spells"], ralt["spells_can_be_cast_now"]) == (["Magic Missile", "Sleep"], True)


def test_a_draw_that_cannot_be_made_is_refused_before_play(five, lit, reader):
    setup = five["s12"].casting
    for wrong in (7, -1, True, 1.0):
        with pytest.raises(SpellError, match="Invalid casting setup"):
            replace(setup, casters=(replace(setup.casters[0], drawn=wrong),))
    for wrong in (-1, True, "2"):
        with pytest.raises(NotPlayable, match="Invalid number of spells to draw"):
            replace(lit[0], spells_at_random=wrong)
    fixtures, (line,) = attach_reviewed_casting(reader, (replace(lit[0], spells_at_random=7),), acceptance_test=True)
    assert fixtures[0].casting is None and line.startswith("SPELLCASTING NOT ACTIVE")
