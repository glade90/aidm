"""AIDM-DES-018.2.3 — the Bookkeeper light-source ledger: individual sources, burn time, hands and commands.

Purpose: Prove the owner-approved Bookkeeper rules: each light is an individual source with a holder or a fixed
         place; burn time follows the GameClock (never the wall clock); extinguishing pauses and relighting resumes;
         a spent torch cannot relight; a dropped torch keeps burning where it lies; hands are never silently freed;
         light handling costs the actor's round action except a voluntary drop; and every rejection changes nothing.
Usage:   python -m pytest aidm/illumination/test/test_illumination_ledger.py -q
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial tests.
"""
from __future__ import annotations

import pytest

from aidm.illumination.ledger import (
    CommandKind, HandsContext, LightCommand, LightContext, LightLedger, LightSeed, LightSource, LightState, LightingError,
)
from aidm.illumination.reference import LightingReference
from aidm.illumination.test.lighting_support import reference

NOW = 10_000
SIDES = {"pc": "party", "ally": "party", "foe": "wild"}
HERE = {"pc": (0.0, 0.0, 0.0), "ally": (3.0, 0.0, 0.0), "foe": (40.0, 0.0, 0.0)}


def new_ledger(*seeds, fuel=(), now=NOW):
    ledger = LightLedger(reference(), now=now)
    for seed in seeds:
        ledger.add_source(seed)
    for actor, flasks in fuel:
        ledger.add_fuel(actor, flasks)
    return ledger


def ctx(ledger, *, round_index=1, boundary=True, positions=None, reach=5.0, hands=None, sides=None, witness=frozenset(),
        now=None):
    hands = hands if hands is not None else {a: HandsContext(2, 1) for a in SIDES}
    return LightContext(ledger.now if now is None else now, round_index, boundary, positions or HERE, reach, hands,
                        sides or SIDES, witness)


_serial = iter(range(10_000))


def cmd(kind, actor="pc", source="t1", to=None):
    return LightCommand(kind, f"c{next(_serial)}", actor, source, to)


def run(ledger, kind, actor="pc", source="t1", to=None, **context):
    return ledger.execute(ctx(ledger, **context), cmd(kind, actor, source, to))


def held_torch(source_id="t1", holder="pc", state=LightState.LIT, remaining=None, **extra):
    return LightSeed(source_id, "TORCH", "Torch", state, remaining, holder_id=holder, **extra)


def grounded_torch(source_id="t1", at=(1.0, 0.0, 0.0), state=LightState.LIT, remaining=None):
    return LightSeed(source_id, "TORCH", "Torch", state, remaining, position=at)


# ── Seeding comes from the reference, never from constants ───────────────────

def test_a_new_source_burns_for_the_reference_duration_of_its_profile():
    ref = reference()
    ledger = new_ledger(held_torch("t1"), LightSeed("l1", "LANTERN", "Lantern", LightState.LIT, holder_id="pc"),
                        LightSeed("s1", "LIGHT_SPELL_CLERIC", "Light", LightState.LIT, anchor_id="pc"))
    for source_id, code in (("t1", "TORCH"), ("l1", "LANTERN"), ("s1", "LIGHT_SPELL_CLERIC")):
        source = ledger.get(source_id)
        assert source.remaining_seconds == ref.light(code).burn_seconds
        assert source.expires_at == NOW + ref.light(code).burn_seconds and source.lit_since == NOW


def test_a_source_has_exactly_one_place_and_a_lit_one_a_consistent_clock():
    with pytest.raises(LightingError):
        LightSource("x", "TORCH", "Torch", LightState.UNLIT, 10)                      # nowhere
    with pytest.raises(LightingError):
        LightSource("x", "TORCH", "Torch", LightState.UNLIT, 10, holder_id="pc", position=(0.0, 0.0, 0.0))
    with pytest.raises(LightingError):
        LightSource("x", "TORCH", "Torch", LightState.LIT, 10, holder_id="pc", lit_since=5, expires_at=20)   # 15 != 10
    with pytest.raises(LightingError):
        LightSource("x", "TORCH", "Torch", LightState.UNLIT, 10, holder_id="pc", lit_since=5, expires_at=15)
    with pytest.raises(LightingError):
        LightSource("x", "TORCH", "Torch", LightState.EXHAUSTED, 4, holder_id="pc")
    with pytest.raises(LightingError):
        LightSource("x", "TORCH", "  ", LightState.UNLIT, 10, holder_id="pc")


@pytest.mark.parametrize("seed", [
    LightSeed("t1", "TORCH", "Torch", LightState.LIT, 3601, holder_id="pc"),                # more than the profile holds
    LightSeed("t1", "TORCH", "Torch", LightState.LIT, 0, holder_id="pc"),                   # lit with nothing to burn
    LightSeed("t1", "TORCH", "Torch", LightState.UNLIT, 0, holder_id="pc"),
    LightSeed("t1", "LIGHT_SPELL_CLERIC", "Light", LightState.LIT, holder_id="pc"),         # magic is never carried in hands
    LightSeed("t1", "LIGHT_SPELL_CLERIC", "Light", LightState.UNLIT, anchor_id="pc"),       # magic is active or expired
    LightSeed("t1", "NO_SUCH_PROFILE", "Torch", LightState.LIT, holder_id="pc"),
])
def test_an_invalid_source_is_refused_when_it_is_seeded(seed):
    ledger = new_ledger()
    with pytest.raises(Exception) as caught:
        ledger.add_source(seed)
    assert isinstance(caught.value, ValueError)
    assert ledger.sources() == ()


def test_a_duplicate_source_id_or_untyped_seed_is_refused():
    ledger = new_ledger(held_torch("t1"))
    with pytest.raises(LightingError):
        ledger.add_source(held_torch("t1", holder="ally"))
    with pytest.raises(LightingError):
        ledger.add_source({"source_id": "t2"})


# ── Time comes from the GameClock only ───────────────────────────────────────

def test_a_torch_burns_out_at_exactly_its_reference_duration_not_a_second_sooner():
    ledger = new_ledger(held_torch("t1"))
    life = reference().light("TORCH").burn_seconds
    assert ledger.advance_to(NOW + life - 1) == ()
    assert ledger.get("t1").state is LightState.LIT and ledger.remaining_at(ledger.get("t1")) == 1
    receipts = ledger.advance_to(NOW + life)
    assert [(r.source_id, r.expired_at, r.holder_id) for r in receipts] == [("t1", NOW + life, "pc")]
    spent = ledger.get("t1")
    assert spent.state is LightState.EXHAUSTED and spent.remaining_seconds == 0 and spent.expires_at is None


def test_a_lantern_outlasts_a_torch_and_a_spell_sits_between_them_on_one_clock():
    ref = reference()
    ledger = new_ledger(held_torch("t1"), LightSeed("l1", "LANTERN", "Lantern", LightState.LIT, holder_id="ally"),
                        LightSeed("s1", "LIGHT_SPELL_CLERIC", "Light", LightState.LIT, anchor_id="pc"))
    ledger.advance_to(NOW + ref.light("TORCH").burn_seconds)
    assert {s.source_id: s.state for s in ledger.sources()} == {"t1": LightState.EXHAUSTED, "l1": LightState.LIT, "s1": LightState.LIT}
    ledger.advance_to(NOW + ref.light("LIGHT_SPELL_CLERIC").burn_seconds)
    assert {s.source_id: s.state for s in ledger.sources()} == {"t1": LightState.EXHAUSTED, "l1": LightState.LIT, "s1": LightState.EXHAUSTED}
    ledger.advance_to(NOW + ref.light("LANTERN").burn_seconds)
    assert all(s.state is LightState.EXHAUSTED for s in ledger.sources())
    assert ref.light("TORCH").burn_seconds < ref.light("LIGHT_SPELL_CLERIC").burn_seconds < ref.light("LANTERN").burn_seconds


def test_time_is_monotonic_idempotent_and_only_an_expiry_changes_the_version():
    ledger = new_ledger(held_torch("t1"))
    before = ledger.version
    assert ledger.advance_to(NOW) == () and ledger.version == before
    assert ledger.advance_to(NOW + 100) == () and ledger.version == before and ledger.now == NOW + 100
    with pytest.raises(LightingError):
        ledger.advance_to(NOW + 50)
    ledger.advance_to(NOW + reference().light("TORCH").burn_seconds)
    assert ledger.version == before + 1
    again = ledger.version
    ledger.advance_to(NOW + reference().light("TORCH").burn_seconds)
    assert ledger.version == again
    for bad in (-1, 1.5, "10", None):
        with pytest.raises(LightingError):
            ledger.advance_to(bad)


def test_an_unlit_source_does_not_burn_while_time_passes():
    ledger = new_ledger(held_torch("t1", state=LightState.UNLIT, remaining=900))
    ledger.advance_to(NOW + 100_000)
    assert ledger.get("t1").state is LightState.UNLIT and ledger.get("t1").remaining_seconds == 900


# ── Lighting, extinguishing and relighting ───────────────────────────────────

def test_lighting_a_held_torch_starts_its_clock_and_costs_the_actors_action():
    ledger = new_ledger(held_torch("t1", state=LightState.UNLIT, remaining=1200))
    result = run(ledger, CommandKind.IGNITE)
    assert (result.accepted, result.consumed_action, result.code) == (True, True, "OK")
    lit = ledger.get("t1")
    assert (lit.state, lit.lit_since, lit.expires_at) == (LightState.LIT, NOW, NOW + 1200)
    assert ledger.action_used("pc", 1) == "IGNITE" and ledger.action_used("pc", 2) is None


def test_extinguishing_pauses_the_burn_budget_and_relighting_resumes_what_is_left():
    ledger = new_ledger(held_torch("t1"))
    ledger.advance_to(NOW + 600)
    out = run(ledger, CommandKind.EXTINGUISH, round_index=1, now=NOW + 600)
    assert out.accepted and out.detail["remaining_seconds"] == reference().light("TORCH").burn_seconds - 600
    snuffed = ledger.get("t1")
    assert (snuffed.state, snuffed.expires_at, snuffed.ever_extinguished) == (LightState.UNLIT, None, True)
    ledger.advance_to(NOW + 5000)                                     # a long time in the dark: nothing burns
    assert ledger.get("t1").remaining_seconds == reference().light("TORCH").burn_seconds - 600
    relit = run(ledger, CommandKind.IGNITE, round_index=2)
    assert relit.accepted and ledger.get("t1").expires_at == NOW + 5000 + reference().light("TORCH").burn_seconds - 600


def test_a_spent_torch_cannot_be_relit_and_a_magical_light_cannot_be_lit_or_put_out_by_an_actor():
    ledger = new_ledger(held_torch("t1"), LightSeed("s1", "LIGHT_SPELL_CLERIC", "Light", LightState.LIT, anchor_id="pc"))
    ledger.advance_to(NOW + reference().light("TORCH").burn_seconds)
    spent = run(ledger, CommandKind.IGNITE)
    assert (spent.accepted, spent.code) == (False, "SOURCE_EXHAUSTED")
    assert run(ledger, CommandKind.IGNITE, source="s1").code == "NOT_IGNITABLE"
    assert run(ledger, CommandKind.EXTINGUISH, source="s1").code == "NOT_EXTINGUISHABLE"
    assert run(ledger, CommandKind.PICK_UP, source="s1").code == "NOT_PORTABLE"
    assert run(ledger, CommandKind.DROP, source="s1").code == "NOT_HELD"


def test_state_checks_come_before_access_so_the_reason_is_the_real_one():
    ledger = new_ledger(held_torch("t1"), held_torch("far", holder="foe"))
    assert run(ledger, CommandKind.IGNITE).code == "ALREADY_LIT"
    assert run(ledger, CommandKind.IGNITE, source="far").code == "ALREADY_LIT"        # not "no access" first
    unlit = new_ledger(held_torch("t1", state=LightState.UNLIT, remaining=100))
    assert run(unlit, CommandKind.EXTINGUISH).code == "NOT_LIT"


def test_a_source_must_be_held_or_within_reach_to_be_handled():
    ledger = new_ledger(held_torch("held", holder="ally", state=LightState.UNLIT, remaining=100),
                        grounded_torch("near", at=(4.0, 0.0, 0.0), state=LightState.UNLIT, remaining=100),
                        grounded_torch("far", at=(5.01, 0.0, 0.0), state=LightState.UNLIT, remaining=100))
    assert run(ledger, CommandKind.IGNITE, source="held").code == "NO_ACCESS"           # someone else is holding it
    assert run(ledger, CommandKind.IGNITE, source="far").code == "NO_ACCESS"
    assert run(ledger, CommandKind.IGNITE, source="near").accepted
    assert run(ledger, CommandKind.IGNITE, source="near", positions={"foe": (0.0, 0.0, 0.0)}, round_index=2).code == "ALREADY_LIT", \
        "the state is judged before access, so an already burning source is reported as such"


def test_an_actor_whose_position_is_not_established_cannot_handle_a_lying_source():
    ledger = new_ledger(grounded_torch("t1", state=LightState.UNLIT, remaining=100))
    assert run(ledger, CommandKind.IGNITE, positions={"foe": (0.0, 0.0, 0.0)}).code == "UNKNOWN_POSITION"


# ── Dropping and picking up ──────────────────────────────────────────────────

def test_dropping_a_burning_torch_frees_the_hand_and_it_keeps_burning_where_it_lies():
    ledger = new_ledger(held_torch("t1"))
    assert ledger.hands_used_by_lights("pc") == 1
    expiry = ledger.get("t1").expires_at
    result = run(ledger, CommandKind.DROP, positions={**HERE, "pc": (7.0, 2.0, 0.0)})
    assert result.accepted and result.consumed_action is False                         # a voluntary drop is free
    dropped = ledger.get("t1")
    assert dropped.grounded and dropped.position == (7.0, 2.0, 0.0) and dropped.holder_id is None
    assert dropped.state is LightState.LIT and dropped.expires_at == expiry            # the timer is untouched
    assert ledger.hands_used_by_lights("pc") == 0
    ledger.advance_to(NOW + 100)
    assert ledger.get("t1").position == (7.0, 2.0, 0.0) and ledger.remaining_at(ledger.get("t1")) == reference().light("TORCH").burn_seconds - 100


def test_dropping_is_free_even_after_the_action_was_spent_and_a_pickup_is_not():
    ledger = new_ledger(held_torch("t1", state=LightState.UNLIT, remaining=500), held_torch("t2", holder="ally"))
    assert run(ledger, CommandKind.IGNITE).accepted
    assert run(ledger, CommandKind.DROP).accepted
    again = run(ledger, CommandKind.PICK_UP)
    assert (again.accepted, again.code) == (False, "ACTION_ALREADY_USED")
    assert run(ledger, CommandKind.PICK_UP, round_index=2).accepted


def test_a_pickup_needs_reach_and_a_free_hand_and_keeps_a_burning_torch_burning():
    ledger = new_ledger(grounded_torch("t1", at=(2.0, 0.0, 0.0)))
    expiry = ledger.get("t1").expires_at
    assert run(ledger, CommandKind.PICK_UP, hands={"pc": HandsContext(2, 2)}).code == "HANDS_FULL"          # sword and shield
    assert run(ledger, CommandKind.PICK_UP, hands={"pc": HandsContext(2, None)}).code == "HANDS_UNKNOWN"     # equipment unknown: fail closed
    assert run(ledger, CommandKind.PICK_UP, positions={**HERE, "pc": (-20.0, 0.0, 0.0)}).code == "NO_ACCESS"
    got = run(ledger, CommandKind.PICK_UP)
    assert got.accepted and got.consumed_action
    held = ledger.get("t1")
    assert held.holder_id == "pc" and held.position is None and held.state is LightState.LIT and held.expires_at == expiry


def test_nothing_is_freed_silently_a_second_torch_needs_a_second_hand():
    ledger = new_ledger(held_torch("t1"), grounded_torch("t2", at=(1.0, 0.0, 0.0)))
    assert run(ledger, CommandKind.PICK_UP, source="t2", hands={"pc": HandsContext(2, 1)}).code == "HANDS_FULL"   # sword + torch
    assert ledger.get("t1").holder_id == "pc" and ledger.get("t2").grounded, "the held torch was not put down for it"
    ok = run(ledger, CommandKind.PICK_UP, source="t2", hands={"pc": HandsContext(2, 0)})                          # bare hands
    assert ok.accepted and ledger.hands_used_by_lights("pc") == 2


@pytest.mark.parametrize("equipment,accepted", [(0, True), (1, True), (2, False)])
def test_hand_occupancy_decides_who_may_take_a_light(equipment, accepted):
    """0 = bare hands, 1 = one-handed weapon, 2 = sword and shield or a two-handed weapon."""
    ledger = new_ledger(grounded_torch("t1", at=(1.0, 0.0, 0.0)))
    result = run(ledger, CommandKind.PICK_UP, hands={"pc": HandsContext(2, equipment)})
    assert result.accepted is accepted and (accepted or result.code == "HANDS_FULL")


def test_only_a_lying_portable_unspent_source_can_be_picked_up():
    ledger = new_ledger(held_torch("t1", holder="ally"), grounded_torch("spent", at=(1.0, 0.0, 0.0)))
    assert run(ledger, CommandKind.PICK_UP, source="t1").code == "NOT_GROUNDED"
    ledger.advance_to(NOW + reference().light("TORCH").burn_seconds)
    assert run(ledger, CommandKind.PICK_UP, source="spent").code == "SOURCE_EXHAUSTED"


# ── Handing a light over ─────────────────────────────────────────────────────

def test_a_light_can_be_handed_to_a_side_mate_in_reach_with_a_free_hand():
    ledger = new_ledger(held_torch("t1"))
    done = run(ledger, CommandKind.TRANSFER, to="ally")
    assert done.accepted and done.consumed_action and ledger.get("t1").holder_id == "ally"
    assert (ledger.hands_used_by_lights("pc"), ledger.hands_used_by_lights("ally")) == (0, 1)


@pytest.mark.parametrize("receiver,hands,code", [
    ("pc", None, "RECEIVER_INVALID"),                                                   # itself
    ("foe", None, "RECEIVER_INVALID"),                                                  # the other side
    ("nobody", None, "RECEIVER_INVALID"),
    ("ally", {"pc": HandsContext(2, 1), "ally": HandsContext(2, 2)}, "HANDS_FULL"),     # receiver's hands are full
    ("ally", {"pc": HandsContext(2, 1)}, "HANDS_UNKNOWN"),
])
def test_a_handover_is_refused_for_the_wrong_receiver_or_a_full_hand(receiver, hands, code):
    ledger = new_ledger(held_torch("t1"))
    result = run(ledger, CommandKind.TRANSFER, to=receiver, **({"hands": hands} if hands is not None else {}))
    assert (result.accepted, result.code) == (False, code)
    assert ledger.get("t1").holder_id == "pc"


def test_a_handover_out_of_reach_or_of_a_light_the_actor_does_not_hold_is_refused():
    ledger = new_ledger(held_torch("t1"), held_torch("t2", holder="ally"))
    far = {**HERE, "ally": (30.0, 0.0, 0.0)}
    assert run(ledger, CommandKind.TRANSFER, to="ally", positions=far).code == "NO_ACCESS"
    assert run(ledger, CommandKind.TRANSFER, source="t2", to="pc").code == "NOT_HELD"


# ── Lantern fuel ─────────────────────────────────────────────────────────────

def lantern_ledger(remaining=100, state=LightState.UNLIT, fuel=1):
    return new_ledger(LightSeed("t1", "LANTERN", "Lantern", state, remaining, holder_id="pc"), fuel=(("pc", fuel),))


def test_refuelling_a_lantern_uses_one_flask_and_restores_the_full_burn_without_duplicating_fuel():
    ledger = lantern_ledger(remaining=100, fuel=2)
    result = run(ledger, CommandKind.REFUEL)
    assert result.accepted and result.consumed_action and ledger.fuel_flasks("pc") == 1
    assert ledger.get("t1").remaining_seconds == reference().light("LANTERN").burn_seconds
    assert run(ledger, CommandKind.REFUEL, round_index=2).code == "ALREADY_FULL"
    assert ledger.fuel_flasks("pc") == 1, "a refused refuel wastes no flask"


@pytest.mark.parametrize("ledger_factory,code", [
    (lambda: lantern_ledger(fuel=0), "NO_FUEL_STOCK"),
    (lambda: lantern_ledger(state=LightState.LIT, remaining=100), "SOURCE_LIT"),
    (lambda: new_ledger(held_torch("t1", state=LightState.UNLIT, remaining=100), fuel=(("pc", 1),)), "NOT_REFUELABLE"),
])
def test_refuelling_is_refused_without_fuel_while_lit_or_for_a_torch(ledger_factory, code):
    ledger = ledger_factory()
    assert run(ledger, CommandKind.REFUEL).code == code


def test_an_exhausted_lantern_can_be_refuelled_and_lit_again_but_a_torch_cannot():
    ledger = lantern_ledger(remaining=1, state=LightState.LIT)
    ledger.advance_to(NOW + 1)
    assert ledger.get("t1").state is LightState.EXHAUSTED
    assert run(ledger, CommandKind.IGNITE, now=NOW + 1).code == "SOURCE_EXHAUSTED"
    assert run(ledger, CommandKind.REFUEL, now=NOW + 1).accepted
    assert run(ledger, CommandKind.IGNITE, round_index=2, now=NOW + 1).accepted


# ── The action budget, the declaration boundary and exact-once commands ──────

def test_one_light_action_per_actor_per_round_and_the_next_round_is_fresh():
    ledger = new_ledger(held_torch("t1", state=LightState.UNLIT, remaining=500))
    assert run(ledger, CommandKind.IGNITE).accepted
    second = run(ledger, CommandKind.EXTINGUISH)
    assert (second.accepted, second.code) == (False, "ACTION_ALREADY_USED")
    assert run(ledger, CommandKind.EXTINGUISH, round_index=2).accepted
    other = new_ledger(held_torch("t1", state=LightState.UNLIT, remaining=500))
    assert run(other, CommandKind.IGNITE, round_index=1).accepted


def test_the_action_budget_is_per_actor_not_per_side():
    ledger = new_ledger(held_torch("a", holder="pc", state=LightState.UNLIT, remaining=500),
                        held_torch("b", holder="ally", state=LightState.UNLIT, remaining=500))
    assert run(ledger, CommandKind.IGNITE, source="a").accepted
    assert run(ledger, CommandKind.IGNITE, actor="ally", source="b").accepted


def test_nothing_happens_out_of_turn_not_even_a_free_drop():
    ledger = new_ledger(held_torch("t1"))
    before = ledger.snapshot()
    for kind in (CommandKind.DROP, CommandKind.EXTINGUISH):
        refused = run(ledger, kind, boundary=False)
        assert (refused.accepted, refused.code) == (False, "NOT_AT_DECLARATION_BOUNDARY")
    assert ledger.snapshot() == before


def test_a_command_stamped_with_another_time_or_a_repeated_id_is_refused():
    ledger = new_ledger(held_torch("t1"))
    ledger.advance_to(NOW + 10)
    assert run(ledger, CommandKind.EXTINGUISH, now=NOW).code == "STALE_TIME"
    assert run(ledger, CommandKind.EXTINGUISH, now=NOW + 11).code == "STALE_TIME"
    same = LightCommand(CommandKind.DROP, "once", "pc", "t1")
    assert ledger.execute(ctx(ledger), same).accepted
    assert ledger.execute(ctx(ledger), same).code == "DUPLICATE_COMMAND"
    for bad_round in (0, -1, 1.5):
        assert run(ledger, CommandKind.EXTINGUISH, round_index=bad_round).code == "STALE_TIME"


def test_unknown_sources_and_actors_are_refused_without_effect():
    ledger = new_ledger(held_torch("t1"))
    assert run(ledger, CommandKind.EXTINGUISH, source="nope").code == "UNKNOWN_SOURCE"
    assert run(ledger, CommandKind.EXTINGUISH, actor="ghost").code == "UNKNOWN_ACTOR"


def test_every_refusal_leaves_the_whole_ledger_unchanged():
    ledger = new_ledger(held_torch("t1"), grounded_torch("t2", at=(30.0, 0.0, 0.0)), fuel=(("pc", 1),))
    before = ledger.snapshot()
    refusals = [
        (CommandKind.IGNITE, "pc", "t1", None), (CommandKind.PICK_UP, "pc", "t2", None), (CommandKind.REFUEL, "pc", "t1", None),
        (CommandKind.TRANSFER, "pc", "t1", "foe"), (CommandKind.DROP, "ally", "t1", None), (CommandKind.EXTINGUISH, "ally", "t1", None),
    ]
    for kind, actor, source, to in refusals:
        assert run(ledger, kind, actor, source, to).accepted is False
    assert ledger.snapshot() == before and ledger.version == before.version


def test_a_command_makes_the_actor_and_its_witnesses_aware_of_the_source():
    ledger = new_ledger(held_torch("t1", state=LightState.UNLIT, remaining=500))
    assert ledger.get("t1").known_to_sides == frozenset()
    run(ledger, CommandKind.IGNITE, witness=frozenset({"wild"}))
    assert ledger.get("t1").known_to_sides == frozenset({"party", "wild"})


def test_a_preview_answers_like_execute_but_changes_nothing():
    ledger = new_ledger(held_torch("t1"))
    before = ledger.snapshot()
    ahead = ledger.preview(ctx(ledger), cmd(CommandKind.DROP))
    assert ahead.accepted and ledger.snapshot() == before
    again = ledger.preview(ctx(ledger), cmd(CommandKind.DROP))
    assert again.accepted, "a preview does not consume the command id or the action"
    assert ledger.preview(ctx(ledger, boundary=False), cmd(CommandKind.DROP)).accepted is False


# ── Several sources at once, and restoring state ─────────────────────────────

def test_many_sources_burn_independently_and_carry_their_own_state():
    seeds = [held_torch(f"t{i}", holder="pc" if i < 2 else "ally", remaining=600 * (i + 1)) for i in range(4)]
    ledger = new_ledger(*seeds)
    ledger.advance_to(NOW + 1300)
    states = {s.source_id: (s.state, ledger.remaining_at(s)) for s in ledger.sources()}
    assert states == {"t0": (LightState.EXHAUSTED, 0), "t1": (LightState.EXHAUSTED, 0),
                      "t2": (LightState.LIT, 500), "t3": (LightState.LIT, 1100)}
    assert [s.source_id for s in ledger.lit_sources()] == ["t2", "t3"]
    assert [s.source_id for s in ledger.held_by("pc")] == ["t0", "t1"]


def test_a_snapshot_restores_the_same_ledger_and_refuses_a_different_reference():
    ledger = new_ledger(held_torch("t1"), fuel=(("pc", 2),))
    run(ledger, CommandKind.DROP)
    ledger.advance_to(NOW + 50)
    snap = ledger.snapshot()
    twin = LightLedger.restore(snap, reference())
    assert twin.snapshot() == snap and twin.now == ledger.now and twin.fuel_flasks("pc") == 2
    other = LightingReference(reference().ruleset_code, reference().record_date, reference().origin, reference().gear,
                              reference().light_profiles, reference().vision_profiles, reference().parameters)
    assert LightLedger.restore(snap, other).now == ledger.now                        # identical content is accepted
    object.__setattr__(snap, "reference_identity", "someone-else")
    with pytest.raises(LightingError):
        LightLedger.restore(snap, reference())
    with pytest.raises(LightingError):
        LightLedger.restore("not a snapshot", reference())
