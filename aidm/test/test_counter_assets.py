"""DES-041.7 presentation-only counter identity and graph regression."""
from dataclasses import replace
from pathlib import Path
import json
import re
from xml.etree import ElementTree

import pytest

from aidm.b1_fixtures import read_candidates
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.counter_assets import counter_metadata, load_counters, source_key
from aidm.turn_trace import position_graphs, trace_turn, TraceArchive


def test_eight_verified_assets_and_source_rosters():
    assets=load_counters()
    assert set(assets)=={"alho","evro","sho-rembo","goblin","bandit","gnoll","hobgoblin","ralt"}
    assert all(uri.startswith("data:image/webp;base64,UklG") for uri in assets.values())
    template=canonical_three_vs_three().encounter
    for c in read_candidates():
        foes=tuple(replace(template.opposing_forces[0].side.members[0],
            encounter_actor_id=r["actor_id"],display_name=f"{c.species.title()} {i}",
            source_ref=f"Rules.Monster:MentzerBECMI:{c.species}:2026-10-18")
            for i,r in enumerate(c.roster(),1))
        party=tuple(replace(a,source_ref=f"characters.Character:{a.display_name}:2026-10-18")
                    for a in template.party.members)
        data=counter_metadata((*party,*foes))
        assert [data[a.encounter_actor_id]["counter"] for a in party]==["alho","evro","sho-rembo"]
        assert [data[a.encounter_actor_id]["number"] for a in foes]==list(range(1,c.count_max+1))
        assert all(data[a.encounter_actor_id]["counter"]==c.species.lower() for a in foes)
        assert all(data[a.encounter_actor_id]["number"] is None for a in party)
        assert counter_metadata((*party,*foes))==data
    # No name-based guess, and no character/creature namespace collision.
    a=template.party.members[0]
    assert counter_metadata((replace(a,display_name="Goblin 1",source_ref="unknown"),))[a.encounter_actor_id]["counter"] is None
    assert counter_metadata((replace(a,source_ref="owner.character.goblin"),))[a.encounter_actor_id]["counter"] is None
    assert counter_metadata((a,))[a.encounter_actor_id]["counter"]=="alho"


def row(name,ident,counter,number,x,dead=False):
    return dict(id=ident,name=name,kind="actor",frame=("room","floor"),
                x=x,y=0,z=0,party=number is None,npc=False,dead=dead,
                d1=5,d2=5,angle=0,counter=counter,number=number)


def test_graph_reuses_images_preserves_numbers_and_shows_death():
    rows=[row("Alho","pc","alho",None,0),
          row("Goblin 1","g1","goblin",1,25),
          row("Goblin 2","g2","goblin",2,30)]
    snap=dict(version=1,nodes=rows,bounds=((-5,-5,-1),(40,20,10)),encounter="test")
    changed={**snap,"version":2,"nodes":[rows[0],{**rows[1],"dead":True},{**rows[2],"x":15}]}
    before,after=position_graphs(snap,changed)
    assert before.count("data:image/webp;base64,")==2
    assert before.count("<use ")==3 and after.count("<use ")==2
    assert "☠" not in before and "☠" in after
    assert "Goblin 1 (25.000, 0.000, 0.000) ft · dead" in after
    assert ">1</text>" in before and ">1</text>" in after and ">2</text>" in after
    assert re.search(r'viewBox="([^"]+)"',before)[1]==re.search(r'viewBox="([^"]+)"',after)[1]
    for text in (before,after):
        svg=ElementTree.fromstring(re.search(r"(<svg.*?</svg>)",text)[1])
        definitions={n.attrib["id"] for n in svg.findall(".//symbol")}
        assert all(n.attrib["href"][1:] in definitions for n in svg.findall(".//use"))
    assert "data:image/" not in position_graphs({**snap,"nodes":[row("Unknown","u","../../not-allowed",None,0)]},None)[0]


def test_saved_trace_contains_self_contained_images_and_offline_csp(tmp_path):
    archive=TraceArchive(tmp_path/"private")
    snap=dict(version=1,nodes=[row("Alho","pc","alho",None,0)],bounds=None,encounter="test")
    with trace_turn("counter",True,archive=archive,live_key="a"*32) as trace:
        with trace.lock:
            trace.before=snap
            trace._touch()
            trace.graph_revision=trace.revision
        live=archive.read_live("a"*32,0)
        assert "data:image/webp;base64," in live["graph_before"]
        assert archive.read_live("b"*32,0) is None
    report=(archive.default.path/"comment-000001.html").read_text(encoding="utf-8")
    assert "img-src data:" in report
    assert "data:image/webp;base64," in report
    assert 'href="http' not in report
