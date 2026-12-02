"""DES-001.4.1 synthetic Expedition/Bookkeeper boundary only.

This is a test double for later authoritative services, not persistent
preparation, a casting engine, a resource grant or an SQL writer.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from threading import RLock

from aidm.catalogue import CatalogueError, _id, _int
from aidm.spell_catalogue import CharacterKey, Spellbook, SpellKey, planned_combat


@dataclass(frozen=True, slots=True)
class PreparedInstance:
    instance_id: str
    spell: SpellKey
    expended: bool = False

    def __post_init__(self):
        _id(self.instance_id, "PreparedInstance")
        if not isinstance(self.spell, SpellKey) or type(self.expended) is not bool:
            raise CatalogueError("Invalid synthetic prepared instance")


@dataclass(frozen=True, slots=True)
class CombatSpellInput:
    expedition_id: str
    encounter_id: str
    actor_id: str
    character: CharacterKey
    known_keys: frozenset[SpellKey]
    available: tuple[PreparedInstance, ...]
    resource_version: int
    source: str = "SYNTHETIC_EXPEDITION_TEST_ONLY"


@dataclass(frozen=True, slots=True)
class SyntheticSpend:
    expedition_id: str
    encounter_id: str
    actor_id: str
    character: CharacterKey
    instance_id: str
    spell: SpellKey
    action_id: str
    correlation_id: str
    expected_version: int

    def __post_init__(self):
        for value in (self.expedition_id, self.encounter_id, self.actor_id,
                      self.instance_id, self.action_id, self.correlation_id):
            _id(value, "SyntheticSpend identity")
        _int(self.expected_version, "ResourceVersion", maximum=2147483646)
        if not isinstance(self.character, CharacterKey) or not isinstance(self.spell, SpellKey):
            raise CatalogueError("Invalid synthetic spend reference")


@dataclass(frozen=True, slots=True)
class SpellExpenditureReceipt:
    command: SyntheticSpend
    resource_version: int
    source: str = "SYNTHETIC_SPEND_TEST_ONLY"


@dataclass(frozen=True, slots=True)
class MockBookkeeperReceipt:
    expedition_id: str
    encounter_id: str
    actor_id: str
    character: CharacterKey
    expenditures: tuple[SpellExpenditureReceipt, ...]
    resource_version: int
    source: str = "SYNTHETIC_BOOKKEEPER_TEST_ONLY"


class MockExpedition:
    """One actor in one expedition; trusted synthetic inputs only.

    Separate instances with the same spell key are intentional. Construct
    separate ledgers per actor; never infer preparation from the known book.
    Only the explicit test-spend API simulates consumption. This is not wired
    into the Combat engine, browser, real Expedition or durable Bookkeeper.
    """

    def __init__(self, expedition_id: str, actor_id: str, book: Spellbook,
                 prepared: tuple[PreparedInstance, ...]):
        self._expedition = _id(expedition_id, "Expedition")
        self._actor = _id(actor_id, "Actor")
        if not isinstance(book, Spellbook) or type(prepared) is not tuple:
            raise CatalogueError("Explicit book and prepared tuple required")
        if any(not isinstance(p, PreparedInstance) for p in prepared):
            raise CatalogueError("Invalid prepared instance")
        if len({p.instance_id for p in prepared}) != len(prepared):
            raise CatalogueError("Duplicate prepared instance identity")
        known = book.known_keys
        if any(p.spell not in known for p in prepared):
            raise CatalogueError("Prepared spell not in known book")
        if any(not e.definition.active or e.character.name != book.character.name
               for e in book.entries) or len({k.logical for k in known}) != len(book.entries):
            raise CatalogueError("Invalid known book")
        self._book = book
        self._prepared = {p.instance_id: p for p in prepared}
        self._version = 0
        self._current: str | None = None
        self._actions: dict[str, SpellExpenditureReceipt] = {}
        self._settled: dict[str, MockBookkeeperReceipt] = {}
        self._lock = RLock()

    def _snapshot(self) -> CombatSpellInput:
        if self._current is None or self._current in self._settled:
            raise CatalogueError("No active synthetic encounter")
        return CombatSpellInput(
            self._expedition, self._current, self._actor, self._book.character,
            self._book.known_keys,
            tuple(p for p in self._prepared.values()
                  if not p.expended and planned_combat(p.spell)),
            self._version,
        )

    def enter(self, encounter_id: str) -> CombatSpellInput:
        _id(encounter_id, "Encounter")
        with self._lock:
            if encounter_id in self._settled:
                raise CatalogueError("Closed encounter cannot reopen")
            if (self._current is not None and self._current != encounter_id
                    and self._current not in self._settled):
                raise CatalogueError("Previous encounter not reconciled")
            self._current = encounter_id
            return self._snapshot()

    def snapshot(self) -> CombatSpellInput:
        with self._lock:
            return self._snapshot()

    def simulate_verified_spend(self, command: SyntheticSpend) -> SpellExpenditureReceipt:
        """Only a test fixture may call this; no actual cast/effect occurs."""
        with self._lock:
            if not isinstance(command, SyntheticSpend):
                raise CatalogueError("Synthetic spend contract required")
            old = self._actions.get(command.action_id)
            if old is not None:
                if old.command != command:
                    raise CatalogueError("Conflicting spend replay")
                return old
            if (command.expedition_id != self._expedition or command.actor_id != self._actor
                    or command.character != self._book.character
                    or command.encounter_id != self._current or self._current in self._settled
                    or command.expected_version != self._version):
                raise CatalogueError("Wrong or stale synthetic resource context")
            if self._current is None:
                raise CatalogueError("No active synthetic encounter")
            item = self._prepared.get(command.instance_id)
            if (item is None or item.expended or item.spell != command.spell
                    or not planned_combat(item.spell)):
                raise CatalogueError("Prepared instance unavailable")
            self._prepared[item.instance_id] = replace(item, expended=True)
            self._version += 1
            receipt = SpellExpenditureReceipt(command, self._version)
            self._actions[command.action_id] = receipt
            return receipt

    def reconcile(self, encounter_id: str,
                  receipts: tuple[SpellExpenditureReceipt, ...]) -> MockBookkeeperReceipt:
        """Mock post-combat handoff: exact ordered receipt set, idempotent retry."""
        _id(encounter_id, "Encounter")
        with self._lock:
            if type(receipts) is not tuple:
                raise CatalogueError("Explicit receipt tuple required")
            previous = self._settled.get(encounter_id)
            if previous is not None:
                if previous.expenditures != receipts:
                    raise CatalogueError("Conflicting Bookkeeper replay")
                return previous
            if encounter_id != self._current:
                raise CatalogueError("Wrong reconciliation encounter")
            expected = tuple(r for r in self._actions.values()
                             if r.command.encounter_id == encounter_id)
            if expected != receipts:
                raise CatalogueError("Incomplete or conflicting expenditures")
            result = MockBookkeeperReceipt(self._expedition, encounter_id, self._actor,
                                          self._book.character, receipts, self._version)
            self._settled[encounter_id] = result
            return result
