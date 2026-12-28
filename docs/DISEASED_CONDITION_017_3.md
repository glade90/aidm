# DES-017.3 — DISEASED

DISEASED is a status flag in the existing condition ledger ([DES-006.4](CONDITION_STATE_006_4.md)). It records that a combatant is diseased, which event caused it and which rule said so. Nothing else.

**It does not** cause damage, penalties, restrictions or death. It has no deadline unless a verified rule gives one, no treatment and no cure rule. It lasts for the current encounter; carrying it to the next one is deferred (DES-017 v1.1).

**What changed:** one entry in `DEFAULT_CONDITIONS`, `aidm/combat/conditions.py`. The commands, receipts, versions, replay protection, clock and removal interface are unchanged.

**Nothing in the game applies it yet.** The Giant Rat encounter Story will. Until then it cannot be seen in the browser.

**PARALYZED is not in the catalogue.** The Story text describes it as already supported. It is not, and adding it is outside this Story. The registered conditions are POISONED, NAUSEATED, ASLEEP and DISEASED.

Tests: `aidm/combat/test/test_diseased_condition.py`.

## Independent UAT

The script below uses the real State Engine and no developer test code. It needs no database, model or browser. Save it outside the repository as `diseased_uat.py`. In Git Bash, run it from the root of the candidate checkout with `PYTHONPATH=. python <path>/diseased_uat.py`.

```python
from aidm.combat.conditions import (ApplyCondition, ConditionCommand, ConditionError, ConditionEventAuthority,
                                    ConditionStateService, EncounterActorIndex, RemoveCondition)
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.timekeeping.clock import ClockCommand, ClockEventAuthority, ClockRoundCompleted, GameClock, MENTZER_BASIC_1983

RULE = "uat.synthetic-exposure"
members = canonical_three_vs_three().encounter.members
events = ConditionEventAuthority()
state = ConditionStateService(EncounterActorIndex(members), events, clock_id="uat-clock")


def command(actor, operation, event):
    return ConditionCommand("action-" + event, event, actor, state.get_active(actor).condition_version,
                            "correlation-" + event, events.verified(event, actor, operation, RULE))


def apply(actor, code, event):
    request = ApplyCondition(command(actor, "APPLY", event), "instance-" + event, code, None, "uat.ruleset", RULE)
    state.apply(request)
    return request


def show(title):
    print("\n" + title)
    for m in members:
        held = ", ".join(f"{c.code} (event {c.cause_event_id}, rule {c.source_rule_ref}, expires "
                         f"{c.expiry_at_game_seconds})" for c in state.get_active(m.encounter_actor_id).active)
        print(f"  {m.encounter_actor_id}: {held or '-'}")


show("U01 before")
request = apply("evro", "DISEASED", "bite-1")
show("U01-U03 after applying DISEASED to evro")
receipt = state.read_action_receipt("action-bite-1")
print("  receipt:", receipt.operation, receipt.actor_id, receipt.correlation_id, receipt.prior_version, "->", receipt.new_version)

before = state.snapshot()
state.apply(request)
print("\nU04 replay changed nothing:", state.snapshot() == before)
try:
    apply("evro", "DISEASED", "bite-2")
    print("U04 a second DISEASED was accepted: FAIL")
except ConditionError as refused:
    print("U04 a second DISEASED is refused:", refused.code.value, "| state unchanged:", state.snapshot() == before)

apply("evro", "POISONED", "poison-1")
apply("evro", "NAUSEATED", "nausea-1")
apply("alho", "ASLEEP", "sleep-1")
show("U05 other conditions beside it")

issuer = ClockEventAuthority()
clock = GameClock.create_clock("uat", MENTZER_BASIC_1983, issuer, clock_id="uat-clock")
for number in range(1, 7):
    event = f"round-{number}"
    receipt = clock.complete_combat_round(ClockRoundCompleted(
        ClockCommand("uat-clock", "COMBAT", event, event, clock.read_clock().version, clock.profile.ref, event),
        "uat-fight", number, issuer.completed_round("uat-clock", event, "uat-fight", number)))
    state.process_due(receipt, authority=events)
show(f"U06 after {clock.read_clock().elapsed_game_seconds} game seconds: nothing expired")

state.remove(RemoveCondition(command("evro", "REMOVE", "clear-1"), "instance-bite-1", RULE))
show("Removal: only DISEASED is gone from evro")
```

| ID | Expect |
|---|---|
| U01 | DISEASED is accepted for `evro` |
| U02 | Only `evro` changes; the event, rule and correlation are shown |
| U03 | Later queries in the same encounter still report it (across encounters: deferred) |
| U04 | Replay changes nothing; a second DISEASED is refused |
| U05 | POISONED and NAUSEATED stand beside it. PARALYZED: not registered, so not tested |
| U06 | Nothing expires after 60 game seconds. For damage, restrictions and actions, see the fight comparison below |
| U07 | Engineering Standards, "AIDM-DES-017.3 DISEASED, and how to add a condition flag" |

Change the actor, order or events in the script to try cases of your own.

**Fight comparison (U06).** `python -m pytest aidm/combat/test/test_diseased_condition.py -q` includes the same two-round fight played with and without DISEASED through the real session. Dice used, hit points, actions and results must be identical.
