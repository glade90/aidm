"""Offline injected rows; never a second authoritative spell catalogue."""
from dataclasses import FrozenInstanceError, replace
from datetime import date
import json

import pytest

from aidm.catalogue import (CatalogueError, SqlServerReader, SPELL_GROUP_SQL,
    SPELL_VERSION_SQL, SPELL_CHARACTER_SQL, SPELL_BOOK_SQL)
from aidm.spell_catalogue import (SpellCatalogue, SpellKey, CharacterKey, select_rules,
    planned_combat, Spellbook)
from aidm.spell_handoff import (MockExpedition, PreparedInstance, SyntheticSpend,
    SpellExpenditureReceipt)
from aidm import spell_readback as smoke
from aidm.reader_probe import ProbeBlocked

D = "2026-10-18"
R = "MentzerBECMI"
C = "Magic-User"


def row(code="MAGIC_MISSILE", pos=1, **changes):
    result = dict(RecordDate=date.fromisoformat(D), RulesetCode=R, SpellClass=C,
        SpellLevel=1, SpellCode=code, Active=1, SpellName=code, ListPosition=pos,
        RangeText="Synthetic range", RangeFeet=150, DurationText="Synthetic duration",
        DurationTurns=None, DurationRounds=None, EffectText="Synthetic effect",
        DamageHealingText=None, SavingThrowText=None, ReversibleInExpert=0,
        RulesMarkdown="Synthetic test prose, not source truth", SourceReference="TEST_ONLY")
    if code == "MAGIC_MISSILE":
        result.update(DurationText="1 round (detailed description); quick table says 1 turn",
                      DurationRounds=1)
    if code == "SLEEP":
        result.update(RangeFeet=240, EffectText="2d8 HD in 40' x 40' area")
    result.update(changes)
    return result


def membership(name, code, **changes):
    result = dict(RecordDate=D, CharacterName=name, RulesetCode=R, SpellClass=C,
        SpellLevel=1, SpellCode=code, Active=1, CharacterRecordDate=D, SpellRecordDate=D,
        AcquisitionMethod="StartingTeacher", LearnedOn=None, AcquisitionAdventureCode=None,
        AcquisitionExpeditionNumber=None, SpellbookDescription=None, NotesMarkdown=None,
        VerifiedCharacterName=name, VerifiedCharacterRecordDate=D)
    result.update(changes)
    return result


class Rows:
    def __init__(self):
        self.spells = [row(code, pos) for pos, code in enumerate(sorted(smoke.FIRST_LEVEL_CODES), 1)]
        self.characters = {"Ralt": [dict(RecordDate=D, CharacterName="Ralt", Active=True)],
            "Synthetic Ally": [dict(RecordDate=D, CharacterName="Synthetic Ally", Active=True)],
            "Empty": [dict(RecordDate=D, CharacterName="Empty", Active=True)]}
        self.books = {"Ralt": [membership("Ralt", "MAGIC_MISSILE"), membership("Ralt", "READ_MAGIC")],
            "Synthetic Ally": [membership("Synthetic Ally", "SLEEP"), membership("Synthetic Ally", "MAGIC_MISSILE")]}
        self.calls = []

    def __call__(self, sql, params):
        self.calls.append((sql, params))
        if sql == SPELL_GROUP_SQL:
            return [dict(r) for r in self.spells if (r["RulesetCode"],r["SpellClass"],r["SpellLevel"]) == params]
        if sql == SPELL_VERSION_SQL:
            return [dict(r) for r in self.spells if (r["RulesetCode"],r["SpellClass"],
                r["SpellLevel"],r["SpellCode"],str(r["RecordDate"])) == params]
        if sql == SPELL_CHARACTER_SQL:
            return self.characters.get(params[0], [])
        if sql == SPELL_BOOK_SQL:
            return self.books.get(params[0], [])
        raise AssertionError("unreviewed query")


@pytest.fixture
def data():
    return Rows()


def test_source_read_and_known_book(data):
    provider = SpellCatalogue(data)
    report = smoke.readback(data)
    assert len(report["definitions"]) == 12
    assert sum(r["planned_combat"] for r in report["definitions"]) == 6
    assert report["prepared_or_castable"] == "NOT_ASSERTED"
    json.dumps(report)
    ralt = provider.spellbook("Ralt")
    assert {k.code for k in ralt.known_keys} == {"MAGIC_MISSILE","READ_MAGIC"}
    assert provider.spellbook("Empty").entries == ()
    assert provider.spellbook("Synthetic Ally").character.name == "Synthetic Ally"
    with pytest.raises(CatalogueError):
        provider.spellbook("Unknown")
    with pytest.raises(FrozenInstanceError):
        ralt.character.name = "Other"
    for definition in provider.active_group(R,C,1):
        selected = select_rules(definition, sleep_circle=True)
        assert selected.definition is definition
        if definition.key.code == "MAGIC_MISSILE":
            assert definition.duration_rounds == 1 and selected.selected_duration_turns == 1
            assert selected.interpretation_ref and not selected.overlay_ref
        if definition.key.code == "SLEEP":
            assert selected.base_square_feet == (40,40)
            assert selected.selected_radius_feet == 22.5 and selected.overlay_ref.startswith("HR-001")
            assert select_rules(definition).selected_radius_feet is None
    assert all(q in (SPELL_GROUP_SQL,SPELL_VERSION_SQL,SPELL_CHARACTER_SQL,SPELL_BOOK_SQL) for q,_ in data.calls)


@pytest.mark.parametrize("changes", [
    {"SourceReference":""}, {"Active":0}, {"RulesMarkdown":None}, {"RangeFeet":-1},
    {"DurationRounds":0}, {"ListPosition":100}, {"SpellName":""}, {"ReversibleInExpert":2},
    {"RecordDate":"bad"}, {"SavingThrowText":7},
])
def test_invalid_spell_row_fails_closed(data, changes):
    data.spells[0].update(changes)
    with pytest.raises(CatalogueError):
        SpellCatalogue(data).active_group(R,C,1)


def test_missing_duplicate_wrong_version_and_generic_scope(data):
    provider = SpellCatalogue(data)
    key = SpellKey(D,R,C,1,"MAGIC_MISSILE")
    with pytest.raises(CatalogueError):
        provider.resolve(replace(key,record_date="2026-10-19"))
    with pytest.raises(CatalogueError):
        provider.resolve("MAGIC_MISSILE")
    with pytest.raises(CatalogueError):
        provider.active_group("Other",C,1)
    with pytest.raises(CatalogueError):
        provider.active_group(R,C,2)
    data.spells.append(row("CLERIC_TEST",1,SpellClass="Cleric",SpellLevel=2))
    cleric = provider.active_group(R,"Cleric",2)[0]
    assert not planned_combat(cleric.key)
    assert provider.resolve(cleric.key) == cleric
    data.spells.append(dict(data.spells[0],RecordDate="2026-10-19"))
    with pytest.raises(CatalogueError):
        provider.active_group(R,C,1)


@pytest.mark.parametrize("change", [
    {"SpellRecordDate":"2026-10-19"}, {"VerifiedCharacterRecordDate":None},
    {"CharacterName":"Other"}, {"AcquisitionMethod":"Invented"}, {"Active":0},
    {"AcquisitionExpeditionNumber":1}, {"SpellCode":"MISSING"},
])
def test_invalid_membership(data, change):
    data.books["Ralt"][0].update(change)
    with pytest.raises(CatalogueError):
        SpellCatalogue(data).spellbook("Ralt")


def test_duplicate_membership_and_pinned_historical_character(data):
    provider = SpellCatalogue(data)
    data.characters["Ralt"][0]["RecordDate"] = "2026-10-19"
    book = provider.spellbook("Ralt")
    assert book.character.record_date == "2026-10-19"
    assert all(e.character.record_date == D for e in book.entries)
    data.books["Ralt"].append(dict(data.books["Ralt"][0],RecordDate="2026-10-19"))
    with pytest.raises(CatalogueError):
        provider.spellbook("Ralt")


def test_inconsistent_exact_read_and_source_ruling(data):
    def altered(sql, params):
        rows = data(sql,params)
        if sql == SPELL_VERSION_SQL:
            rows[0]["RulesMarkdown"] = "Changed"
        return rows
    with pytest.raises(CatalogueError):
        SpellCatalogue(altered).resolve(SpellKey(D,R,C,1,"MAGIC_MISSILE"))
    provider = SpellCatalogue(data)
    missile = provider.resolve(SpellKey(D,R,C,1,"MAGIC_MISSILE"))
    sleep = provider.resolve(SpellKey(D,R,C,1,"SLEEP"))
    for definition in (replace(missile,duration_rounds=2),replace(sleep,range_feet=12)):
        with pytest.raises(CatalogueError):
            select_rules(definition)


@pytest.mark.parametrize("sql,params", [
    (SPELL_GROUP_SQL,(R,"Elf",1)), (SPELL_GROUP_SQL,(R,C,True)),
    (SPELL_GROUP_SQL,(R,C,0)), (SPELL_GROUP_SQL,(R,C,"1")),
    (SPELL_BOOK_SQL,("Ralt'; DROP TABLE X;--",)), (SPELL_CHARACTER_SQL,(" ",)),
    (SPELL_VERSION_SQL,(R,C,1,"SLEEP","bad")),
    (SPELL_GROUP_SQL+"; DELETE FROM Rules.Spells",(R,C,1)),
    ("SELECT * FROM Rules.Spells",()),
])
def test_new_allowlist_rejects_before_connection(sql,params):
    def forbidden():
        pytest.fail("must not open connection")
    with pytest.raises(CatalogueError):
        SqlServerReader(forbidden)(sql,params)


def test_mock_two_encounter_spend_isolation_and_replay(data):
    catalogue = SpellCatalogue(data)
    book = catalogue.spellbook("Ralt")
    missile = next(k for k in book.known_keys if k.code == "MAGIC_MISSILE")
    read = next(k for k in book.known_keys if k.code == "READ_MAGIC")
    a = MockExpedition("exp-a","actor-a",book,(
        PreparedInstance("p1",missile),PreparedInstance("p2",missile),
        PreparedInstance("p3",read),PreparedInstance("p4",missile,True)))
    other_book = catalogue.spellbook("Synthetic Ally")
    b = MockExpedition("exp-a","actor-b",other_book,(PreparedInstance("p1",missile),))
    with pytest.raises(CatalogueError):
        a.snapshot()
    before = a.enter("enc-one")
    other = b.enter("enc-one")
    assert [p.instance_id for p in before.available] == ["p1","p2"]
    assert a.enter("enc-one") == before
    assert read in before.known_keys
    with pytest.raises(CatalogueError):
        a.enter("enc-two")
    cmd = SyntheticSpend("exp-a","enc-one","actor-a",book.character,
                         "p1",missile,"action-a","corr-a",0)
    for invalid in (replace(cmd,expected_version=1),replace(cmd,actor_id="actor-b"),
                    replace(cmd,expedition_id="exp-b"),replace(cmd,encounter_id="enc-two"),
                    replace(cmd,character=other_book.character),replace(cmd,instance_id="missing"),
                    replace(cmd,instance_id="p3",spell=read),replace(cmd,spell=read),
                    replace(cmd,instance_id="p4")):
        with pytest.raises(CatalogueError):
            a.simulate_verified_spend(invalid)
        assert a.snapshot() == before
    receipt = a.simulate_verified_spend(cmd)
    assert a.simulate_verified_spend(cmd) is receipt
    assert a.snapshot().resource_version == 1
    assert [p.instance_id for p in a.snapshot().available] == ["p2"]
    assert a.snapshot().known_keys == before.known_keys
    assert b.snapshot() == other
    with pytest.raises(CatalogueError):
        a.simulate_verified_spend(replace(cmd,instance_id="p2"))
    with pytest.raises(CatalogueError):
        a.simulate_verified_spend(replace(cmd,action_id="action-b",expected_version=1))
    for invalid_receipts in ((),(receipt,receipt),(replace(receipt,resource_version=5),),[receipt]):
        with pytest.raises(CatalogueError):
            a.reconcile("enc-one",invalid_receipts)
    with pytest.raises(CatalogueError):
        a.reconcile("enc-two",(receipt,))
    handoff = a.reconcile("enc-one",(receipt,))
    assert a.reconcile("enc-one",(receipt,)) is handoff
    with pytest.raises(CatalogueError):
        a.reconcile("enc-one",())
    with pytest.raises(CatalogueError):
        a.enter("enc-one")
    with pytest.raises(CatalogueError):
        a.snapshot()
    next_combat = a.enter("enc-two")
    assert next_combat.resource_version == 1
    assert [p.instance_id for p in next_combat.available] == ["p2"]
    assert a.simulate_verified_spend(cmd) is receipt
    assert a.reconcile("enc-one",(receipt,)) is handoff
    assert a.snapshot() == next_combat
    assert b.snapshot() == other
    assert catalogue.spellbook("Ralt") == book


def test_explicit_preparation_validation(data):
    book = SpellCatalogue(data).spellbook("Ralt")
    key = next(k for k in book.known_keys if k.code == "MAGIC_MISSILE")
    p = PreparedInstance("p",key)
    for prepared in ((p,p),(PreparedInstance("p",replace(key,code="SLEEP")),),("x",),[p]):
        with pytest.raises(CatalogueError):
            MockExpedition("exp","actor",book,prepared)
    with pytest.raises(CatalogueError):
        PreparedInstance("p",key,1)
    with pytest.raises(CatalogueError):
        MockExpedition("exp","actor",None,())
    with pytest.raises(CatalogueError):
        MockExpedition("exp","actor",replace(book,entries=book.entries+book.entries),())
    empty = MockExpedition("exp","actor",book,())
    assert empty.enter("enc").available == ()
    assert empty.reconcile("enc",()).expenditures == ()
