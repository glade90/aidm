"""AIDM-DES-001.4.2 — a model's quotation is found in the rule text in spite of a slip, and never against its meaning."""
import json

import pytest

from aidm.combat.effect_rules import parse
from aidm.combat.quotation import locate
from aidm.evaluation.spells import VOCABULARY, state_text

SLEEPER = "The sleeper can do nothing at all and sees nothing. The sleeper wakes as soon as a blow lands on it."
LIMIT = ("Hit Dice decide: a living creature of 4+1 Hit Dice or less can be affected, and one with more cannot. "
         "Undead and magical or fantastic creatures are not affected, whatever their Hit Dice.")
STEEL = "An enchanted creature is one that only magical weapons can hurt."
RULING = "Owner's ruling: the spell lasts 1 turn, not the printed time."
TEXTS = (SLEEPER, LIMIT, STEEL, RULING)


@pytest.mark.parametrize("said, real", [
    ("The sleeper wakes as soon as a blow lands on it.", "The sleeper wakes as soon as a blow lands on it."),
    # the replies that were refused in the live check of 30 December 2026
    ("A living creature of 4+1 Hit Dice or less can be affected", "a living creature of 4+1 Hit Dice or less can be affected"),
    ("A creature that only magical weapons can hurt.", "creature is one that only magical weapons can hurt."),
    ("Owner's ruling: the spell lasts 1 turn.", "Owner's ruling: the spell lasts 1 turn"),
    ("The sleeper sees nothing.", "The sleeper can do nothing at all and sees nothing."),
    ("Owner’s ruling:  the spell lasts 1 turn", "Owner's ruling: the spell lasts 1 turn"),
    ("undead and magical and fantastic creatures are not affected", "Undead and magical or fantastic creatures are not affected"),
])
def test_a_slip_in_copying_is_mended_and_the_texts_own_words_are_kept(said, real):
    assert locate(said, TEXTS) == real and any(real in t for t in TEXTS)


@pytest.mark.parametrize("said", [
    "a living creature of 5+1 Hit Dice or less can be affected",            # another number
    "the spell lasts 2 turns", "the spell lasts turn",
    "Undead and magical or fantastic creatures are affected",               # the text says the opposite
    "Undead creatures are affected", "The sleeper can see.", "a creature that magical weapons can hurt",
    "The sleeper sees nothing and wakes as soon as a blow lands",           # two sentences made into one rule
    "The sleeper dreams of a blow", "weapons magical only hurt can", "", "  "])
def test_words_that_the_text_does_not_say_are_never_found(said):
    assert locate(said, TEXTS) is None


def test_the_closest_and_shortest_place_is_taken():
    texts = ("The light shines and later the big lamp burns out.", "The lamp burns bright.")
    assert locate("the lamp burns out", texts) == "lamp burns out"
    assert locate("THE LAMP BURNS BRIGHT.", texts) == "The lamp burns bright."


def _effect_reply(name, *rules):
    empty = dict(role="SUBJECT", action=None, roll=None, amount=None, event=None, outcome=None, outcome_passage=None, requires=[])
    subject = state_text(name)
    raw = {"effects": [dict(effect_id=subject.effect_id, status="OK", reason="", reassess_on=[], rules=[{**empty, **r} for r in rules])]}
    good, bad = parse(json.dumps(raw), (subject,), VOCABULARY)
    return good.get(subject.effect_id, ((), ()))[0], bad


def test_the_rules_of_a_lasting_effect_are_found_in_the_same_way():
    rules, bad = _effect_reply("asleep", dict(kind="PREVENT", action="OBSERVE", passage="The sleeper sees nothing."))
    assert not bad and rules[0].passage == "The sleeper can do nothing at all and sees nothing."
    strike, attacks = "enchanted creatures cannot strike the protected caster hand to hand", "If the protected caster attacks anything"
    rules, bad = _effect_reply("protected",
        dict(kind="PREVENT", role="AGAINST_SUBJECT", action="ATTACK_MELEE", passage="Enchanted creatures cannot strike the protected caster hand to hand.",
             requires=[dict(fact="OTHER.ENCHANTED", value=True)]),
        dict(kind="WHEN", event="ATTACKS", outcome="SUSPEND_PASSAGE", outcome_passage=strike + ".", passage=attacks))
    assert not bad and rules[1].outcome_passage == rules[0].passage               # the same rule stops, whatever the capital letter
    _, bad = _effect_reply("asleep", dict(kind="PREVENT", action="OBSERVE", passage="The sleeper sees everything."))
    assert "quote its passage exactly" in str(bad)
