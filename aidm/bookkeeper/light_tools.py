"""AIDM-DES-018.2.3 — Typed lighting tools: the one interface through which a language model may PROPOSE handling light.

Purpose: A player speaks natural language and an autonomous NPC plans; neither may change light state. A model proposes a
         typed light command; Python validates it (a known tool, exact arguments, an actor this caller may direct,
         words the player really said) and executes it through the Bookkeeper, which applies the current game mode's
         permission, action cost, hands and fuel rules. The model is handed back an explicit typed receipt.
         The same tools serve combat, encounters and exploration; only the host differs.
Usage:   toolbox = LightToolbox(engine, role=ToolRole.PLAYER, actors=("exp-0",), namespace="declare-12")
         toolbox.read("exp-0")                                              # get_lighting: facts, equipment, legal menu
         receipt = toolbox.call("extinguish_light", {"actor_id": "exp-0", "source_id": "lantern"})
         report = toolbox.run(parse_proposals(model_json), text=player_words)   # grounded, in order, fail closed
         tool_specs()                       # native function-calling definitions (strict JSON schema)
         light_commands_schema()            # the same commands as a field of a structured model response
         npc_light_commands_schema()        # the autonomous-combatant form: one actor's own commands, with a reason
         parse_npc_proposals(model_list)    # strictly parsed into LightProposal (the reason is carried as the quote)
         BookkeeperLightHost(bookkeeper)    # a host for exploration and encounters (no combat engine)
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 integration: new.
            2026-12-24 COSTA — AIDM-DES-018.2.3 final corrections, item 4: autonomous-combatant schema and parser.

Rules this module enforces and does not decide
  * The model proposes; it never executes. Every proposal becomes a LightCommand that the host's Bookkeeper accepts or
    refuses with its own code. Nothing here knows a light rule (hands, reach, fuel, mode): a refusal changes nothing.
  * The only things a proposal can do are the six light commands. Equipment is never changed: when hands are full the
    Bookkeeper refuses (HANDS_FULL) and the weapon stays where it is. There is no tool that wields, drops or stows a
    weapon, so a model cannot do it by accident.
  * An NPC may direct only ITSELF. A player may direct only the actors the host lists for that player.
  * A proposal carries the words it comes from; run(text=...) refuses any proposal whose words the player did not say.
  * The first refusal stops a run: nothing after it is attempted, and what already happened is reported as it was.
  * Results are explicit receipts. `refresh` is true exactly when the authoritative light state changed, which is
    when Geometry and the GeoGraph must be redrawn.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType
from typing import Any, Protocol

from aidm.illumination.ledger import CommandKind, LightCommand

from .service import Bookkeeper, LightFacts, LightReceipt

__all__ = ["BookkeeperLightHost", "LightHost", "LightProposal", "LightToolbox", "LightToolError", "MAX_NPC_PROPOSALS",
           "MAX_PROPOSALS", "READ_TOOL", "RunReport", "ToolReceipt", "ToolRole", "WRITE_TOOLS", "light_commands_schema",
           "npc_light_commands_schema", "parse_npc_proposals", "parse_proposals", "tool_specs"]

READ_TOOL = "get_lighting"
WRITE_TOOLS: Mapping[str, CommandKind] = MappingProxyType({
    "ignite_light": CommandKind.IGNITE, "extinguish_light": CommandKind.EXTINGUISH, "drop_light": CommandKind.DROP,
    "pick_up_light": CommandKind.PICK_UP, "hand_over_light": CommandKind.TRANSFER, "refuel_lantern": CommandKind.REFUEL})
_TOOL_OF = MappingProxyType({kind.value: name for name, kind in WRITE_TOOLS.items()})
MAX_PROPOSALS = 8
MAX_NPC_PROPOSALS = 16          # one per autonomous combatant in a planned group; Python allows each actor one a round
_MAX_ID, _MAX_QUOTE, _MAX_REASON = 80, 400, 240
_NAMESPACE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,59}")
_CONTEXT_KEYS = ("mode", "own_vision", "hands", "carried_lights", "light_action_used_this_round", "legal_light_actions",
                 "equipment")


class LightToolError(ValueError):
    """A malformed proposal or toolbox misuse. Carries a stable code and never echoes model or player text."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class ToolRole(str, Enum):
    PLAYER = "PLAYER"      # the person at the table, directing the characters the host lists
    NPC = "NPC"            # an autonomous character acting for itself only


# ── What a model may be asked to produce ──────────────────────────────────────

@dataclass(frozen=True, slots=True)
class LightProposal:
    """One proposed light command with the player's words it is based on. A proposal authorises nothing by itself."""
    command: str                    # a CommandKind value
    actor_id: str
    source_id: str
    to_actor_id: str | None
    quote: str

    @property
    def tool(self) -> str:
        return _TOOL_OF[self.command]


def _ident(value: object) -> bool:
    return isinstance(value, str) and 0 < len(value) <= _MAX_ID


def parse_proposals(raw: object) -> tuple[LightProposal, ...]:
    """Strictly parse the `light_commands` array of a structured model response. Raises LightToolError."""
    if not isinstance(raw, list) or len(raw) > MAX_PROPOSALS:
        raise LightToolError("INVALID_LIGHT_COMMANDS")
    fields = set(LightProposal.__dataclass_fields__)
    parsed, seen = [], set()
    for row in raw:
        if not isinstance(row, dict) or set(row) != fields:
            raise LightToolError("INVALID_LIGHT_COMMAND")
        command, to_actor = row["command"], row["to_actor_id"]
        if (command not in _TOOL_OF or not _ident(row["actor_id"]) or not _ident(row["source_id"])
                or (to_actor is not None and not _ident(to_actor))
                or (command == CommandKind.TRANSFER.value) != (to_actor is not None)
                or not isinstance(row["quote"], str) or not row["quote"].strip() or len(row["quote"]) > _MAX_QUOTE):
            raise LightToolError("INVALID_LIGHT_COMMAND")
        key = (command, row["actor_id"], row["source_id"], to_actor)
        if key in seen:
            raise LightToolError("DUPLICATE_LIGHT_COMMAND")
        seen.add(key)
        parsed.append(LightProposal(command, row["actor_id"], row["source_id"], to_actor, row["quote"]))
    return tuple(parsed)


def light_commands_schema() -> dict[str, Any]:
    """JSON-schema fragment for a structured response that may carry light commands (a fresh copy every call)."""
    return {
        "type": "array", "maxItems": MAX_PROPOSALS,
        "description": (
            "Light handling the player explicitly asked for in their own words: lighting, putting out, putting down, "
            "picking up, handing over a light, or refilling a lantern. One entry per request, quoting the player's "
            "words exactly. Use ONLY actor ids, source ids and commands offered in facts.lighting. Empty when the "
            "player asked for no such thing. Never propose weapon or equipment changes."),
        "items": {
            "type": "object", "additionalProperties": False,
            "required": ["actor_id", "command", "source_id", "to_actor_id", "quote"],
            "properties": {
                "actor_id": {"type": "string"},
                "command": {"type": "string", "enum": [kind.value for kind in WRITE_TOOLS.values()]},
                "source_id": {"type": "string"},
                "to_actor_id": {"type": ["string", "null"],
                                "description": "The receiving character for TRANSFER; null for every other command."},
                "quote": {"type": "string"}}}}


def parse_npc_proposals(raw: object) -> tuple[LightProposal, ...]:
    """Strictly parse the `light_commands` list of an AUTONOMOUS combatant's plan. Raises LightToolError.

    Same commands, same typed checks as a player's, with one difference that is only about words: an NPC quotes no
    player, so its entry carries a short tactical `reason` (kept as the proposal's quote, for the trace). Whether the
    actor may do it, what it costs and whether the rules allow it is decided later, by Python, never here.
    """
    if not isinstance(raw, list) or len(raw) > MAX_NPC_PROPOSALS:
        raise LightToolError("INVALID_LIGHT_COMMANDS")
    fields = {"command", "actor_id", "source_id", "to_actor_id", "reason"}
    parsed, seen = [], set()
    for row in raw:
        if not isinstance(row, dict) or set(row) != fields:
            raise LightToolError("INVALID_LIGHT_COMMAND")
        command, to_actor, reason = row["command"], row["to_actor_id"], row["reason"]
        if (command not in _TOOL_OF or not _ident(row["actor_id"]) or not _ident(row["source_id"])
                or (to_actor is not None and not _ident(to_actor))
                or (command == CommandKind.TRANSFER.value) != (to_actor is not None)
                or not isinstance(reason, str) or not reason.strip() or len(reason) > _MAX_REASON):
            raise LightToolError("INVALID_LIGHT_COMMAND")
        key = (command, row["actor_id"], row["source_id"], to_actor)
        if key in seen:
            raise LightToolError("DUPLICATE_LIGHT_COMMAND")
        seen.add(key)
        parsed.append(LightProposal(command, row["actor_id"], row["source_id"], to_actor, reason.strip()))
    return tuple(parsed)


def npc_light_commands_schema() -> dict[str, Any]:
    """JSON-schema fragment for an autonomous combatant's plan: the light handling its actors choose for themselves."""
    return {
        "type": "array", "maxItems": MAX_NPC_PROPOSALS,
        "description": (
            "Light handling an actor in this plan chooses for ITSELF this round: lighting, putting out, putting down, "
            "picking up, handing a light to an ally, or refilling a lantern. Use ONLY the actor ids, source ids, ally ids "
            "and commands offered in that actor's own lighting.legal_light_actions. At most one entry per actor. Empty "
            "unless an actor has a real tactical reason; most rounds need none. Never propose weapon or equipment "
            "changes. See npc_light_contract."),
        "items": {
            "type": "object", "additionalProperties": False,
            "required": ["actor_id", "command", "source_id", "to_actor_id", "reason"],
            "properties": {
                "actor_id": {"type": "string"},
                "command": {"type": "string", "enum": [kind.value for kind in WRITE_TOOLS.values()]},
                "source_id": {"type": "string"},
                "to_actor_id": {"type": ["string", "null"],
                                "description": "The receiving ally for TRANSFER; null for every other command."},
                "reason": {"type": "string",
                           "description": "One short sentence of battlefield rationale citing facts in this packet."}}}}


def tool_specs() -> list[dict[str, Any]]:
    """Native function-calling definitions (strict). One read tool and one write tool per light command."""
    def spec(name: str, description: str, *fields: str) -> dict[str, Any]:
        return {"type": "function", "name": name, "strict": True, "description": description,
                "parameters": {"type": "object", "additionalProperties": False, "required": list(fields),
                               "properties": {f: {"type": "string"} for f in fields}}}
    return [
        spec(READ_TOOL, "Read-only. Lighting and equipment facts for one character you may direct: carried lights, "
                        "hands, the legal light actions right now.", "actor_id"),
        spec("ignite_light", "Light a light source the character holds or can reach (needs a free hand).",
             "actor_id", "source_id"),
        spec("extinguish_light", "Put out a burning light source the character holds or can reach. Its remaining burn "
                                 "time is kept.", "actor_id", "source_id"),
        spec("drop_light", "Put a carried light down where the character stands. It keeps burning if lit.",
             "actor_id", "source_id"),
        spec("pick_up_light", "Pick up a light source lying within reach (needs a free hand).", "actor_id", "source_id"),
        spec("hand_over_light", "Hand a carried light to an ally within reach (the ally needs a free hand).",
             "actor_id", "source_id", "to_actor_id"),
        spec("refuel_lantern", "Refill a lantern with one flask of oil from the character's own stock.",
             "actor_id", "source_id"),
    ]


# ── Receipts ───────────────────────────────────────────────────────────────────

@dataclass(frozen=True, slots=True)
class ToolReceipt:
    """The explicit typed result of one tool call: what the model is told, and what the host refreshes from."""
    tool: str
    accepted: bool
    code: str
    message: str
    actor_id: str | None = None
    source_id: str | None = None
    to_actor_id: str | None = None
    command_id: str | None = None
    consumed_action: bool = False
    changed: bool = False
    preview: bool = False
    replayed: bool = False
    mode: str | None = None
    clock_seconds: int | None = None
    time_cost_seconds: int = 0
    detail: Mapping[str, Any] = field(default_factory=dict)

    @property
    def refresh(self) -> bool:
        """Geometry and the GeoGraph must be redrawn: the authoritative light state changed."""
        return self.changed

    def as_dict(self) -> dict[str, Any]:
        return {"tool": self.tool, "accepted": self.accepted, "code": self.code, "message": self.message,
                "actor_id": self.actor_id, "source_id": self.source_id, "to_actor_id": self.to_actor_id,
                "consumed_action": self.consumed_action, "state_changed": self.changed, "refresh": self.refresh,
                "preview": self.preview, "replayed": self.replayed, "mode": self.mode,
                "clock_seconds": self.clock_seconds, "time_cost_seconds": self.time_cost_seconds,
                "detail": dict(self.detail)}


@dataclass(frozen=True, slots=True)
class RunReport:
    """What a run did, in order. `completed` is true only when every proposal was accepted."""
    receipts: tuple[ToolReceipt, ...]
    completed: bool

    @property
    def changed(self) -> bool:
        return any(r.changed for r in self.receipts)

    @property
    def refusal(self) -> ToolReceipt | None:
        return next((r for r in self.receipts if not r.accepted), None)


# ── Hosts ──────────────────────────────────────────────────────────────────────

class LightHost(Protocol):
    """What a toolbox needs from the host. The combat engine implements this; BookkeeperLightHost covers the rest."""

    def light_command(self, command: LightCommand) -> LightReceipt: ...

    def preview_light_command(self, command: LightCommand) -> LightReceipt: ...

    def lighting_actor_context(self, actor_id: str) -> Mapping[str, Any]: ...


class BookkeeperLightHost:
    """A LightHost for exploration and encounters: the Bookkeeper plus the world facts of the moment."""

    def __init__(self, bookkeeper: Bookkeeper, facts=None) -> None:
        if not isinstance(bookkeeper, Bookkeeper) or (facts is not None and not callable(facts)):
            raise LightToolError("INVALID_HOST")
        self._bookkeeper, self._facts = bookkeeper, facts

    def _world(self) -> LightFacts | None:
        return None if self._facts is None else self._facts()

    def light_command(self, command: LightCommand) -> LightReceipt:
        return self._bookkeeper.light(command, self._world())

    def preview_light_command(self, command: LightCommand) -> LightReceipt:
        return self._bookkeeper.preview_light(command, self._world())

    def lighting_actor_context(self, actor_id: str) -> Mapping[str, Any]:
        bookkeeper, world = self._bookkeeper, self._world()
        runtime, ledger = bookkeeper.runtime, bookkeeper.ledger
        bookkeeper.sync()
        carried = [{"source_id": s.source_id, "label": s.label, "state": s.state.value,
                    "emission": runtime.reference.light(s.profile_code).emission,
                    "radius_ft": runtime.reference.light(s.profile_code).radius_ft,
                    "remaining_seconds": ledger.remaining_at(s)} for s in ledger.held_by(actor_id)]
        equipment = (world.equipment_hands if world is not None and world.equipment_hands is not None
                     else bookkeeper.equipment_hands()).get(actor_id)
        available, used = runtime.hands_available(actor_id), ledger.hands_used_by_lights(actor_id)
        return {"mode": bookkeeper.mode.value,
                "hands": {"available": available, "taken_by_equipment": equipment, "taken_by_carried_lights": used,
                          "free": None if available is None or equipment is None else max(0, available - equipment - used)},
                "carried_lights": carried,
                "legal_light_actions": bookkeeper.legal_actions(actor_id, world)}


# ── The toolbox ────────────────────────────────────────────────────────────────

class LightToolbox:
    """Validates and executes proposed light commands for one caller. Holds no light state of its own."""

    def __init__(self, host: LightHost, *, role: ToolRole, actors: Iterable[str], namespace: str) -> None:
        directed = frozenset(actors)
        if (not isinstance(role, ToolRole) or not directed or any(not _ident(a) for a in directed)
                or not isinstance(namespace, str) or not _NAMESPACE.fullmatch(namespace)
                or any(not callable(getattr(host, name, None))
                       for name in ("light_command", "preview_light_command", "lighting_actor_context"))
                or (role is ToolRole.NPC and len(directed) != 1)):
            raise LightToolError("INVALID_TOOLBOX")
        self._host, self._role, self._actors, self._namespace = host, role, directed, namespace
        self._serial = 0

    @property
    def role(self) -> ToolRole:
        return self._role

    @property
    def actors(self) -> frozenset[str]:
        return self._actors

    # ---- read ---------------------------------------------------------------------------------------------
    def read(self, actor_id: object) -> dict[str, Any]:
        """get_lighting: lighting and equipment facts for one directed character. Read only; changes nothing."""
        if not _ident(actor_id) or actor_id not in self._actors:
            return {"ok": False, "code": "ACTOR_NOT_ALLOWED", "message": "That character is not yours to direct"}
        try:
            context = self._host.lighting_actor_context(actor_id)
            equipment = getattr(self._host, "lighting_equipment", None)
            context = dict(context, **({"equipment": equipment(actor_id)} if callable(equipment) else {}))
        except (ValueError, LookupError):
            return {"ok": False, "code": "HOST_ERROR", "message": "Lighting facts are not available"}
        return {"ok": True, "actor_id": actor_id,
                "lighting": {k: deepcopy(context[k]) for k in _CONTEXT_KEYS if k in context}}

    # ---- write --------------------------------------------------------------------------------------------
    def call(self, tool: object, arguments: object, *, quote: str | None = None, preview: bool = False,
             command_id: str | None = None) -> ToolReceipt:
        """Run one write tool. Every failure is a typed refusal receipt; nothing here raises on bad model output."""
        name = tool if isinstance(tool, str) else "?"
        kind = WRITE_TOOLS.get(tool) if isinstance(tool, str) else None
        if kind is None:
            return self._refuse(name, "UNKNOWN_TOOL", "That is not a lighting tool")
        wanted = {"actor_id", "source_id"} | ({"to_actor_id"} if kind is CommandKind.TRANSFER else set())
        if (not isinstance(arguments, Mapping) or set(arguments) != wanted
                or any(not _ident(arguments[k]) for k in wanted)):
            return self._refuse(name, "INVALID_ARGUMENTS", "The tool arguments are not exactly what the tool takes")
        actor, source, to_actor = arguments["actor_id"], arguments["source_id"], arguments.get("to_actor_id")
        if actor not in self._actors:
            return self._refuse(name, "ACTOR_NOT_ALLOWED", "That character is not yours to direct",
                                actor=actor, source=source, to_actor=to_actor)
        if command_id is None:
            self._serial += 1
            command_id = f"{self._namespace}:{self._serial}"
        try:
            command = LightCommand(kind, command_id, actor, source, to_actor)
        except ValueError:
            return self._refuse(name, "INVALID_ARGUMENTS", "The tool arguments are not valid identifiers",
                                actor=actor, source=source, to_actor=to_actor)
        try:
            receipt = (self._host.preview_light_command if preview else self._host.light_command)(command)
        except (ValueError, LookupError):
            return self._refuse(name, "HOST_ERROR", "That could not be done right now",
                                actor=actor, source=source, to_actor=to_actor, command_id=command_id)
        return self._receipt(name, receipt, receiver=to_actor)

    def run(self, proposals: Sequence[LightProposal], *, text: str | None = None, preview: bool = False) -> RunReport:
        """Execute proposals in order. The first refusal ends the run; nothing after it is attempted.

        With `text` (the player's own words) every proposal's quote must occur in it verbatim: a model cannot make a
        character handle a light the player never asked for. Command ids follow each proposal's position, so
        replaying the same run returns the original receipts and never lights a torch twice.
        """
        if len(proposals) > MAX_PROPOSALS or any(not isinstance(p, LightProposal) for p in proposals):
            raise LightToolError("INVALID_LIGHT_COMMANDS")
        receipts: list[ToolReceipt] = []
        for position, proposal in enumerate(proposals, start=1):
            if text is not None and (not proposal.quote.strip() or proposal.quote not in text):
                receipts.append(self._refuse(proposal.tool, "UNGROUNDED_QUOTE",
                                             "That request is not in the words the player said",
                                             actor=proposal.actor_id, source=proposal.source_id,
                                             to_actor=proposal.to_actor_id))
                break
            arguments = {"actor_id": proposal.actor_id, "source_id": proposal.source_id,
                         **({"to_actor_id": proposal.to_actor_id} if proposal.to_actor_id is not None else {})}
            receipt = self.call(proposal.tool, arguments, preview=preview,
                                command_id=f"{self._namespace}:{position}")
            receipts.append(receipt)
            if not receipt.accepted:
                break
        return RunReport(tuple(receipts), bool(receipts) and all(r.accepted for r in receipts)
                         and len(receipts) == len(proposals))

    # ---- helpers ------------------------------------------------------------------------------------------
    @staticmethod
    def _refuse(tool: str, code: str, message: str, *, actor=None, source=None, to_actor=None,
                command_id=None) -> ToolReceipt:
        return ToolReceipt(tool, False, code, message, actor, source, to_actor, command_id)

    @staticmethod
    def _receipt(tool: str, receipt: LightReceipt, *, receiver: str | None) -> ToolReceipt:
        return ToolReceipt(tool, receipt.accepted, receipt.code, receipt.message, receipt.actor_id, receipt.source_id,
                           receiver, receipt.command_id, receipt.consumed_action, receipt.changed, receipt.preview,
                           receipt.replayed, receipt.mode, receipt.clock_seconds, receipt.time_cost_seconds,
                           dict(receipt.detail))
