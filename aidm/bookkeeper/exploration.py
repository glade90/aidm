"""AIDM-DES-018.2.3 — trusted stand-in for the future expedition orchestrator (passes one verified exploration turn).

Purpose: Let a referee, a UAT harness or a test pass exploration time on the GameClock WITHOUT the Bookkeeper ever
         advancing time itself. The full exploration engine is out of scope; this host mints the same verified
         "exploration turn completed" event the real orchestrator will, so the GameClock (not this module) decides
         whether the turn may pass, and then tells the Bookkeeper to follow the clock.
Usage:   expedition = Expedition(bookkeeper, clock_authority)      # the continuing state a combat is fought inside
         host = ExplorationStandIn(expedition, expedition_id="expedition-1")
         receipt = host.pass_turn()                 # one 10-minute turn, refused outside exploration mode
         preview = host.pass_turn(preview=True)     # same checks, nothing happens
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 integration: replaces the lab's private exploration-turn code, which
                               used a combat-only gate and the combat runtime's private clock authority.

Rules enforced here (data in aidm.bookkeeper.modes):
  * Exploration time may pass only while the Bookkeeper is in exploration mode. An open encounter or combat refuses it.
  * The GameClock refuses a turn while any recorded combat is unfinished, and a repeated turn id. Its message is shown
    as it is: this module adds no rule of its own beyond the mode.
Never reachable from a player, model or browser route: only trusted host code (the UAT lab, tests, a future
orchestrator) can build one, because the clock authority is host-side evidence.
"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from aidm.illumination.ledger import ExpiryReceipt
from aidm.timekeeping.clock import ClockCommand, ClockEventAuthority, ClockExplorationTurnCompleted

from .service import Bookkeeper, BookkeeperError


@dataclass(frozen=True, slots=True)
class Expedition:
    """The continuing state an encounter is fought inside: the Bookkeeper, its GameClock and the clock's authority.

    A combat started with an Expedition adopts this clock and this Bookkeeper as they are; nothing is re-seeded.
    The authority is host-side evidence and never reaches a player, model or browser route.
    """
    bookkeeper: Bookkeeper
    clock_authority: ClockEventAuthority

    def __post_init__(self) -> None:
        if not isinstance(self.bookkeeper, Bookkeeper) or not isinstance(self.clock_authority, ClockEventAuthority):
            raise BookkeeperError("A Bookkeeper and the clock authority are required")

    @property
    def clock(self):
        return self.bookkeeper.clock


@dataclass(frozen=True, slots=True)
class ExplorationTurnReceipt:
    accepted: bool
    code: str
    message: str
    turn_id: str | None
    mode: str
    clock_seconds: int
    ledger_version: int
    expired: tuple[ExpiryReceipt, ...] = ()
    preview: bool = False


class ExplorationStandIn:
    def __init__(self, expedition: Expedition, *, expedition_id: str = "expedition") -> None:
        if not isinstance(expedition, Expedition):
            raise BookkeeperError("An expedition is required")
        if not isinstance(expedition_id, str) or not expedition_id:
            raise BookkeeperError("Invalid expedition id")
        self.expedition = expedition
        self.bookkeeper = expedition.bookkeeper
        self._authority = expedition.clock_authority
        self.expedition_id = expedition_id

    def pass_turn(self, turn_id: str | None = None, *, preview: bool = False) -> ExplorationTurnReceipt:
        bookkeeper, clock = self.bookkeeper, self.bookkeeper.clock
        mode = bookkeeper.mode
        turn = turn_id or f"turn-{uuid4().hex[:12]}"

        def result(accepted: bool, code: str, message: str, expired: tuple[ExpiryReceipt, ...] = ()):
            return ExplorationTurnReceipt(accepted, code, message, turn if accepted else None, bookkeeper.mode.value,
                                          bookkeeper.clock_seconds, bookkeeper.runtime.ledger.version, expired, preview)

        if not bookkeeper.time_may_pass:
            return result(False, "TIME_NOT_ALLOWED_IN_MODE",
                          f"Exploration time cannot pass in {mode.value.lower()} mode; "
                          "finish the encounter or combat first")
        if any(not e.closed for e in clock.snapshot().encounters):
            return result(False, "CLOCK_REFUSED", "Cannot count exploration during unresolved combat")
        if preview:
            return result(True, "OK", "One exploration turn would pass")
        event = f"{self.expedition_id}:{turn}"
        envelope = ClockCommand(clock.clock_id, "EXPEDITION", f"{event}:clock", event, clock.read_clock().version,
                                clock.profile.ref, event)
        try:
            clock.complete_exploration_turn(ClockExplorationTurnCompleted(
                envelope, self.expedition_id, turn, self._authority.completed_turn(clock.clock_id, event,
                                                                                    self.expedition_id, turn)))
        except Exception as exc:  # the GameClock's own refusal, shown as it is
            return result(False, "CLOCK_REFUSED", str(exc)[:160])
        expired = tuple(entry.receipt for entry in bookkeeper.sync())
        return result(True, "OK", f"One exploration turn passed; {len(expired)} light source(s) burnt out", expired)
