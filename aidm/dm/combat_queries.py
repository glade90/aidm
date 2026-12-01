"""DES-015.5 bounded DM information routing, never combat intent parsing.

The DM owns classification. Unknown/mixed questions fail closed as queries,
not attacks. The trusted combat reader supplies only current player-safe facts.
"""
from __future__ import annotations

import re

_STATUS = re.compile(r"(?:is|was)\s+(?:the\s+)?(.+?)\s+(dead|down|defeated|alive|still\s+alive|injured|hurt)", re.I)
_HP = (
    re.compile(r"how many (?:hit points|hp) (?:does|has) (.+?) (?:have|got|left|remaining)(?: left| remaining)?", re.I),
    re.compile(r"(?:what (?:is|are)|how much is) (.+?)(?:'s|’s) (?:hp|health|hit points)", re.I),
    re.compile(r"how (?:hurt|injured) is (.+)", re.I),
    re.compile(r"how many (?:hit points|hp) (?:do i|have i) (?:have|got|left|remaining)(?: left| remaining)?", re.I),
)
_WEAPON = (
    re.compile(r"what (?:weapon|weapons) (?:is|are) (.+?) (?:currently )?(?:wielding|holding|using|carrying)", re.I),
    re.compile(r"what (?:weapon|weapons) (?:does|has) (.+?) (?:have|got)(?: equipped| in hand)?", re.I),
    re.compile(r"what (?:is|are) (.+?)(?:'s|’s) (?:current |equipped )?weapon", re.I),
    re.compile(r"what (?:weapon|weapons) am i (?:currently )?(?:wielding|holding|using|carrying)", re.I),
    re.compile(r"what (?:weapon|weapons) do i have(?: equipped| in hand)?", re.I),
)
_ENEMIES = re.compile(r"(?:how many|which|what) (?:visible )?(?:enemies|opponents|foes|monsters|orcs)(?: (?:are )?(?:left|remaining|still (?:alive|standing|in the fight)|remain))|(?:how many|which|what) (?:visible )?(?:enemies|opponents|foes|monsters) (?:can (?:i|we) see|are there)|(?:who|what) is still (?:standing|in the fight)", re.I)
_QUESTION_START = re.compile(r"^(?:is|was|are|were|am|what|which|who|where|when|why|how|can|could|would|should|do|does|did|has|have|tell me|show me)\b", re.I)


def classify_question(text: object) -> dict[str, str] | None:
    """Return a small read-only query descriptor, or None for ordinary action.

    No LLM is required for this bounded slice. Unrecognised interrogatives,
    requests for information and compound questions cannot fall into the
    specialist's action parser.
    """
    if not isinstance(text, str) or not text.strip():
        return None
    clean = text.strip()
    if "?" in clean[:-1] or "\n" in clean or ";" in clean:
        if "?" in clean or _QUESTION_START.match(clean):
            return {"type": "UNKNOWN"}
        return None
    q = " ".join(clean.rstrip("?.").split())
    match = _STATUS.fullmatch(q)
    if match:
        return {"type": "STATUS", "subject": match[1], "predicate": match[2].lower()}
    for kind, patterns in (("HP", _HP), ("WEAPON", _WEAPON)):
        for pattern in patterns:
            match = pattern.fullmatch(q)
            if match:
                return {"type": kind, "subject": match[1] if match.lastindex else "i"}
    if _ENEMIES.fullmatch(q):
        return {"type": "ENEMIES"}
    if "?" in clean or _QUESTION_START.match(q):
        return {"type": "UNKNOWN"}
    return None


def answer_question(query: object, *, actors: tuple[dict, ...], party_side: str,
                    pending_actor: str) -> str:
    """No private engine state, source text, model or dice at this boundary."""
    unavailable = "I cannot confirm that from what you currently know."
    if not isinstance(query, dict) and not hasattr(query, "get"):
        return unavailable
    kind = query.get("type")
    if kind == "ENEMIES":
        foes = [a["name"] for a in actors if a["side_id"] != party_side
                and not a.get("defeated") and not a.get("withdrawn")]
        if not foes:
            return "No visible opponents remain in the fight."
        noun = 'opponent remains' if len(foes) == 1 else 'opponents remain'
        return f"{len(foes)} visible {noun} in the fight: {', '.join(foes)}."
    if kind not in ("STATUS", "HP", "WEAPON"):
        return unavailable + " Please ask about party health, visible opponents or a known weapon."
    subject = query.get("subject")
    if not isinstance(subject, str):
        return unavailable
    key = subject.strip().casefold()
    if key in ("i", "me", "my character"):
        key = pending_actor.casefold()
    matches = [a for a in actors if key in (a["actor_id"].casefold(), a["name"].casefold())]
    # Preserve stable numbered aliases (orc-01 / Orc 1) without inferring
    # undiscovered targets or using roster positions.
    if not matches:
        m = re.fullmatch(r"(.+?)[ -]?0*([0-9]+)", key)
        if m:
            matches = [a for a in actors if any(
                re.fullmatch(r"(.+?)[ -]?0*([0-9]+)", alias.casefold())
                and re.fullmatch(r"(.+?)[ -]?0*([0-9]+)", alias.casefold()).groups()==m.groups()
                for alias in (a["name"],a["actor_id"]))]
    if len(matches) != 1:
        return unavailable
    actor = matches[0]
    own = actor["side_id"] == party_side
    name = actor["name"]
    if kind == "HP":
        if not own:
            return unavailable
        return f"{name} has {actor['hp_current']}/{actor['hp_max']} HP."
    if kind == "WEAPON":
        weapon = actor.get("wielded_weapon") if own else None
        return f"{name} is wielding {weapon}." if weapon else "I cannot confirm the currently wielded weapon."
    if own:
        hp = actor["hp_current"]
        if "DEAD" in actor.get("conditions", ()):
            return f"{name} is dead."
        if hp == 0:
            return f"{name} is down and out of the fight (0/{actor['hp_max']} HP); death is not confirmed."
        return f"{name} is alive with {hp}/{actor['hp_max']} HP."
    if actor.get("withdrawn"):
        return f"{name} has withdrawn from the fight."
    if actor.get("defeated"):
        return f"{name} is down and out of the fight."
    return f"{name} is still in the fight."
