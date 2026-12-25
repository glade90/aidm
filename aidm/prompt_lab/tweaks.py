"""The changes a build can make to a recorded request (AIDM-DES-035.8.1).

Every tweak is a pure function of the recorded request. The ones that change the answer's format also say how to put
the answer back into the application's own format, so base and build are judged by the same validators. Nothing here is
used by the application: adopting a tweak means implementing it on a branch, under the prompt registry's approval rule.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import json
import math

from .cases import Case

EFFORTS = ("none", "low", "medium", "high", "xhigh", "max")
VERBOSITY = ("low", "medium", "high")
# USD per million tokens, published standard rates read on 25 Dec 2026 (developers.openai.com/api/docs/models).
PRICES = {"gpt-6-luna": {"input": 0.10, "cached": 0.01, "write": 0.125, "output": 0.50},
          "gpt-6-sol": {"input": 2.00, "cached": 0.20, "write": 2.50, "output": 10.00}}
MAX_CEILING = 16384
HOST_FILLED = {"provenance": "AGENT", "inherit_round": None, "delay_source": None, "approach": False,
               "target_only": False, "movement": None}


class TweakError(ValueError):
    """The chosen change cannot be made to this request; the message is shown to the operator."""


@dataclass(frozen=True)
class Prepared:
    body: dict
    restore: object            # callable(answer text) -> answer text in the application's format


def _compact(value):
    return json.dumps(value, separators=(",", ":"))


# ---- packet and answer-format changes ------------------------------------------------------------------------------

def drop_constants(packet, schema):
    """Hostile plan: the host fills the order fields that never vary; the model stops writing them."""
    row = schema["properties"]["orders"]["items"]
    for name in HOST_FILLED:
        row["properties"].pop(name)
    row["required"] = [x for x in row["required"] if x not in HOST_FILLED]
    schema["properties"].pop("clarify_actor")
    schema["required"].remove("clarify_actor")

    def restore(answer):
        answer["orders"] = [{**o, **HOST_FILLED} for o in answer["orders"]]
        answer["clarify_actor"] = None
        return answer
    return (packet, "The host fills provenance, inherit_round, delay_source, approach, target_only, movement and "
                    "clarify_actor. Leave them out of your answer.", restore)


def distances(packet, schema):
    """Hostile or allied plan: straight-line feet from each planner to each opponent it can see."""
    for actor in packet["actors"]:
        move = actor.get("movement") or {}
        here = move.get("position_ft")
        if here is not None:
            move["opponent_distance_ft"] = {
                e["actor_id"]: round(math.dist(here, e["position_ft"]), 1)
                for e in move.get("visible_actor_positions") or () if e.get("relationship") == "OPPONENT"}
    return (packet, "movement.opponent_distance_ft is the straight-line distance in feet, centre to centre, from that "
                    "combatant to each opponent it sees. Compare it with allowance_ft; do not recompute it.", None)


def factor_packet(packet, schema):
    """Hostile plan: say once what every combatant repeats. `expand_packet` is the exact inverse."""
    actors = packet["actors"]
    table = {a["actor_id"]: a for a in (packet.get("collective_tactics") or {}).get("actors", ())}
    shared = {k: v for k, v in actors[0].items() if k != "movement" and all(k in a and a[k] == v for a in actors)}
    if len(actors) > 1 and shared:
        packet["same_for_every_actor"] = shared
        for a in actors:
            for k in shared:
                del a[k]
    for a in actors:
        seen = (a.get("movement") or {}).get("visible_actor_positions")
        if seen:
            a["movement"]["visible_actor_positions"] = [_seen_row(e, table) for e in seen]
    return (packet, "same_for_every_actor holds facts true of every entry in actors. Each visible_actor_positions row "
                    "written as a list is [actor_id, observation, apparent_wielded_weapon, sight_basis if any]; that "
                    "actor's position, height and relationship are in collective_tactics.actors.", None)


_SEEN = {"actor_id", "position_ft", "observation", "relationship", "apparent_height_ft", "apparent_wielded_weapon"}


def _seen_row(entry, table):
    known = table.get(entry.get("actor_id"))
    if (known is None or set(entry) - {"sight_basis"} != _SEEN
            or [entry[k] for k in ("position_ft", "relationship", "apparent_height_ft")]
            != [known.get(k) for k in ("position_ft", "relationship", "height_ft")]):
        return entry                                        # anything unusual stays exactly as it was
    return [entry["actor_id"], entry["observation"], entry["apparent_wielded_weapon"],
            *([entry["sight_basis"]] if "sight_basis" in entry else [])]


def expand_packet(packet):
    """Inverse of factor_packet; proves in the tests that nothing was lost."""
    packet = deepcopy(packet)
    shared = packet.pop("same_for_every_actor", {})
    table = {a["actor_id"]: a for a in (packet.get("collective_tactics") or {}).get("actors", ())}
    for a in packet["actors"]:
        a.update(deepcopy(shared))
        rows = (a.get("movement") or {}).get("visible_actor_positions") or []
        for i, r in enumerate(rows):
            if isinstance(r, list):
                known = table[r[0]]
                rows[i] = {"actor_id": r[0], "position_ft": known["position_ft"], "observation": r[1],
                           "relationship": known["relationship"], "apparent_height_ft": known["height_ft"],
                           "apparent_wielded_weapon": r[2], **({"sight_basis": r[3]} if len(r) > 3 else {})}
    return packet


def sparse_rows(packet, schema):
    """Modifier assessment: answer only with rows that say something; the host fills the empty ones."""
    ids = packet["evaluation_ids"]
    schema["properties"].pop("evaluation_ids")
    schema["required"].remove("evaluation_ids")
    rows = schema["properties"]["rows"]
    rows.pop("minItems", None)
    rows["maxItems"] = len(ids)

    def restore(answer):
        given = {r["evaluation_id"]: r for r in answer["rows"]}
        if len(given) != len(answer["rows"]) or set(given) - set(ids):
            raise ValueError("Unknown or repeated evaluation row")
        answer["rows"] = [given.get(i) or {"evaluation_id": i, "status": "OK", "reason": "", "effects": [],
                                           "reassess_on": []} for i in ids]
        return {"evaluation_ids": list(ids), **answer}
    return (packet, "Leave evaluation_ids out of your answer. hit_modifiers and damage_modifiers still have one number "
                    "per subject, in the order of evaluation_ids. In rows include only subjects with an effect, a "
                    "reassess_on entry or status NEEDS_RULING; the host records every other subject as assessed with "
                    "no effect.", restore)


def dedupe_subjects(packet, schema):
    """Modifier assessment: drop each subject's second copy of its baseline and its empty fields."""
    for s in packet["subjects"]:
        state = s.get("state") or {}
        if "baseline" in state and [list(b) for b in state["baseline"]] == [
                [b["operation"], b["amount"], b["source_id"]] for b in s.get("baseline", ())]:
            del state["baseline"]
        for k in [k for k, v in s.items() if v is None or v == [] or v == {}]:
            del s[k]
    return (packet, "A subject field that is absent is empty. state.baseline is listed only where it differs from "
                    "baseline.", None)


STRUCTURAL = {      # applied in this order; the value is (function, prompts it fits)
    "drop_constants": (drop_constants, ("CB-02 hostile",)), "distances": (distances, ("CB-02 hostile", "CB-02 allied")),
    "factor_packet": (factor_packet, ("CB-02 hostile",)), "sparse_rows": (sparse_rows, ("CB-06",)),
    "dedupe_subjects": (dedupe_subjects, ("CB-06",))}


def remove_path(value, parts):
    """Delete one dotted path (`*` = every item). Returns how many values went."""
    head, rest = parts[0], parts[1:]
    keys = (list(value) if isinstance(value, dict) else list(range(len(value))) if isinstance(value, list) else []) \
        if head == "*" else [head] if isinstance(value, dict) and head in value else []
    if rest:
        return sum(remove_path(value[k], rest) for k in keys)
    for k in reversed(keys):
        del value[k]
    return len(keys)


# ---- the request ---------------------------------------------------------------------------------------------------

FIELDS = {"effort", "max_output_tokens", "verbosity", "temperature", "model", "branch_prompt", "instructions",
          "remove_fields", "explicit_cache", *STRUCTURAL}


def clean(tweaks):
    """Validate an untrusted tweak selection and drop the unset ones."""
    if not isinstance(tweaks, dict) or set(tweaks) - FIELDS:
        raise TweakError("Unknown tweak")
    t = {k: v for k, v in tweaks.items() if v is not None and v is not False and v != "" and v != []}   # 0 is a value
    for key, allowed in (("effort", EFFORTS), ("verbosity", VERBOSITY), ("model", tuple(PRICES))):
        if key in t and t[key] not in allowed:
            raise TweakError(f"{key} must be one of: {', '.join(allowed)}")
    if "max_output_tokens" in t and (type(t["max_output_tokens"]) is not int or not 16 <= t["max_output_tokens"] <= MAX_CEILING):
        raise TweakError(f"The output ceiling must be a whole number from 16 to {MAX_CEILING}")
    if "temperature" in t and (type(t["temperature"]) not in (int, float) or not 0 <= t["temperature"] <= 2):
        raise TweakError("Temperature must be a number from 0 to 2")
    if "instructions" in t and (not isinstance(t["instructions"], str) or len(t["instructions"]) > 60000):
        raise TweakError("The prompt text must be text of at most 60,000 characters")
    if "remove_fields" in t and (not isinstance(t["remove_fields"], list) or len(t["remove_fields"]) > 20
                                 or any(not isinstance(p, str) or not p.strip() for p in t["remove_fields"])):
        raise TweakError("Fields to remove must be a list of up to 20 dotted paths")
    for key in ("branch_prompt", "explicit_cache", *STRUCTURAL):
        if key in t and t[key] is not True:
            raise TweakError(f"{key} is a yes/no choice")
    if "branch_prompt" in t and "instructions" in t:
        raise TweakError("Choose either this branch's prompt text or an edited prompt text, not both")
    return t


def prepare(case: Case, tweaks) -> Prepared:
    """The request to send for this case, and how to read its answer. An empty selection sends the recorded bytes."""
    t = clean(tweaks)
    body = deepcopy(case.body)
    restores = []
    notes = []
    shape = [k for k in STRUCTURAL if k in t]
    if shape or "remove_fields" in t:
        packet = case.packet
        if packet is None:
            raise TweakError(f"{case.id}: this request's input is not one JSON packet, so its fields cannot be changed")
        schema = ((body.get("text") or {}).get("format") or {}).get("schema")
        for path in t.get("remove_fields", ()):
            if not remove_path(packet, path.strip().split(".")):
                raise TweakError(f"{case.id}: nothing found at {path.strip()}")
        for key in shape:
            change, prompts = STRUCTURAL[key]
            if case.prompt not in prompts:
                raise TweakError(f"{key} applies only to {' and '.join(prompts)}")
            try:
                packet, note, restore = change(packet, schema)
            except (KeyError, TypeError, ValueError, IndexError) as exc:
                raise TweakError(f"{case.id}: {key} does not fit this request ({type(exc).__name__})") from None
            notes.append(note)
            if restore:
                restores.append(restore)
        body["input"] = _compact(packet)
    if "branch_prompt" in t:
        from aidm.prompt_registry import instructions_for
        try:
            body["instructions"] = instructions_for(case.task)
        except (KeyError, ValueError):
            raise TweakError(f"This checkout has no registered prompt {case.task}") from None
    if "instructions" in t:
        body["instructions"] = t["instructions"]
    if notes:
        body["instructions"] = (body.get("instructions") or "") + "\n\nPACKET FORMAT NOTES\n" + "\n".join("- " + n for n in notes)
    if "model" in t:
        body["model"] = t["model"]
    if "effort" in t:
        body["reasoning"] = {**(body.get("reasoning") or {}), "effort": t["effort"]}
    if "verbosity" in t:
        body["text"] = {**(body.get("text") or {}), "verbosity": t["verbosity"]}
    for key in ("max_output_tokens", "temperature"):
        if key in t:
            body[key] = t[key]
    if "explicit_cache" in t:
        if not isinstance(body["input"], str):
            raise TweakError(f"{case.id}: the cache breakpoint needs a single text input")
        body["input"] = [
            {"role": "developer", "content": [{"type": "input_text", "text": body.pop("instructions", ""),
                                               "prompt_cache_breakpoint": {"mode": "explicit"}}]},
            {"role": "user", "content": [{"type": "input_text", "text": body["input"]}]}]
        body["prompt_cache_options"] = {"mode": "explicit"}

    def restore(text):
        if not restores:
            return text
        answer = json.loads(text)
        for undo in reversed(restores):
            answer = undo(answer)
        return json.dumps(answer, ensure_ascii=False)
    return Prepared(body, restore)


def describe(tweaks):
    """One line of plain words for the results and the spreadsheet row."""
    t, words = clean(tweaks), []
    names = {"effort": "thinking effort {}", "max_output_tokens": "output ceiling {}", "verbosity": "verbosity {}",
             "temperature": "temperature {}", "model": "model {}"}
    words += [text.format(t[k]) for k, text in names.items() if k in t]
    flags = {"branch_prompt": "this branch's prompt text", "instructions": "edited prompt text",
             "drop_constants": "app fills constant order fields", "distances": "distances supplied",
             "factor_packet": "repeated packet content factored", "sparse_rows": "only non-empty modifier rows",
             "dedupe_subjects": "duplicate subject fields removed", "explicit_cache": "cache breakpoint after the prompt"}
    words += [text for k, text in flags.items() if k in t]
    if "remove_fields" in t:
        words.append("removed " + ", ".join(p.strip() for p in t["remove_fields"]))
    return "; ".join(words) or "no change (base against itself)"


def cost_usd(model, usage):
    """What one call cost at the published rates, or None for a model without a listed price."""
    p = PRICES.get(model)
    if p is None:
        return None
    plain = max(usage["input_tokens"] - usage["cached_tokens"] - usage["cache_write_tokens"], 0)
    return (plain * p["input"] + usage["cached_tokens"] * p["cached"] + usage["cache_write_tokens"] * p["write"]
            + usage["output_tokens"] * p["output"]) / 1e6


# The tests of the owner's spreadsheet (25 Dec 2026) that a replay can measure, as starting points.
PRESETS = [
    {"id": "T01", "prompt": "DM-01", "issue": "Runs out of output room; one turn lost", "tweaks": {"max_output_tokens": 1200}, "pick": "all",
     "note": "Judge on usable answers, not time. The retry wording is application code and is not replayed here."},
    {"id": "T02", "prompt": "CB-05", "issue": "Narration runs out of output room", "tweaks": {"max_output_tokens": 500}, "pick": "all",
     "note": "Judge on usable answers, not time."},
    {"id": "T03", "prompt": "CB-05", "issue": "Narration thinks before writing", "tweaks": {"effort": "none"}, "note": "Read the wording side by side."},
    {"id": "T04", "prompt": "DM-01", "issue": "Interpretation thinks at medium effort", "tweaks": {"effort": "low"}, "note": "Watch the same-decision count."},
    {"id": "T05", "prompt": "CB-01", "issue": "Player-side plan thinks at medium effort", "tweaks": {"effort": "low"}, "note": "Watch the same-decision count."},
    {"id": "T06", "prompt": "CB-02 hostile", "issue": "Answer repeats constant fields", "tweaks": {"drop_constants": True}, "note": ""},
    {"id": "T07", "prompt": "CB-02 hostile", "issue": "Long thinking in movement rounds", "tweaks": {"effort": "low"}, "note": "Read the reasons side by side."},
    {"id": "T08", "prompt": "CB-02 hostile", "issue": "Model works out distances itself", "tweaks": {"distances": True}, "note": "A hypothesis: compare thinking tokens."},
    {"id": "T09", "prompt": "CB-02 hostile", "issue": "Packet repeats itself", "tweaks": {"factor_packet": True}, "note": ""},
    {"id": "T10", "prompt": "CB-06", "issue": "Most answer rows say nothing", "tweaks": {"sparse_rows": True}, "note": "Rules accuracy: BON to review."},
    {"id": "T11", "prompt": "CB-06", "issue": "Baseline sent twice, empty fields sent", "tweaks": {"dedupe_subjects": True}, "note": "Cost only."},
    {"id": "T12", "prompt": "DM-01", "issue": "Static lighting note sent every call", "tweaks": {"remove_fields": ["facts.lighting.note"]},
     "note": "Cost only. Edit the field list to try others."},
    {"id": "T13", "prompt": "CB-02 hostile", "issue": "Cache writes that are never read", "tweaks": {"explicit_cache": True},
     "note": "Cost only: compare the first pass. Works on any prompt."}]
