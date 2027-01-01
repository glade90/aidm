# AIDM-DES-001.5.1 — Deterministic Mentzer Basic morale

COSTA · Functional Build · implementation branch `costa-morale-001-5-1`

## Source and scope

Rule basis: *Dungeons & Dragons Basic Set, Dungeon Masters Rulebook* (Frank Mentzer, 1983), page 19, Morale (Optional). Verified against a reproduction of the original section: https://anyflip.com/cmjgl/umwm/basic/51-100 . The implementation is **not** Moldvay B/X, Rules Cyclopedia or 5e. It does not auto-activate optional morale in existing test-only 3v3; `RuleProfile.morale_enabled` must be explicitly enabled.

A 2d6 total (including sourced situational dice modifiers) exceeding the subject's ML causes morale failure. Equality passes. ML 2 refuses to fight (no check); ML 12 never quits once fighting (no check). Valid rolling scores are 3–11.

| Type | First check | Second check |
|---|---|---|
| `SINGLE_MONSTER` | First actual positive HP loss while still active | At or below 25% original encounter starting HP |
| `MONSTER_GROUP` | First **verified death** on either side (includes a PC; HP zero alone is *not* a verified death) | At least half original members unable to act, including ASLEEP, controlled or HP zero |
| `RETAINER` | Ordered into greater danger than the party; **named predicate always returns `(False, "MOCKED_FALSE")`** pending DES-001.5.4 | Damaged to at/below 25% starting HP, even though first check never fires |

Original group size and initial actor HP are immutable baselines. A group's ML is the source-authoritative `MonsterGroup.morale_rating`; a retainer must be assigned a separately sourced `MoraleSubject` (not inferred from the NPC's name, arbitrary player prose or the employer's unknown CHA). Only one first and one second check per subject are allowed, without rerolling for replay.

Situational modifiers verified from DM rulebook p19: when a PC has actually died and **no monster has been killed**, apply **−2** to the dice total; when a PC has died and at least one monster also killed, apply **−1**. These apply to monster-group checks and reduce the likelihood of withdrawal. The DM may use other discretionary +/- adjustments in the original rules; this story intentionally does not invent or automatically apply them.

## Software boundaries

- `aidm/combat/morale.py` owns typed deterministic triggers, source identity, ML, raw 2d6 roll evidence, adjustments, result, two-check ledger, idempotence and mocked withdrawal.
- `CombatEngine` owns HP, combat decisions, journal sequencing and outcomes. It invokes morale only after committed damage/verified status observations, never during a merely staged tied initiative exchange. It does not duplicate HP or mutate the ConditionState ledger for morale.
- A trusted `ConditionStateService` can supply source-backed ASLEEP/CONTROLLED/DEAD statuses. Only verified event IDs from its authoritative ledger may be reconciled. HP at zero alone is an incapacitated creature, not an invented actual death.
- `MoraleEvent.kind` is `MORALE_CHECK`, `MORALE_NO_FIGHT`, `MORALE_AUTO_STEADFAST`, `WITHDRAWAL_INTENT`, `ESCAPED` or `RETAINER_DANGER_PREDICATE`. Each check records the source event, subject/type, original HP/count, ML, both raw d6 faces and their identifiers/queue positions, raw and adjusted totals, modifiers/reasons, pass/fail and check number.
- Failed check: one `WITHDRAWAL_INTENT` followed by `ESCAPED`, using only explicitly approved **`escape_available=True, pursuit_allowed=False`**. This is not a real retreat path, movement, pursuit, fighting withdrawal or surrender; those mechanics belong to DES-001.5.2/001.5.3.
- Disabled morale preserves the existing 3v3 stationary melee test system and its dice cursor. Ordinary DM/LLM narration retains non-mechanical morale outcomes and does not receive monster ML, hidden attributes, journal dice or secret statuses. A combatant that escaped cannot act or be targeted.
- **DES-001.5.5 — simulator event-list transparency:** The deterministic simulator chat/event journal displays the two committed d6 faces, raw total, signed total adjustment and adjusted total when changed, effective threshold and resolved verdict for each visible morale check (e.g. `2d6 = 5 + 4 = 9 - 2 (a character died and no monster did) = 7 vs morale 8 — passed; stands firm`). This is an explicit, limited simulator-log exception to the narrative visibility boundary. The display uses only the existing authoritative check receipt, including any sourced threshold update. No new dice, rules evaluation, or morale checks. Hidden subjects remain hidden; automatic outcomes do not invent a roll, and withdrawal is separately reported only on the actual escape event.

## Safety and fail-closed behaviour

Unverified deaths, incoherent actor baselines, missing score/provenance, unregistered subject, malformed statuses or unselected 2d6 are rejected. Fixed-roll exhaustion blocks morale resolution instead of guessing the result. No unbounded extra LLM calls, SQL reads, game clock mutation or unauthorized modifier interpretation.

## Developer/BON acceptance matrix

One concise BON pass can cover the scenarios with seeded faces and full state/journal evidence:

1. **Solo:** first wound pass, 25% check fail, exactly two checks, duplicate replay no reroll; ML2/ML12 endpoints and no die consumption.
2. **Group first:** verified death of a PC with no monster dead (−2), and PC+monster death (−1). An HP-zero but not DEAD opponent **must not** trigger first check.
3. **Group second:** one of four down is below threshold; two of four unavailable including ASLEEP reaches threshold; original group count remains four after losses.
4. **Retainer:** dangerous-order first check returns `MOCKED_FALSE` with no roll or allowance consumed; retainer quarter-HP second fires normally and can trigger mocked ESCAPED.
5. **Outcome/safety:** failed group morale creates `WITHDRAWAL_INTENT`, immediately `ESCAPED`, no chase/geometry/surrender, no HP mutations, and no post-escape actions/targets.
6. **Integration:** completed tied side exchange then one morale decision; ordinary 3v3 with optional morale disabled behaves exactly as previously accepted; fixed-source exhaustion surfaces a ruling rather than fabricated success.

Developer full GitHub Actions source-matched Python >=90% coverage and Node regression are required. BON performs independent Functional UAT in a planned iteration, not End release; ALEK alone accepts and merges. Actual development time must be owner-confirmed. The separate permanent `costa` branch contains unmerged DES-006.5 draft PR #27 and is not modified by this feature.
