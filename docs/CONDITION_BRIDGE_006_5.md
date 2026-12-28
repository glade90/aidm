# AIDM-DES-006.5 — Trusted Combat Condition Bridge (first increment)

**COSTA | Functional Build | Sprint 3 | 26 November 2026**

> **Now:** merged and wired into combat. Statements below about missing integration or an open Story describe 26 November. No published poison, nausea or Sleep effect is applied in play yet. See also [Active effects](ACTIVE_EFFECTS_DES_006_3.md).

## Purpose and implemented scope

The new aidm/combat/condition_bridge.py connects a non-authoritative typed
condition proposal to an independently verified, trusted rules result; only
then may DES-006.4 ConditionStateService change a condition. Verified
DES-017.2.1 GameClock receipts can drive rule-certified expiry exactly once.
No second mutable actor/HP store, model-controlled rule, or world clock is added.

The current CombatSessionService handles deterministic melee but does not
yet emit verified poison, nausea or Sleep spell effect events. The positive
tests use explicitly **synthetic approved rule-effect facts** to demonstrate
the integration seam. This does NOT demonstrate any published Mentzer status
mechanics, successful poison attack, Sleep spell, healing or condition immunity.

## Proposed intent versus authoritative outcome

- ConditionChangeProposal: actor, code, operation, source completion event ID,
  expected actor condition-version, action and correlation IDs, rule reference
  and privately retained original player utterance. It cannot author expiry
  dates or instance identity.
- RuleEventSource: trusted injected server-side rules/Combat event provider.
  It may return VerifiedConditionEffect ONLY after the deterministic engine
  validates target, phase, source rule and legal effect/result. This source
  must never be sourced from raw LLM/browser JSON. The first tests use a
  scripted verified fixture; a production rules-event producer is NOT built.
- CombatConditionBridge: requires that the source result exactly matches the
  proposal, mints ConditionEventAuthority evidence, delegates typed APPLY/
  REMOVE to DES-006.4 and emits a player-safe projection. Rejected proposals
  are non-mutating. The model cannot write HP, arbitrary statuses or timers.
- ConditionBridgeResult: SERVER-INTERNAL. Only player_safe_message and
  player_safe_codes may be exposed to the Dungeon Master/Meta. Do not
  serialise private original utterance or source-rule details to browser.

## Single authoritative game-time source

on_clock_advance accepts only the original immutable ClockAdvanceReceipt
held in the same GameClock action ledger, then calls DES-006.4 process_due.
The State Engine handles exactly-once expiry, version checks and stable
instance identity; the clock does not cure statuses or change actor data.
Indefinite conditions never expire by inference. reconcile_clock replays
verified unseen clock receipts in order after a handoff. Direct live service
subscription still requires Combat/Expedition composition wiring and is
not represented as completed by this first developer slice.

## Functional acceptance matrix and open gates

| Test | First technical demonstration | Remaining full acceptance |
|---|---|---|
| F01 | Typed model suggestion without mutation authority; private input trace | BON final provider/tool interface approval |
| F02 | Unverified/mismatched facts blocked; synthetic verified facts allowed | Source-backed production rule/effect event provider |
| F03 | PC/Orc condition isolation, receipt and player-safe status | Live Combat Agent to Engine to DM/Meta gameplay integration |
| F04 | Authentic GameClock receipt expiry once; distinct deadlines, indefinite | Live shared-clock subscription in ordinary gameplay |
| F05 | Scripted synthetic model proposal/clock and negative replay cases | Provider-backed demo if feasible; source-backed scenario |
| F06 | Offline developer tests added | Full PEQUOD test receipt, BON independent Functional UAT, ALEK acceptance |

The authoritative Story F01–F06 in Airtable remains PROVISIONAL pending
BON/owner interface, use-case and time/iteration decisions; no Functional
UAT has happened. DES-004.2's BON UAT also remains distinct. Six-spell,
monster-source nuances and saves belong to DES-006.3, 001.7.4 and 001.7.3.
Never claim full poison or Sleep spell is playable merely from typed flags.
No SQL/world-event scheduler in this Story.

## Run on PEQUOD before developer handoff

Run against the actual GitHub costa SHA in a NEW detached worktree:

~~~bash
cd /c/Development/aidm
git fetch origin
git worktree add --detach ../aidm-0065-check origin/costa
cd ../aidm-0065-check
git rev-parse HEAD
git status --short
python -m pytest aidm/combat/test/test_condition_bridge.py -q
focused_exit=$?
python -m aidm.test_runner
python_exit=$?
node --test aidm/web/test/chat_client.test.mjs aidm/web/test/combat_client.test.mjs
node_exit=$?
printf 'FOCUSED=%s PYTHON=%s NODE=%s\n' "$focused_exit" "$python_exit" "$node_exit"
git rev-parse HEAD
git status --short
~~~

The clean source SHA, canonical run ID, JUnit total, exact covered/valid
line count, enforced >=90% gate and independent Node TAP result must be
recorded. This story must remain In Progress until the missing integration
and BON Functional UAT gates are satisfied. Current owner actual time and
Sprint allowance have NOT been confirmed.


## 29 November — live integration slice

A trusted server-side `condition_runtime_factory(definition, intent_policy)` may now compose the actual session/Engine with one `CombatConditionRuntime`, the existing ConditionStateService, one injected campaign GameClock and the same clock authority. No default synthetic rule provider is activated. A rule adapter examines only committed `MELEE_RESOLVED` hit events (after simultaneous HP commit where applicable); no model or browser can mint authority. The bounded CombatRoundAgent `CONDITION_PROPOSAL` task requests the independently verified candidate; a mismatched/malformed result blocks further play, with committed attack truth preserved and no fabricated condition. One independently verified condition effect per committed hit is supported in this first slice. Private provenance and state receipts are journaled; only safe transition/expiry text and permitted active condition codes reach DM/Meta. Round completion drives canonical GameClock receipts before the next decision. Normal terminal settlement includes the final genuinely started round under owner-approved HR-004 v1.0. External expedition handoff can use the same clock and bridge reconciliation; no expedition runtime exists in this slice. RESET is blocked for runtime-composed encounters rather than discarding campaign state. Condition-specific source rules remain separate stories. The integration test deliberately injects synthetic verified hit effects, not playable Mentzer poison/Sleep mechanics. Provider-backed acceptance remains independent BON work.

HR-004 v1.0 supersedes the former first-round terminal gap. The Engine journals TERMINAL_ROUND_ACCOUNTED with explicit overlay provenance for the genuinely started terminal round (time only), issues a canonical round receipt and processes expiry before the normal terminal settlement receipt. No extra actions or completed phases are manufactured. A battle that never starts cannot create a round. A trusted campaign owner can reconcile external clock receipts via the same runtime bridge. Campaign-wide actor-ledger persistence/rebinding across encounters and a live expedition scheduler are not implemented here.

Meta's strict PartyMemberView explicitly permits only the player-safe active condition-code list, not internal condition details. The browser displays those codes via textContent. Initial regression 46285379616 caught seven new integration failures at the strict Meta projection, despite all old tests passing; this is repaired with the narrow typed field. To demonstrate a genuine configured provider in the same HTTP integration, run `python -m aidm.combat.test.test_condition_runtime` from a clean exact checkout with AIDM_LIVE_LLM=1, AIDM_LLM_MODEL and the existing secure credential. This is still a synthetic verified effect, not a published spell or monster rule.

HR-004 owner approval and OneNote House Rules Register entry: 29 November 2026. Normal terminal round 1 accounts 10 seconds then settles 590; later final round is also counted exactly once, e.g. round 2 gives 10 + 10 + 580. Recovery top-up remains the existing GameClock calculation and uses the clock profile, not duplicated arithmetic. The final receipt sequence uses the existing clock and condition authorities; no SQL changes.


## Integration with accepted main — 29 Nov 2026
BON independently passed all nine Functional UAT cases including genuine provider U09 on 29efd6a7051c4da6f3afba9e26e273a6fe26843d; owner confirmed SQL registration. Merge accepted main f3feae574faa7e57726d992c6c550b4ee97ae3e4 into permanent costa branch without changing accepted source-effect scope. Preserve modifier interpretation/ledger/retries and condition runtime, HR-004, original text and correlation provenance, safe pause precedence, shared clock and condition state. Source-specific poison/Sleep remains separate. Full regression on integrated SHA required; no new Functional UAT assumed unless review identifies material changes. No actual hours inferred.
