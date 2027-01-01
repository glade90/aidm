"""AIDM-DES-001.4.2 — every roll of a combat written out: the dice, each modifier with its source, the result, what it needed.

Purpose: One place that turns the numbers of a journal event into lines for the combat journal: attacks, damage, saving throws
         of any origin, and the dice of a spell. What the players may read and what only the referee may are kept apart here.
Usage:   for_players, for_referee = lines(event, names, party)       # names: id -> display name; party: the players' side
Change Log: 2027-01-01 COSTA — first version (the journal left out what an active effect adds or takes away).

It calculates and decides nothing: every number was recorded when the dice fell, so a line can be written at any later time.
If the recorded modifiers ever do not explain the recorded result, the line says so and never shows a wrong sum.

What the players do not get: what an opponent needed to roll or to be hit, his armour class and his saving throws, a source that
they were not told of, and everything about somebody they cannot see. Of their own characters they get everything except how well
an opponent fights.
"""
from __future__ import annotations

from collections.abc import Mapping, Set
from textwrap import shorten

# The categories of aidm.saving_throws.SaveCategory as the rulebook prints them.
SAVES = {"DEATH_RAY_POISON": "Death Ray or Poison", "MAGIC_WANDS": "Magic Wands",
         "PARALYSIS_TURN_TO_STONE": "Turn to Stone or Paralysis", "DRAGON_BREATH": "Dragon Breath",
         "RODS_STAVES_SPELLS": "Rods, Staves, or Spells"}
# How an event that an effect answers to is told of the combatant who bears it.
HAPPENED = {"ATTACKS": "attacks", "IS_ATTACKED": "is attacked", "IS_HIT": "is hit", "IS_DAMAGED": "is hurt", "MOVES": "moves",
            "CASTS": "casts a spell", "FALLS": "falls"}
LEFT_OUT = {"CANNOT_BE_AFFECTED": "cannot be affected", "ALREADY_IN_EFFECT": "already under it",
            "NOT_ENOUGH_HIT_DICE_LEFT": "not enough Hit Dice left"}


# ---- what is recorded --------------------------------------------------------------------------------------------------------
def modifier(amount: int, source: str, *, known: bool = True) -> dict:
    """One thing that changes a roll. `known`: the players know where it comes from."""
    return {"amount": amount, "source": source, "known": known}


def saving_throw(receipt, *, granted_by: str | None = None) -> dict | None:
    """The complete record of one saving throw, whatever it was made against. `granted_by`: the protection that allows it."""
    if receipt is None:
        return None
    asked = receipt.request
    return {"actor_id": asked.actor_id, "category": asked.category.value, "profile": asked.save_profile_ref,
            "needed": receipt.threshold.target, "face": receipt.raw_roll.face,
            "modifiers": [modifier(m.amount, m.reason) | {"source_id": m.source_id} for m in asked.modifiers],
            "total": receipt.modified_total, "success": receipt.success, "rule_ref": asked.source_rule_ref,
            "granted_by": granted_by}


# ---- in words ----------------------------------------------------------------------------------------------------------------
def dice(number: int, sides: int) -> str:
    return f"{number if number > 1 else ''}d{sides}"


def equation(dice: str, faces, modifiers, total: int, *, everything: bool = True) -> str:
    """'d20 19 − 1 (name of the effect) = 18'. Without `everything` a source the players do not know is left out."""
    text, rest = f"{dice} {' + '.join(map(str, faces))}", total - sum(faces)
    for m in modifiers:
        text += f" {'−' if m['amount'] < 0 else '+'} {abs(m['amount'])}"
        text += f" ({m['source']})" if everything or m["known"] else ""
        rest -= m["amount"]
    if total == 0 < rest:
        return f"{text} = −{rest}, counts as 0"                     # damage never goes below nothing
    if rest:
        text += f" {'−' if rest < 0 else '+'} {abs(rest)} (source not recorded)"
    return f"{text} = {total}" if modifiers or rest or len(faces) > 1 else text


def saving_throw_line(row: Mapping, name: str) -> str:
    against = SAVES[row["category"]] + (f", granted by {row['granted_by']}" if row["granted_by"] else "")
    return (f"{name}'s saving throw against {against}: {equation('d20', [row['face']], row['modifiers'], row['total'])}, "
            f"needs {row['needed']}: {'succeeds' if row['success'] else 'fails'}")


def _armour(ac: Mapping, *, everything: bool) -> str:
    source = ac["source"] if everything or ac["known"] else None
    normally = f"normally {ac['normal']}" if everything and ac["value"] != ac["normal"] else None
    why = "; ".join(filter(None, (source, normally)))
    return f"armour class {ac['value']}" + (f" ({why})" if why else "")


def armour_now(changed) -> str:
    """'4 against hand-to-hand attacks, 2 against missiles (the effect's name)', from CombatEngine.armour_class_in_effect."""
    given: dict[str, list[str]] = {}
    for c in changed:
        given.setdefault(c["source"], []).append(f"{c['value']} against {c['against']}")
    return "; ".join(f"{', '.join(values)} ({source})" for source, values in given.items())


def _listed(ids, names) -> str:
    return ", ".join(names[i] for i in ids) or "nobody"


def _attack(d, names, party):
    c, target = d["calculation"], d["target_id"]
    hit = equation("d20", [d["hit_roll"]["face"]], c["to_hit"], d["modified_hit"], everything=False)
    players = [hit + (f" against {_armour(c['armour_class'], everything=False)}" if target in party else "")]
    referee = [f"needs {d['needed_hit']} against {_armour(c['armour_class'], everything=True)}: {'hits' if d['hit'] else 'misses'}"]
    if d["damage_roll"]:
        players.append("damage " + equation(dice(1, d["damage_roll"]["sides"]), [d["damage_roll"]["face"]], c["damage"], d["damage"],
                                            everything=False))
    referee += [f"{'−' if m['amount'] < 0 else '+'}{abs(m['amount'])} comes from: {m['source']}"
                for m in (*c["to_hit"], *(c["damage"] if d["damage_roll"] else ())) if not m["known"]]
    if "killing_blow" in d:
        referee.append(f"kills outright: “{d['killing_blow']['passage']}”")
    return players, referee


def _dice_of_spell(d, names, party):
    referee = [f"uses up {d['spent']}; still prepared: {', '.join(d['still_prepared']) or 'none'}"] if d["spent"] else []
    if d["hit_dice_rolls"]:
        rolls = d["hit_dice_rolls"]
        referee.append("Hit Dice of creatures: " + equation(dice(len(rolls), rolls[0]["sides"]), [r["face"] for r in rolls], (),
                                                            d["hit_dice_total"]))
    if d["area_radius_ft"]:
        referee.append(f"affects {_listed(d['affected'], names)}; in the area and not affected: "
                       + (", ".join(f"{names[i]} ({LEFT_OUT[why]})" for i, why in d["not_affected"]) or "nobody"))
    for x in d["lasting"]:
        if x["lasts"]:
            rolled = (equation(dice(len(x["rolls"]), x["rolls"][0]["sides"]), [r["face"] for r in x["rolls"]], (), x["lasts"][0])
                      if x["rolls"] else str(x["lasts"][0]))
            referee.append(f"{in_words(x['state'])} lasts {rolled} {x['lasts'][1].lower()}{'' if x['lasts'][0] == 1 else 's'}")
    return [], referee


def _result_of_spell(d, names, party):
    who, throws, told = names[d["target_id"]], [], []
    if "private_why" in d:
        told.append(f"cannot be affected, so no saving throw: {d['private_why']}")
    throws += [saving_throw_line(row, who) for row in (d["saving_throw"], *d["protection_saves"]) if row]
    damage = ["damage " + equation(dice(len(faces), sides), faces, [modifier(plus, d["spell_name"])] if plus else (),
                                   max(0, sum(faces) + plus)) for sides, faces, plus in d["damage_throws"]]
    told.append("result: " + (", ".join(filter(None, (", ".join(map(in_words, d["states"])),
                                                     f"{d['damage']} damage" if d["damage"] else ""))) or "no effect")
                + ("" if throws or "private_why" in d else " (no saving throw is made)"))
    return (throws + damage, told) if d["target_id"] in party else (damage, throws + told)


def _single_save(d, names, party):
    row = d["saving_throw"]
    line, after = saving_throw_line(row, names[row["actor_id"]]), [d["about"]] if d.get("about") else []
    return ([line], after) if row["actor_id"] in party else ([], [line, *after])


def _lost_attack(d, names, party):
    wanted, why = d.get("private_target_preference"), d.get("private_unavailable_reason")
    referee = [f"meant to attack {names[wanted]}: {in_words(why).lower()}"] if wanted in names and why else []
    return [], referee + [f"{x['name']} protects {names[x['target_id']]}: “{x['passage']}”" for x in d.get("private_held_off", ())]


def _effect(d, names, party):
    """What the players are not told: who or what it is on when they cannot see it, and which rule ended it."""
    referee, reason = [], d["reason"]
    if not d["player_visible"]:
        referee.append(f"{in_words(d['label'])} on {names.get(d['subject_id'], 'a place or a thing')}")
    if reason != "APPLIED":
        why = "its time has run out" if reason == "DEADLINE" else f"the bearer {HAPPENED.get(reason, in_words(reason).lower())}"
        referee.append(why + (f": “{d['because']}”" if d["because"] else ""))
    return [], referee


_LINES = {"MELEE_RESOLVED": _attack, "MISSILE_RESOLVED": _attack, "SPELL_CAST": _dice_of_spell, "SPELL_RELEASED": _dice_of_spell,
          "SPELL_RESOLVED": _result_of_spell, "SPELL_SAVE_REPEATED": _single_save, "SAVING_THROW": _single_save,
          "NO_LEGAL_MELEE_TARGET": _lost_attack, "NO_LEGAL_MISSILE_TARGET": _lost_attack, "ACTION_HELD": _lost_attack,
          "EFFECT_APPLIED": _effect, "EFFECT_ENDED": _effect, "EFFECT_EXPIRED": _effect, "EFFECT_PASSAGE_SUSPENDED": _effect}


def in_words(label: str) -> str:
    """'PROTECTED FROM EVIL' -> 'Protected from evil'."""
    return label.replace("_", " ").replace("-", " ").capitalize()


def lines(event, names: Mapping[str, str], party: Set[str]) -> tuple[list[str], list[str]]:
    """(what the players may read, what only the referee may) about one event. Two empty lists when it holds no numbers."""
    write = _LINES.get(event.kind)
    if write is None:
        return [], []
    return tuple([shorten(x, 2000, placeholder=" …") for x in found[:64]] for found in write(event.details, names, party))
