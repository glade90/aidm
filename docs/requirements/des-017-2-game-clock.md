---
title: "AIDM-DES-017.2 — Shared GameClock Design v0.1"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-24T22:08:37Z"
updated: "2026-11-24T22:08:37Z"
---

> **Migration note (20 December 2026):** Imported from OneNote without changing its original approval status. Use Airtable for live Story status and accepted GitHub code/tests for implemented behaviour.

# AIDM-DES-017.2 — Shared GameClock Design v0.1

**Golden Braid / AIDM** — BON — 24 November 2026 — Sprint 3, Iteration 3.1 — **DESIGN IN PROGRESS, owner review required**.

## 1. Goal and principle

Design exactly ONE authoritative in-game time source for a campaign/session across Combat, Encounter and Expedition. An LLM, browser, service-local timer or system wall clock cannot advance campaign time independently. Combat's round/phase counter is NOT another clock. GameClock contains elapsed integer game seconds and a version, and advances only after a trusted domain completion event. It issues a typed immutable receipt consumed by the domain event ledger and later condition/timed-effect systems.

## 2. Source anchors and a time-accounting design gate

**Primary source checked:** 1983 Mentzer Basic Player's Manual, printed page 56, section “Time” (PDF page 58 in user library file DND_Basic_Rules_1983_Players_Manual_pages_1-65.pdf). It says a combat encounter round lasts 10 seconds and an exploration turn lasts 10 minutes. It ALSO states that a normal battle is counted as a full dungeon turn, allowing assumed post-battle rest/tidying. Spell durations are also expressed in 10-second rounds or 10-minute turns (Player's Manual spell-description material, library DND_Basic_Rules_Boxed_Set_1983_text_only.md). No invented conversions.

**Reconciliation needed before implementation:** The current Story D02 example says 5 completed combat rounds (50s) plus a separately completed exploration turn (600s) totals 650s. That is arithmetically correct for two explicit independent advancement operations, but a _normal concluded battle_ must also be counted as a full dungeon turn under the cited source, rather than assuming it consumed only 50s. BON proposes a settlement/rounding receipt at normal battle close: for a 5-round 50-second fight, account for another 550 seconds of assumed post-battle recovery/activities so the full battle occupies 600s; any separate later 600-second exploration action gives elapsed 1200s. The original 650s example remains a raw technical clock test, not a claim that an ordinary finished battle plus a new exploration turn uses only 650s. Owner must approve source-aligned settlement policy and exceptional cases such as pursuit/aborted battle or combat over 600s; do not silently embed in code.

## 3. Authoritative state and typed contracts (proposed)

  - **GameClockState** = clock_id (campaign/session context), ruleset_profile_ref, elapsed_game_seconds: integer &gt;= 0, clock_version: integer &gt;= 0, source_event_checkpoint, applied action-id/source-event receipts, opaque persistence snapshot. One clock per active campaign/session under initial supported single-party scope; shared reference transferred through Combat→Encounter→Expedition rather than copied into independent clocks.
  - **ClockRead** = read-only snapshot query; never advances time; actor permissions separate from public-safe time projection.
  - **RoundCompleted** input: clock_id, encounter_id, round_id, trusted round_complete event_id from Combat Engine, expected_clock_version, action_id and authorised caller. Exactly one event per VERIFIED completed round; selected rules profile resolves duration to 10 seconds.
  - **ExplorationTurnCompleted** input: clock_id, expedition_id, trusted turn/action completion event_id, expected_clock_version, action_id and authorised caller. Exactly one event for a VERIFIED turn; selected rules profile resolves duration to 600 seconds.
  - **AdvanceReceipt** immutable: receipt_id, clock_id, prior_version, new_version, event_id, action_id, advancement_kind, elapsed_before/after, delta_seconds, selected_rules_profile_ref and provenance. A repeated identical action_id AND identical command payload/source_event returns same receipt, not a second advance. Reused action ID with different payload is a conflict; duplicate source_event_id under different action_id cannot double charge.
  - **Snapshot/restore** includes processed receipt identity; restoring should replay or reject stale events without applying a second 10s/600s, and never move elapsed time backwards during normal play. Future Bookkeeper may persist it, but 017.2.1 is in-memory with independent sessions and deterministic tests.
  - **Proposed CombatSettlement** = separate, verified end-of-battle/return-to-exploration event carrying encounter_id, battle_start_game_seconds and already-posted round-completion receipts. Under owner approval only, GameClock adds source-rules-authorised remainder to represent one full dungeon turn without double counting elapsed rounds. It is not an arbitrary numerical time-setting or a hidden attack-phase increment; no settlement for unfinished/PAUSED combat. A battle longer than 600s and exceptions need explicit policy before automated settlement.



## 4. Invocation / ownership boundaries

  1. **Combat Engine** owns source-faithful round phases, verified completion event. It does not directly change Clock internal fields. Combat orchestration submits trusted complete_round command after actual completed round, including terminal final round when appropriate. No clock advance on each die/attack/magic/morale phase or when a round is merely paused/preflight blocked.
  2. **Expedition** owns verified exploration-turn completion events, not individual movement/intent phrases. Encounter transports current clock identity and snapshot, without creating another clock or charging for the same round.
  3. **GameClock** validates trusted caller provenance/event+versions, computes ruleset-derived duration, stores monotonically and publishes receipt exactly once. It has no understanding of poisons, spell expiry, HP, corpses, fatigue or authorisations for those rule effects.
  4. **Bookkeeper / event ledger** will later persist clock+domain events atomically across handoffs. Until implemented, in-memory snapshot and deterministic replay are explicitly limited and no cross-restart durability is claimed.
  5. **Conditions** (DES-006.4 via DES-006.5) can later consume a verified AdvanceReceipt and compare source-rule-validated deadline(s) against elapsed time; time service NEVER removes condition directly, ticks poison or chooses a duration.



## 5. Essential invariants and failure paths

All times integers; no wall clock or float-minute arithmetic. One ruleset time profile per clock (10s/600s for selected Mentzer Basic, configurable for later alternate rulesets). A clock mutation requires a trusted domain completion receipt, correct clock ID, expected version, authorised caller and unique event/action identity. Rejected/stale/unauthorised commands emit no new time. Uncertain commit must be queried by action ID before retry. Two distinct sessions/campaign clocks cannot leak or share mutable state. Handoff retains one global elapsed time and deduplication record. Source rules and application house-rule overlays must be cited separately. No implicit 600s advance simply because Combat/Expedition switched modules.

## 6. Proposed minimum Technical Build tests (DES-017.2.1)

  - T01 initial state 0 seconds, version 0; read-only query; no real clock.
  - T02 one valid combat-round-completed event -&gt; 10 seconds/version1; five distinct completed rounds -&gt; 50 seconds; no second increase for steps within rounds.
  - T03 one subsequent independent exploration-turn completion -&gt; 650 seconds; verify raw arithmetic, no conversion of 5 rounds into a turn automatically.
  - T04 same action-id/source event replay identical receipt; different payload same action ID fails; same completion event under new action ID fails.
  - T05 expected-version stale / wrong clock ID / unauthorised caller / forged completion / negative or arbitrary advance rejected, no mutation.
  - T06 Combat→Encounter→Expedition handoff retains same clock ID, seconds, event history; no double-advance when reconnecting.
  - T07 independent sessions clocks, snapshots, restore and same outcomes after replay; large integer elapsed values remain exact and monotonic.
  - T08 paused/preflight-invalid/incomplete combat round gives NO round-complete receipt and NO clock advance; exact resume followed by one completion =&gt; exactly +10s.
  - T09 existing canonical 3v3 Combat engine tests unchanged. No LLM model or SQL needed.
  - **Conditional T10 after owner settlement approval:** five completed rounds 50s + verified normal battle settlement +550s =&gt; total 600s; adding a separate exploration turn =&gt; 1200s; no double settlement; never settle a paused/unresolved battle. Exception policies and full effects scheduler remain deferred.



## 7. Decomposition and Sprint 3 accounting

Use already-existing AIDM-DES-017.2.1 as the ONLY first Technical Developer Build, assigned COSTA Sprint3 Iteration3.1; no new duplicate Build. Technical developer BUILD+TEST→Complete/ALEK, no BON independent functional UAT. BON owns DES-017.2 design review and Engineering Standards contract note; COSTA updates Engineering Standards on implementation. Later timed effects, deadlines, condition transitions and Bookkeeper durability remain owned by DES-006.5, DES-017 and later DES-017.2 children; not in the first clock.

**Capacity discrepancy:** Owner-approved OneNote “Sprint 3 — APPROVED Baseline v1.4” specifies DES-017.2.1 COSTA 2.00h, whereas its current Airtable Estimate (Hours) reads 0.50h. ALEK must reconcile the record and approved Sprint baseline; BON will not silently change the estimate. DES-017.2 design estimate is 1h and now In Progress. A settlement feature beyond minimal round/turn tool may require an explicit scope/capacity decision before developer start.

## 8. Owner decision gate

Approve or amend source-aligned post-battle settlement: normal five-round battle consumes 50 seconds during combat then 550 seconds of expected recovery/tidying upon verified battle close (total 600 seconds), rather than treating finished battle as only 50 seconds. The separately-completed 10-minute exploration action would then take the world clock to 1200 seconds. On approval BON will settle exact interface, decide whether settlement belongs in existing DES-017.2.1 first Build or next increment with ALEK capacity reconciliation, and obtain owner actual-time before closing DES-017.2.

## 24 November 2026 — Owner APPROVAL: normal-battle full-turn settlement, ADR-017.2-01

**APPROVED:** Under the selected 1983 Mentzer Basic rule profile, a normally concluded battle is charged as one full ten-minute dungeon turn in total, including the time consumed by its combat rounds, not 600 seconds in addition to those rounds. Example five completed 10-second rounds = 50 seconds; on verified normal battle close, apply additional accounted recovery/cleanup 550 seconds, for total elapsed 600 seconds since battle start. Another genuinely separate ten-minute exploration action advances another 600 seconds (1200 seconds total from battle start). The example 5 rounds + 1 independent exploration turn without settlement = 650 seconds is ONLY a raw technical arithmetic test, not correct normal-battle completion semantics. Timekeeper settlement must be guarded by idempotent verified battle-complete event, only once, no settlement while combat PAUSED/ongoing. Source: Mentzer Basic Player's Manual, printed page 56, PDF page 58 (user's source). Combat lasting over 10 minutes and exceptional pursuit/aborted encounters require explicit later source-backed rule selection, not an unexamined negative adjustment or retroactive reduction.

## 24 November 2026 — World-time extension requested by owner: town, travel, waiting weeks (BON PROPOSAL, not yet owner-approved details)

**Architecture requirement:** Master GameClock is for the entire continuous campaign, not just combat/dungeon turns. A campaign starts in town at a chosen authoritative world-calendar instant; travel, exploration, combat, rest, town activity and downtime all advance the SAME monotonic elapsed game seconds. Returning to town does not reset the clock. Longer periods use validated authorised TimeAdvance commands based on activity's duration; a player declaration alone is not an authoritative mutation.

**Proposed data representation:** canonical integer elapsed_game_seconds and version continue to be the only time authority. Separate calendar_anchor (selected campaign calendar_id, starting world date, starting time-of-day) and calendar definition (days-per-week, month/day structure, leap or festival convention if selected, seconds-per-day where defined) project elapsed seconds into readable day/date, month/year and hour. Calendar format should be ruleset/world-specific, not hardcoded Gregorian. A campaign without a selected calendar displays relative Day N and time-of-day from a defined reference; never silently assign historical real-world date. Clock and world calendar must not be separate advancing sources of truth.

**Proposed event API extension:** Authorised TimeAdvanceRequest \{clock_id, action_id, source_completion_event_id, expected_clock_version, reason_code \[TRAVEL / REST / TOWN_ACTIVITY / DOWNTIME / WAIT / COMBAT_SETTLEMENT / DOMAIN_SPECIFIC\], requested_duration_seconds, rules/profile/source_rule_ref, start location/context, authorised calling domain\}. Trusted Expedition/Adventure/Bookkeeper validates what was actually undertaken and whether it is safe to advance. Timekeeper only validates receipt/version/idempotence and applies accepted delta; never independently concludes that travel took two hours, that a week was safe, or that anyone recovered HP. A 'wait a week' example means 7\*86400=604800 seconds ONLY if this campaign specifies a 7-day, 24-hour week; fantasy calendars may define week differently, so convert via calendar and authorised policy.

**World event checkpoints:** Long-duration advancement must allow dependent subsystems to process due deadlines such as spell expiration, disease/poison progression (only if rule-supported), periodic encounters/travel risks, food/water, changing NPC situations and rest/recuperation. Design supports future event-aware advance to the next due event, process verified events exactly once, then continue until requested target time or PAUSE for Encounter/Rules Referee/player input. Clock publishes immutable TimeAdvance receipts and does NOT implement those specialised mechanics. Do not simply jump 604800s and erase intermediate consequences when an active scheduler/rule says a check is due. For the first Sprint3 clock with NO scheduler, a demo may advance only explicitly authorised intervals with no required intermediate event semantics; arbitrary week skip is NOT yet demonstrated as playable domain behaviour.

**Parallel activity:** Two characters performing concurrent tasks during the same elapsed hour do not each advance the shared campaign clock by one hour; schedule actions against the same world start/end time. More complex split-party timelines remain a future design decision, but one shared world timestamp continues to anchor them.

**Examples (illustrative synthetic activities, not source-backed journey lengths):** Campaign starts Day 1 09:00 in town; verified travel 2h to dungeon arrives Day1 11:00; 5-round normal combat+recovery ends Day1 11:10; three more hours of activity/travel returns Day1 14:10; one 7-day/24h-week downtime completes Day8 14:10 if no intervening blocking event. No real-world clock use.

**Scope decision for Sprint3:** 017.2.1 existing Technical Build remains the minimal shared time primitive (10s completed round, 600s completed exploration turn, now approved normal-battle settlement contract, snapshot/idempotence). World-calendar projection, trusted general long-duration advance workflow, and event-aware scheduling are explicitly retained in DES-017.2 overall architecture but are NOT silently added to COSTA's first Build. BON/ALEK should decide whether a minimal calendar anchor/query seam can fit the approved 2h baseline after reconciling Airtable's inconsistent 0.5h estimate. No duplicate Story or implied scope admission. Detailed world-calendar parameters and general TimeAdvance operation await owner review.

## 24 November 2026 — ADR-017.2-02 OWNER APPROVED: configurable campaign calendar and world-time anchor

**Owner approved BON 's proposed world-time architecture:** AIDM's ONE authoritative master GameClock counts integer elapsed game seconds continuously across starting in town, journeying to and from a dungeon, combat, exploration, later town activity, rest and waits of days or weeks. Domain handoffs NEVER reset or replicate authoritative time. The in-world starting calendar, world date and time-of-day are configured at campaign/adventure creation, not hardcoded to historical Gregorian time or server wall clock. An immutable calendar anchor (world calendar definition/reference + initial world datetime) projects the canonical elapsed seconds into human-readable world date and time. Do not implement a second clock that advances calendar dates independently; only the single elapsed time source moves.

**Design consequences:** World calendar can have distinct month/week structure, festivals or other world-specific dating rules, with unambiguous rules for interpreting a request such as “wait a week.” World date/time read is a projection over elapsed_game_seconds and the anchor; no arbitrary separate date mutation. Future Adventure/Expedition processes certify travel, rest, downtime and town actions and submit authorised typed duration/event advance requests to the same GameClock; time advances are version-checked and idempotent. When scheduled effects, random encounters, healing, supplies or world developments require processing during a long wait, orchestration must process due checkpoints or PAUSE, rather than skip intermediate effects. GameClock does NOT itself adjudicate these game consequences. Concurrent actions over the same world hour cannot each add a full hour again.

**Scope and scheduling:** This approval settles architectural world-time ownership and campaign calendar configurability. It does not authorise full calendar rendering, long-duration skip workflow or scheduler implementation in current Sprint3 DES-017.2.1 first Technical Build. COSTA's first increment remains monotonic integer seconds, verified combat-round and exploration-turn advances, idempotence and approved normal-battle full-turn settlement subject to the Sprint 3 capacity/estimate discrepancy being reconciled by ALEK. Future calendar projection/long-duration scheduling may be decomposed into separate Developer Stories after approval. Parent DES-017.2 Design is In Progress; owner actual time not yet provided.

## 24 November 2026 — ADR-017.2-03 OWNER APPROVED: exceptional combat-time accounting

Owner approves BON's final exception recommendation. In the selected Mentzer Basic rules profile, a normally concluded battle is charged for **at least** one full 600-second dungeon turn _in total including already posted 10-second combat rounds_. If the battle lasts more than 600 seconds, retain the actual elapsed combat seconds and DO NOT add an automatic further 600 seconds. A pursuit/flight chase or an interrupted/aborted battle does NOT automatically trigger the ordinary normal-battle post-combat settlement; account for any completed combat rounds and then for other authorised activities under their specific, later rules. A PAUSED or unfinished round adds no game time until its verified completion, and previously completed rounds remain posted exactly once. This is a project-approved interpretation/implementation policy; do not misattribute the exceptional cases as verbatim Mentzer text. Preserve any source-backed special activity/rest rules for later domain implementation. Never subtract already posted time.

## DES-017.2 FINAL DESIGN CONTRACT v1.0 — BON implementation handoff for existing AIDM-DES-017.2.1

**Ownership:** One GameClock per campaign/session is the only authoritative monotonic integer elapsed_game_seconds source. Domain services (Combat, Expedition, Encounter) produce trusted completion facts. Python GameClock verifies provenance/authorization/version/replay, converts source-profile duration and emits immutable time receipts, but it does NOT decide if an attack, exploration action, chase or rest actually happened. Full Bookkeeper persistence/conditional expiry/world scheduler are future separate Builds. Campaign calendar anchor+configurable world date/time (ADR-017.2-02) is a future projection of this clock, not another mutable clock.

### A. Data contracts

  1. **GameClockState** : clock_id; campaign_id/session_id; elapsed_game_seconds nonnegative int; version nonnegative int; rules_profile_ref + overlay refs as appropriate; completed_event_index and action_id/receipt ledger; active encounter accounting context keyed by encounter_id (start elapsed, verified round ids and elapsed seconds, settlement state). Build can use typed dataclasses and immutable snapshot/restore with no DB or wall-clock calls.
  2. **TimeCommandEnvelope** (trusted service-to-clock): clock_id; caller_service identity/authorization context; action_id; trusted source_event_id; expected_clock_version; rules_profile_ref; correlation_id; command kind; typed domain fields. Strictly reject unknown clock/profile/event, missing authorization, forged completion, invalid duration and replay conflicts; no model or browser direct clock mutation.
  3. **ClockReadSnapshot** : frozen current clock identity, seconds, version and optionally per-encounter read-only accounting projection; read doesn't modify anything.
  4. **ClockAdvanceReceipt** : immutable receipt_id; action_id; trusted event_id; command kind; prior and new elapsed seconds; delta_seconds; prior/new version; encounter_id if applicable; rules profile reference; domain correlation/provenance. A zero-delta valid settlement still receives an auditable, deduplicable receipt; version advances only on accepted new state transition (including successful mark-settled) under chosen implementation.



### B. Small source-constrained Python API

  - **create_clock(campaign_or_session_id, selected_rules_profile)** starts one clock at elapsed 0, version 0; no assumptions about an in-world calendar or real current date.
  - **read_clock(clock_id)** and **snapshot/restore** : exact integers, encounter accounting context and deduplication ledger carried across service handoff. No unverified set_time method.
  - **complete_combat_round(ClockRoundCompleted)** : command needs trusted Engine-verified round completion, encounter_id and round_id, action_id/event_id, expected_version. On first accepted completed round apply the active rules profile's combat_round_seconds=10. On PAUSED/unfinished round or phase transition reject/no time charged. Round id uniqueness scoped per encounter; no double-charge under retransmission.
  - **complete_exploration_turn(ClockExplorationTurnCompleted)** : command needs verified Expedition exploration-turn/action completion, action_id/event_id, expected_version; apply selected profile's dungeon_turn_seconds=600. It is not automatically called merely because combat ends or control returns to Expedition.
  - **settle_combat(ClockCombatSettled)** : only on authorised verified NORMAL battle close and not on PAUSED, unresolved, pursuit or interrupted combat. Use encounter round receipts already present to determine accounted time and the active profile's normal_battle_minimum_seconds=600: \`delta_seconds = max(0, 600 - accounted_combat_seconds)\`. For five rounds 50s → +550s; for 60 rounds 600s → +0s; for 70 rounds 700s → +0s. Do not add a second entire turn; do not count time from an unrelated encounter or another exploration action. Settle once per battle event. More nuanced recovery, multiple interleaved encounters, and timing while characters split are deferred with explicit unsupported/blocked states, not inferred.
  - **handoff_clock(clock_id, snapshot/version)** is a reference transfer/read by Combat/Encounter/Expedition, not a new clock nor an advance. A version-stale request fails safely.



### C. Request processing, ordering and recovery

Before any version check, examine idempotency key: same action_id and exactly identical payload/source event returns the original immutable receipt with no new time; same action_id with changed payload is a typed replay conflict; the same verified completion event under another action_id cannot be double-charged. For new action, require expected_version==current and domain-authorised proof of completion. Commit seconds+version+receipt index atomically in the in-memory first Build. If a client loses a response, it can query the action_id/receipt and replay safely. Snapshot captures both time AND deduplication/encounter-settlement records; restore cannot double-charge; clock cannot go backward except reconstruction of an explicit older isolated test snapshot (not mutation of a live campaign). Any unsynchronised state/index corruption fails closed.

### D. User-approved behaviour versus deferred work

APPROVED and in design: one source-derived duration model, in-world calendar configurable at campaign creation, normal finished battle charged for minimum 600s inclusive, long battles use actual duration, exceptional pursuit/interruption separated, no charges for preflight or PAUSED round. Sprint3 first Technical Build 017.2.1 implements the small clock API and source-backed round/turn/battle-settlement receipt behaviour, within ALEK's confirmed Sprint admission/estimate. World calendar rendering, authenticated generic wait-week/travel/rest operation, intermediate event scheduler, ailment/spell expiry, distant NPC event simulation, world durable storage and Bookkeeper SQL integration remain later separate increments; they are NOT silently included.

### E. Technical Developer acceptance matrix, proposed binding for DES-017.2.1

**ID** | **Input** | **Expected evidence**  
---|---|---  
T01 | New clock; read twice | elapsed=0, version0, no mutation or wallclock dependency  
T02 | Five distinct verified complete_round events | elapsed=50s; exactly one 10s receipt per round; no increment on phases  
T03 | Settle that NORMAL finished battle | additional 550s; total 600s, single receipt; no full-turn double-charge  
T04 | After settled battle, one separate verified explore_turn | total 1200s; separately 5 rounds + independent exploration-turn without settlement yields 650s raw technical arithmetic only  
T05 | Exactly 60 valid completed rounds then settle | 600s + 0s, still auditable one-time settlement  
T06 | More than 60 rounds (e.g., 70), settle | 700s + 0s, no regression, no extra turn  
T07 | PURSUIT or INTERRUPTED/ABORTED battle end | no normal settlement; keep already charged rounds; future activity handling explicitly excluded  
T08 | PAUSED round / preflight blocked | no clock advance; after verified resume completion exactly +10s once; already completed earlier rounds preserved  
T09 | Replay same action id and payload/source event | same original receipt without increment even if current clock version advanced  
T10 | Reused action id with different payload, or same source event id under new id | typed conflict, no clock change  
T11 | Stale expected_version, unauthorised caller, wrong clock/session, invalid source completion | typed validation/rejection, no mutation  
T12 | Snapshot / restore after partially completed battle and after settlement | identical time/receipt ledger; restored replay cannot double-charge or settle again  
T13 | Combat→Encounter→Expedition handoff, and two independent campaigns | same single clock within campaign, unrelated campaigns isolated, no handoff charge  
T14 | Fixed source profile and alternate synthetic profile | durations selected from configured rules/overlay source; no accidental global hardcoding or fabricated published rules  
T15 | Run pre-existing canonical 3v3 Combat tests | regression unchanged; developer records full SHA/test receipt and updates Engineering Standards  
  
### F. Final planning gate

**ALEK estimate discrepancy remains unresolved:** owner-approved Sprint3 baseline v1.4 (OneNote) allocates 2.00h COSTA to DES-017.2.1; current Airtable Estimate field says 0.50h. BON must NOT overwrite that value or silently change Sprint. Prior to COSTA coding ALEK should reconcile planning fields, discuss whether 15 tests and battle-settlement command fit authorised time and obtain any necessary scope/re-estimate decision. Existing DES-017.2.1 remains Technical Build, no independent BON Functional UAT; developer TEST→Complete/ALEK (plus Engineering Standards). BON Design Story DES-017.2 is in progress until owner confirms actual time; architecture approval is not acceptance that COSTA has implemented or tested anything.

## 24 November 2026 — BON Design Story complete

The owner confirmed an actual time of **0.50 hours (30 minutes)** for AIDM-DES-017.2, versus the 1.00-hour estimate. Airtable stage was set to **Complete** , with 0.50 hours under estimate. Approved ADR-017.2-01, -02 and -03 and the existing child 017.2.1 final Technical Build contract with 15 acceptance tests are recorded above. This Design closure does not mark COSTA Build 017.2.1 implemented or tested; ALEK must still reconcile the current 0.50-hour Airtable Build estimate against 2.00 hours in the approved Sprint 3 v1.4 baseline before COSTA begins.
