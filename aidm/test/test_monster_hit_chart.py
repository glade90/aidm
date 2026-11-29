"""Independent chart oracle and bootstrap integration (mock rows, NOT PEQUOD approval)."""
from dataclasses import replace
from pathlib import Path
import re

import pytest
from fastapi.testclient import TestClient

from aidm.catalogue import CatalogueError, MONSTER_HIT_CHART_SQL
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.hit_chart import (
    BAND_LABELS, HitChartError, MonsterHitChart, normalize_hit_dice, synthetic_hit_chart,
)
from aidm.combat.rules_reference import PrototypeReferenceProvider, UnsupportedRule
from aidm.config import load_config
from aidm.hit_chart_repository import load_monster_hit_chart
from aidm.web.app import create_chat_app

VERSION = "2026-11-29"
# Independent literal oracle from the owner image, not derived from the provider.
EXPECTED = (
    (10,11,12,13,14,15,16,17,18,19,20,20,20,20,20,20),
    (9,10,11,12,13,14,15,16,17,18,19,20,20,20,20,20),
    (8,9,10,11,12,13,14,15,16,17,18,19,20,20,20,20),
    (7,8,9,10,11,12,13,14,15,16,17,18,19,20,20,20),
    (6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,20),
    (5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20),
    (4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19),
    (3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18),
    (2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17),
    (2,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16),
    (2,2,2,3,4,5,6,7,8,9,10,11,12,13,14,15),
    (2,2,2,2,3,4,5,6,7,8,9,10,11,12,13,14),
    (2,2,2,2,2,3,4,5,6,7,8,9,10,11,12,13),
    (2,2,2,2,2,2,3,4,5,6,7,8,9,10,11,12),
)
REPRESENTATIVE = ("1", "2", "3", "4", "5", "6", "7", "8", "9", "11", "13", "15", "17", "18")


def approved_rows():
    return [
        {"RecordDate": VERSION, "RulesetCode": "MentzerBECMI", "HitDiceBand": band,
         "HitDiceBandLabel": BAND_LABELS[band-1], "DefenderAC": 9-i, "RequiredRoll": roll,
         "Active": 1, "SourceStatus": "Approved", "SourceReference": "MOCK independent review"}
        for band, row in enumerate(EXPECTED, 1) for i, roll in enumerate(row)
    ]


@pytest.fixture(scope="module")
def chart():
    return load_monster_hit_chart(lambda *_: approved_rows(), record_date=VERSION)


@pytest.mark.parametrize("band,ac,expected", [
    (b, 9-i, roll) for b, row in enumerate(EXPECTED, 1) for i, roll in enumerate(row)])
def test_every_published_cell(chart, band, ac, expected):
    assert chart.lookup(REPRESENTATIVE[band-1], ac)[0] == expected
    assert synthetic_hit_chart().lookup(REPRESENTATIVE[band-1], ac)[0] == expected


@pytest.mark.parametrize("hd,band", [
    ("1/2",1), ("1/4",1), ("1-1",1), ("1 − 1",1), ("owner.HD1",1),
    ("1+1",2), ("1+2",2), ("2-1",2), ("2+1",3), ("3+1",4),
    ("4+1",5), ("5+1",6), ("6+1",7), ("7+1",8), ("8+1",9),
    ("9+1",10), ("10",10), ("10+1",10), ("11",10), ("11+1",11),
    ("12",11), ("13",11), ("13+1",12), ("14",12), ("15",12),
    ("15+1",13), ("16",13), ("17",13), ("17+1",14), ("18",14), ("99",14),
])
def test_band_boundaries(hd, band):
    assert normalize_hit_dice(hd) == band


@pytest.mark.parametrize("bad", [None, 1, True, "", "0", "-1", "1+", "1-8", "1+0",
                                  "1/0", "2/1", "1d8", "1 to 2", "1 HP", "unknown", "9"*50])
def test_invalid_hd(chart, bad):
    with pytest.raises(HitChartError):
        chart.lookup(bad, 4)
    assert not chart.supports(bad)


@pytest.mark.parametrize("ac", [-7, 10, True, None, "4", 1.5])
def test_invalid_ac(chart, ac):
    with pytest.raises(HitChartError):
        chart.lookup("2", ac)


@pytest.mark.parametrize("fault", ["missing", "duplicate", "extra", "schema", "date", "status",
                                  "active", "ruleset", "label", "band", "ac", "roll", "source", "blank"])
def test_reject_corrupt_or_unapproved_reference(fault):
    rows = approved_rows()
    if fault == "missing": rows.pop()
    elif fault == "duplicate": rows[-1] = rows[0].copy()
    elif fault == "extra": rows.append(rows[0].copy())
    elif fault == "schema": rows[0].pop("RequiredRoll")
    else:
        key, value = {
            "date": ("RecordDate", "2026-11-28"), "status": ("SourceStatus", "SourceChecked"),
            "active": ("Active", 0), "ruleset": ("RulesetCode", "Other"),
            "label": ("HitDiceBandLabel", "wrong"), "band": ("HitDiceBand", 15),
            "ac": ("DefenderAC", -7), "roll": ("RequiredRoll", 21),
            "source": ("SourceReference", "different"), "blank": ("SourceReference", ""),
        }[fault]
        rows[0][key] = value
    with pytest.raises(CatalogueError):
        load_monster_hit_chart(lambda *_: rows, record_date=VERSION)


def test_source_sql_and_immutable_snapshot(chart):
    path = Path(__file__).resolve().parents[2] / "Database/tables/migrations/MonsterHitRoll_Mentzer_Basic_v1_0_0.sql"
    seed = re.findall(r"\((\d+), N'([^']+)', (-?\d+), (\d+)\)", path.read_text(encoding="utf-8"))
    assert len(seed) == 224
    assert {(int(b),int(ac)):int(roll) for b,label,ac,roll in seed} == chart.rolls
    assert all(label == BAND_LABELS[int(b)-1] for b,label,ac,roll in seed)
    with pytest.raises(TypeError):
        chart.rolls[(1,9)] = 1
    with pytest.raises(HitChartError):
        replace(chart, rolls={})
    with pytest.raises(CatalogueError):
        load_monster_hit_chart(lambda *_: [], record_date="bad")


def test_provider_uses_hd_not_identity_and_preserves_character_lookup(chart):
    scene = canonical_three_vs_three().encounter
    actor = scene.opposing_forces[0].side.members[0]
    provider = PrototypeReferenceProvider(chart)
    for hd, expected in (("1-1",15), ("1+1",14), ("2",14), ("17+1",2)):
        for name in ("arbitrary A", "arbitrary B"):
            changed = replace(actor, display_name=name, source_ref="arbitrary.source", monster_hd_ref=hd)
            assert provider.attack_target(changed,4)[0] == expected
    assert provider.attack_target(scene.party.members[0],6) == (14,"BASIC83-CHARACTER-LEVEL1-ATTACK")
    with pytest.raises(UnsupportedRule):
        provider.attack_target(replace(actor,monster_hd_ref=None),4)


def test_web_bootstrap_reads_once_and_fails_closed():
    calls = []
    def reader(sql, params):
        calls.append((sql, params))
        return approved_rows()
    settings = load_config(environ={"AIDM_MODE":"test"})
    app = create_chat_app(settings=settings, hit_chart_reader=reader, hit_chart_version=VERSION)
    assert calls == [(MONSTER_HIT_CHART_SQL, ("MentzerBECMI",VERSION))]
    with TestClient(app) as client:
        assert client.get("/chat").status_code == 200
    assert len(calls) == 1
    with pytest.raises(CatalogueError):
        create_chat_app(settings=settings, hit_chart_reader=lambda *_: [], hit_chart_version=VERSION)
    with pytest.raises(ValueError):
        create_chat_app(settings=settings, hit_chart_version=VERSION)
