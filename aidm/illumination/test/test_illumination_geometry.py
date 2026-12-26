"""AIDM-DES-018.2.3 — deterministic illumination coverage and per-observer visibility (pure geometry).

Purpose: Prove the owner-approved rules with exact numbers: an inclusive radius (torch 30 ft, Light spell 15 ft),
         unions of overlapping lights, daylight as an independent environmental fact, line of sight kept separate
         from light, and infravision that is observer-specific, range-limited, heat-dependent and light-suppressed.
Usage:   python -m pytest aidm/illumination/test/test_illumination_geometry.py -q
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial tests.
"""
from __future__ import annotations

from itertools import permutations
from math import inf, nan

import pytest

from aidm.illumination import geometry as g
from aidm.illumination.reference import EMISSION_MAGICAL, EMISSION_PHYSICAL, HEAT_COLD, HEAT_UNKNOWN, HEAT_WARM

TORCH = g.Emitter("torch", EMISSION_PHYSICAL, (0.0, 0.0, 0.0), 30)
SPELL = g.Emitter("spell", EMISSION_MAGICAL, (0.0, 0.0, 0.0), 15)


def field(*emitters, ambient=g.AMBIENT_DARKNESS, unresolved=()):
    return g.IlluminationField(tuple(emitters), ambient, tuple(unresolved))


def vision(actor, *, ft=0, known=True, heat=HEAT_WARM, code="TEST"):
    return g.ActorVision(actor, code, known, ft if known else 0, heat, "HOUSE_ASSUMPTION")


def sight(observer, target, *, flds, positions, los=lambda a, b: True, vis=None, able=lambda a: True):
    return g.evaluate_sight(observer, target, field=flds, positions=positions, los=los, vision=vis or {},
                            observer_able=able)


# ── The rim: inclusive, exact, three-dimensional ─────────────────────────────

@pytest.mark.parametrize("feet,lit", [(0, True), (29.99, True), (30.0, True), (30.0000000001, True), (30.01, False), (45, False)])
def test_a_torch_lights_to_exactly_thirty_feet_and_not_beyond(feet, lit):
    assert field(TORCH).at((feet, 0.0, 0.0)).lit is lit


@pytest.mark.parametrize("feet,lit", [(15.0, True), (15.01, False), (20.0, False), (30.0, False)])
def test_the_light_spell_lights_fifteen_feet_not_thirty(feet, lit):
    """The spell's 30 ft figure is a diameter: radius 15 ft. A 20 ft point is dark under the spell alone."""
    assert field(SPELL).at((feet, 0.0, 0.0)).lit is lit


def test_the_boundary_is_three_dimensional_like_every_other_engine_distance():
    assert field(TORCH).at((18.0, 24.0, 0.0)).lit is True            # 3-4-5 triangle scaled: exactly 30
    assert field(TORCH).at((18.0, 24.0, 1.0)).lit is False          # 30.0167 ft
    assert field(TORCH).at((0.0, 0.0, 30.0)).lit is True


def test_light_kinds_are_reported_separately():
    here = (10.0, 0.0, 0.0)
    assert (field(TORCH).at(here).physical, field(TORCH).at(here).magical) == (True, False)
    assert (field(SPELL).at(here).physical, field(SPELL).at(here).magical) == (False, True)
    both = field(TORCH, SPELL).at(here)
    assert both.physical and both.magical and both.source_ids == ("spell", "torch")


def test_overlapping_lights_form_a_union_and_dark_gaps_stay_dark():
    left = g.Emitter("left", EMISSION_PHYSICAL, (0.0, 0.0, 0.0), 30)
    right = g.Emitter("right", EMISSION_PHYSICAL, (70.0, 0.0, 0.0), 30)
    both = field(left, right)
    assert both.at((29.0, 0.0, 0.0)).source_ids == ("left",)
    assert both.at((41.0, 0.0, 0.0)).source_ids == ("right",)
    assert both.at((35.0, 0.0, 0.0)).lit is False                      # between the circles: 35 from both
    bridge = g.Emitter("bridge", EMISSION_MAGICAL, (35.0, 0.0, 0.0), 15)
    assert field(left, right, bridge).at((35.0, 0.0, 0.0)).source_ids == ("bridge",)
    assert field(left, right, bridge).at((32.0, 0.0, 0.0)).source_ids == ("bridge",)


def test_emitter_order_never_matters():
    emitters = [g.Emitter(f"e{i}", EMISSION_PHYSICAL, (i * 11.0, 0.0, 0.0), 12 + i) for i in range(4)]
    probes = [(x * 3.0, 4.0, 0.0) for x in range(-2, 20)]
    answers = {tuple((f.at(p).lit, f.at(p).source_ids) for p in probes) for f in (field(*order) for order in permutations(emitters))}
    assert len(answers) == 1


@pytest.mark.parametrize("bad", [
    dict(source_id="", emission=EMISSION_PHYSICAL, point=(0, 0, 0), radius_ft=30),
    dict(source_id="x", emission="FIRE", point=(0, 0, 0), radius_ft=30),
    dict(source_id="x", emission=EMISSION_PHYSICAL, point=(0, 0, 0), radius_ft=0),
    dict(source_id="x", emission=EMISSION_PHYSICAL, point=(0, 0, 0), radius_ft=-1),
    dict(source_id="x", emission=EMISSION_PHYSICAL, point=(0, 0, 0), radius_ft=nan),
    dict(source_id="x", emission=EMISSION_PHYSICAL, point=(0, 0, inf), radius_ft=30),
    dict(source_id="x", emission=EMISSION_PHYSICAL, point=(0, 0), radius_ft=30),
])
def test_an_invalid_emitter_is_refused_not_repaired(bad):
    with pytest.raises(ValueError):
        g.Emitter(**bad)


def test_a_field_refuses_untyped_emitters_and_unknown_ambient():
    with pytest.raises(ValueError):
        g.IlluminationField(({"radius": 30},), g.AMBIENT_DARKNESS)
    with pytest.raises(ValueError):
        g.IlluminationField([TORCH], g.AMBIENT_DARKNESS)
    with pytest.raises(ValueError):
        g.IlluminationField((TORCH,), "TWILIGHT")


# ── Daylight is its own environmental fact ───────────────────────────────────

def test_daylight_lights_every_point_without_any_light_source():
    day = field(ambient=g.AMBIENT_DAYLIGHT)
    lit = day.at((9999.0, -50.0, 3.0))
    assert lit.lit and lit.daylight and not lit.physical and not lit.magical


def test_environment_facts_follow_ambient_only_so_torches_and_magic_never_make_daylight():
    assert g.environment_facts(g.AMBIENT_DAYLIGHT) == {"FULL_DAYLIGHT": True}
    assert g.environment_facts(g.AMBIENT_DARKNESS) == {"FULL_DAYLIGHT": False}
    # A field full of torches and magic in the dark is still not daylight.
    assert field(TORCH, SPELL).at((1.0, 0.0, 0.0)).daylight is False
    with pytest.raises(ValueError):
        g.environment_facts("TWILIGHT")


# ── Sight: line of sight and light are two separate facts ────────────────────

LIT_POSITIONS = {"pc": (0.0, 0.0, 0.0), "foe": (25.0, 0.0, 0.0)}
DARK_POSITIONS = {"pc": (0.0, 0.0, 0.0), "foe": (45.0, 0.0, 0.0)}


def test_a_lit_target_in_line_of_sight_is_seen_by_light():
    found = sight("pc", "foe", flds=field(TORCH), positions=LIT_POSITIONS)
    assert (found.visible, found.basis, found.reason, found.light_source_ids) == (True, g.BASIS_LIGHT, g.VISIBLE_LIT, ("torch",))
    assert found.sees and found.allows_reading


def test_an_unlit_target_is_not_seen_by_an_ordinary_observer():
    found = sight("pc", "foe", flds=field(TORCH), positions=DARK_POSITIONS, vis={"pc": vision("pc", ft=0, known=False)})
    assert found.visible is False and found.basis is None and not found.sees


def test_the_observer_need_not_be_lit_to_see_a_lit_target():
    positions = {"pc": (-60.0, 0.0, 0.0), "foe": (0.0, 0.0, 0.0)}
    assert sight("pc", "foe", flds=field(TORCH), positions=positions).visible is True


def test_clear_line_of_sight_does_not_make_a_dark_target_visible_and_light_does_not_defeat_a_blocked_line():
    in_dark = sight("pc", "foe", flds=field(TORCH), positions=DARK_POSITIONS, los=lambda a, b: True)
    assert in_dark.visible is False                                  # clear line, no light
    blocked = sight("pc", "foe", flds=field(TORCH), positions=LIT_POSITIONS, los=lambda a, b: False)
    assert (blocked.visible, blocked.reason) == (False, g.NO_LINE_OF_SIGHT)   # light, but no line


def test_unknown_line_of_sight_or_position_is_not_established_and_never_visible():
    unknown_los = sight("pc", "foe", flds=field(TORCH), positions=LIT_POSITIONS, los=lambda a, b: None)
    assert (unknown_los.visible, unknown_los.reason, unknown_los.sees) == (None, g.LOS_UNKNOWN, False)
    missing = sight("pc", "foe", flds=field(TORCH), positions={"pc": (0.0, 0.0, 0.0)})
    assert (missing.visible, missing.reason, missing.sees) == (None, g.POSITION_UNKNOWN, False)


def test_an_observer_who_cannot_act_sees_nothing():
    found = sight("pc", "foe", flds=field(TORCH), positions=LIT_POSITIONS, able=lambda a: False)
    assert (found.visible, found.reason) == (False, g.OBSERVER_UNABLE)


def test_daylight_shows_a_target_with_no_lights_at_all_and_still_needs_line_of_sight():
    day = field(ambient=g.AMBIENT_DAYLIGHT)
    found = sight("pc", "foe", flds=day, positions=DARK_POSITIONS)
    assert (found.visible, found.basis, found.reason) == (True, g.BASIS_DAYLIGHT, g.VISIBLE_DAYLIGHT) and found.allows_reading
    assert sight("pc", "foe", flds=day, positions=DARK_POSITIONS, los=lambda a, b: False).visible is False


def test_a_source_whose_position_cannot_be_resolved_leaves_dark_targets_unknown_not_dark():
    found = sight("pc", "foe", flds=field(TORCH, unresolved=("lost-torch",)), positions=DARK_POSITIONS)
    assert (found.visible, found.reason) == (None, g.LIGHT_UNKNOWN)
    assert found.sees is False


# ── Infravision: observer-specific, range-limited, heat-dependent, suppressed by light ──

DWARF = {"pc": vision("pc", ft=60, code="DWARF"), "foe": vision("foe", ft=60, heat=HEAT_WARM, code="GOBLIN")}


def positions_at(feet):
    return {"pc": (0.0, 0.0, 0.0), "foe": (feet, 0.0, 0.0)}


@pytest.mark.parametrize("feet,expected", [(10, True), (59.99, True), (60.0, True), (60.01, False), (90, False)])
def test_infravision_reaches_exactly_its_range_for_a_warm_target_in_the_dark(feet, expected):
    found = sight("pc", "foe", flds=field(), positions=positions_at(feet), vis=DWARF)
    assert found.sees is expected
    if expected:
        assert (found.basis, found.reason) == (g.BASIS_INFRAVISION, g.VISIBLE_INFRAVISION)
    else:
        assert found.reason == g.INFRA_OUT_OF_RANGE


def test_infravision_is_observer_specific_one_sees_what_another_cannot():
    vis = {"dwarf": vision("dwarf", ft=60, code="DWARF"), "human": vision("human", ft=0, known=False, code="HUMAN"),
           "goblin": vision("goblin", ft=60, heat=HEAT_WARM, code="GOBLIN")}
    positions = {"dwarf": (0.0, 0.0, 0.0), "human": (0.0, 5.0, 0.0), "goblin": (40.0, 0.0, 0.0)}
    kwargs = dict(flds=field(), positions=positions, vis=vis)
    assert sight("dwarf", "goblin", **kwargs).sees is True
    assert sight("human", "goblin", **kwargs).sees is False


def test_light_on_the_observer_suppresses_infravision_even_for_a_dark_target():
    positions = {"pc": (5.0, 0.0, 0.0), "foe": (45.0, 0.0, 0.0)}      # pc in torch light, foe 45 ft from the torch: dark
    found = sight("pc", "foe", flds=field(TORCH), positions=positions, vis=DWARF)
    assert (found.visible, found.reason) == (False, g.INFRA_BLOCKED_BY_LIGHT)
    magic = sight("pc", "foe", flds=field(g.Emitter("m", EMISSION_MAGICAL, (5.0, 0.0, 0.0), 15)), positions=positions, vis=DWARF)
    assert magic.reason == g.INFRA_BLOCKED_BY_LIGHT                    # magical light interferes as well


def test_infravision_returns_when_the_light_goes_out():
    positions = {"pc": (5.0, 0.0, 0.0), "foe": (45.0, 0.0, 0.0)}
    assert sight("pc", "foe", flds=field(TORCH), positions=positions, vis=DWARF).sees is False
    assert sight("pc", "foe", flds=field(), positions=positions, vis=DWARF).sees is True


def test_infravision_never_reveals_a_cold_or_unknown_heat_target():
    for heat, reason in ((HEAT_COLD, g.INFRA_TARGET_COLD), (HEAT_UNKNOWN, g.INFRA_TARGET_HEAT_UNKNOWN)):
        vis = {"pc": vision("pc", ft=60), "foe": vision("foe", ft=0, heat=heat)}
        found = sight("pc", "foe", flds=field(), positions=positions_at(20), vis=vis)
        assert (found.visible, found.reason) == (False, reason)
    assert sight("pc", "foe", flds=field(), positions=positions_at(20), vis={"pc": vision("pc", ft=60)}).reason == g.INFRA_TARGET_HEAT_UNKNOWN


def test_an_observer_without_established_infravision_never_gets_it_by_default():
    for vis in ({"pc": vision("pc", ft=0, known=False)}, {"pc": vision("pc", ft=0)}, {}):
        found = sight("pc", "foe", flds=field(), positions=positions_at(10), vis=vis)
        assert found.visible is False and found.basis is None


def test_infravision_is_not_enough_to_read_but_light_and_daylight_are():
    seen = sight("pc", "foe", flds=field(), positions=positions_at(20), vis=DWARF)
    assert seen.sees and not seen.allows_reading
    assert sight("pc", "foe", flds=field(TORCH), positions=positions_at(20), vis=DWARF).allows_reading
    assert sight("pc", "foe", flds=field(ambient=g.AMBIENT_DAYLIGHT), positions=positions_at(20), vis=DWARF).allows_reading


def test_infravision_still_needs_a_line_of_sight():
    found = sight("pc", "foe", flds=field(), positions=positions_at(20), vis=DWARF, los=lambda a, b: False)
    assert (found.visible, found.reason) == (False, g.NO_LINE_OF_SIGHT)


# ── The model: memoised, live ability, one rule for collective sight ─────────

def test_the_model_memoises_each_pair_and_reads_ability_live():
    able = {"pc": True}
    model = g.VisibilityModel(field(TORCH), LIT_POSITIONS, lambda a, b: True, {}, lambda a: able.get(a, True))
    assert model.sees("pc", "foe") is True
    assert model.sees("pc", "foe") is True
    assert model.evaluations == 1
    able["pc"] = False                                                  # the observer falls mid-round
    assert model.sight("pc", "foe").reason == g.OBSERVER_UNABLE and model.evaluations == 1
    able["pc"] = True
    assert model.sees("pc", "foe") is True and model.evaluations == 1


def test_a_collective_sighting_comes_from_the_same_per_observer_answers():
    vis = {"dwarf": vision("dwarf", ft=60), "human": vision("human", ft=0, known=False), "foe": vision("foe", heat=HEAT_WARM)}
    positions = {"dwarf": (0.0, 0.0, 0.0), "human": (0.0, 10.0, 0.0), "foe": (50.0, 0.0, 0.0)}
    model = g.VisibilityModel(field(), positions, lambda a, b: True, vis, lambda a: True)
    best = model.best_sight(("human", "dwarf"), "foe")
    assert best is not None and best.observer_id == "dwarf" and best.basis == g.BASIS_INFRAVISION
    assert model.best_sight(("human",), "foe") is None
    assert model.best_sight(("foe",), "foe") is None                    # nobody sights themself


def test_collective_sight_prefers_light_over_infravision():
    vis = {"dwarf": vision("dwarf", ft=60), "human": vision("human", ft=0, known=False), "foe": vision("foe", heat=HEAT_WARM)}
    positions = {"dwarf": (0.0, 0.0, 0.0), "human": (40.0, 0.0, 0.0), "foe": (50.0, 0.0, 0.0)}
    lamp = g.Emitter("lamp", EMISSION_PHYSICAL, (50.0, 0.0, 0.0), 10)   # the foe carries a lamp: it is lit
    model = g.VisibilityModel(field(lamp), positions, lambda a, b: True, vis, lambda a: True)
    best = model.best_sight(("dwarf", "human"), "foe")
    assert best.basis == g.BASIS_LIGHT


def test_point_lit_and_vision_lookups_report_what_the_model_holds():
    vis = {"pc": vision("pc", ft=60)}
    model = g.VisibilityModel(field(TORCH), LIT_POSITIONS, lambda a, b: True, vis, lambda a: True)
    assert model.point_lit("pc").lit and model.point_lit("nobody") is None
    assert model.observer_vision("pc").infravision_range == 60 and model.observer_vision("nobody") is None
    assert vision("pc", ft=0, known=False).infravision_range is None
