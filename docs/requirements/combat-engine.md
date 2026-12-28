---
title: "AIDM — Combat Engine Requirements Specification"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-17T14:24:30.703Z"
updated: "2026-11-17T14:24:30.703Z"
---

**AI Dungeon Master — Combat Engine Requirements Specification**

**Document ID:** AIDM-REQ-COMBAT-001

**Version:** 0.1 — Requirements baseline for design

**Date:** 24 October 2026

**Sponsor / Product Owner:** Project owner

**Programme coordination:** ALEK

**Requirements and technical design lead:** BONNIE (BON)

**Status:** Proposed; subject to rulebook reconciliation and owner approval. This is the October 2026 baseline; Airtable, the later design documents and accepted code show what was built.

**1. Executive summary**

Build the **first executable vertical slice** of the AI Dungeon Master (AIDM) platform from the inside out: a repeatable, persistent, rules-faithful combat encounter. The product is primarily a personal way to play classic Dungeons & Dragons, and secondarily a practical software/AI-engineering learning project intended for a substantial GitHub repository.

The combat engine should **work with scripted decisions and no LLM at all**. An AI decision layer can then be connected to interpret natural-language player intentions and propose enemy/group intentions at the appropriate decision points. Python application logic controls combat sequencing; deterministic rules services resolve procedures; persistent state and an event history record what actually occurred. Narration may embellish the account but may never change authoritative game facts.

**Non-negotiable:** Gameplay follows the owner's identified **Mentzer Basic Player 's Manual and DM Rulebook**, plus only expressly approved, versioned house rules. More sophisticated software must not create more complicated D&D mechanics.

**2. Project context and rationale**

The wider AIDM vision includes exploration, combat, character sheets, DM utilities, artwork, dungeon/rules/character builders, town and war room. This specification addresses **combat only** , with clean input/output interfaces for future exploration and post-encounter workflows. B1 _In Search of the Unknown_ is still being played; its closed module must **not be opened, ingested, or used as a design oracle** before the owner completes it. Use synthetic encounters and owner-approved information for development.

The owner has reviewed the Basic kit and inventoried many rulebook tables. Certain entries (including monster and attack/hit tables) remain to be incorporated. BON must reconcile the inventory with the books before asserting comprehensive rule coverage. Do not fabricate missing rules or table values.

**3. Goals, deliverables and success definition**

**3.1 Product goals**

  - **G-01 — Rules fidelity:** Execute supported combat procedures exactly as specified by the approved rules corpus.
  - **G-02 — Clear intelligence boundary:** LLMs choose or interpret intended actions; game services validate and execute them.
  - **G-03 — Persistent truth:** Party, opponent, environment and encounter state remain consistent before, during and after combat.
  - **G-04 — Historical accountability:** Every meaningful action and state change can be inspected after the encounter.
  - **G-05 — Replaceable AI:** The same combat engine works with human-entered, scripted and AI-produced intentions.
  - **G-06 — Incremental integration:** Later exploration screens, character sheets, rules reference and narrator can connect without rewriting combat mechanics.
  - **G-07 — Engineering education:** Make the architecture testable, observable, documented and suitable for a public codebase with non-proprietary sample data.



**3.2 First demonstrable outcome**

From a Python command-line or minimal developer harness, load two or more party members and an opposing group into a defined environment; begin an encounter; advance through the **rulebook-verified combat sequence** ; interpret or enter actions; resolve legal procedures including required group morale checks; persist HP/resource/status changes; stop and resume; finish combat; and produce a structured event log and human-readable encounter recap.

The demonstration must also run with **scripted intentions and AI disabled**. This is not a claim that every Basic combat ability is implemented in v0.1; unsupported mechanics must be declared openly.

**4. Scope and priorities**

Priority key: **P0** first executable slice, **P1** complete the normal Basic combat domain, **P2** later integration.

**4.1 In scope**

**Priority** | **Capability**  
---|---  
P0 | Manually configured encounter setup and preflight validation  
P0 | Reference to existing persistent characters and instantiated monsters  
P0 | Authoritative HP, relevant equipment, conditions, environment, round and phase state  
P0 | Combat phase controller derived explicitly from the owner's Mentzer rules  
P0 | Scripted/player-entered intentions and legal-action validation  
P0 | Basic supported attack, hit determination, damage, initiative and other required core procedures  
P0 | Group-based monster morale at the book-prescribed trigger(s), **not individual invented morale**  
P0 | Structured dice results, event ledger, traceability and safe encounter closeout  
P0 | Pause/resume at a well-defined phase boundary and deterministic replay of logged outcomes  
P0 | Test harness and automatic rules tests  
P1 | AI player-intent interpretation and monster/group-intent proposal  
P1 | Supported missile, spell, saving throw, movement, retreat and special-rule paths as confirmed by the books  
P1 | Narration based strictly on resolved game events  
P1 | More detailed positioning, lighting and terrain adjudication where mechanics depend on them  
P2 | Integration with exploration/encounter detection and discovered-map state  
P2 | GUI combat screen, character sheet and art gallery integration  
P2 | Full post-encounter treasure/XP and broader campaign consequences  
  
The sequencing of P0/P1 is a proposed delivery order for BON to assess. **A feature is not described as rules-complete when its applicable mechanics are unsupported.**

**4.2 Explicitly out of scope for first slice**

Full dungeon map import; automatic encounter discovery; town, war room or campaign economy; autonomous multi-agent monster simulations; individual monster morale or invented loyalty/fear scores; new game mechanics; persistent background-thinking NPCs; general-purpose adventure narration; visual combat map as a prerequisite; multiplayer; and any direct link to work/Citi infrastructure.

**5. Non-negotiable design constraints**

  - **C-01 Rules authority:** The specific Mentzer Basic books, with page/section references, are authoritative; approved house rules override named source rules only where explicitly recorded.
  - **C-02 No invented mechanics:** No free-form LLM response may create a modifier, dice procedure, extra morale roll, condition or combat option not supported by that authority.
  - **C-03 Group morale:** Resolve morale for the applicable monster group(s) as required by the rulebook. “One group check” does **not** mean only one check in an entire encounter; timing/frequency come from the book.
  - **C-04 Deterministic execution:** Once intentions and random outcomes are supplied, mechanics are code- and data-driven.
  - **C-05 One source of truth:** Combat must not maintain a separately authoritative HP/inventory value that diverges from the character/creature state service.
  - **C-06 Knowledge limits:** Player-facing narration and each monster's decision context must not reveal information those participants do not possess.
  - **C-07 No silent gap filling:** Missing rules, unsupported actions and inconsistent source data trigger visible exceptions or explicit adjudication; not improvisation disguised as a rule.
  - **C-08 Project-agent distinction:** ALEK, BON and future developer conversations manage the software project. They are **not** runtime combat agents.
  - **C-09 No source leakage:** Commercial rulebook and module content is private unless its publication is licensed; a public GitHub repo contains original or redistributable examples only.



**6. Actors and permissions**

**Actor/component** | **Allowed responsibilities** | **Not allowed**  
---|---|---  
Human player | Give intentions, inspect permitted state, confirm ambiguities, pause/review | Unauthorised modification of hidden encounter facts  
Combat orchestrator (Python) | Hold the phase cursor, request actions, call services, manage transitions | Invent a rule or overwrite history invisibly  
Intent interpreter (LLM/adapter) | Convert player prose into a typed action proposal and flag uncertainty | Roll dice, resolve hits, silently choose for the player  
Monster decision component (LLM/adapter) | Propose opponent/group intentions using allowed situation context | Access unavailable party secrets; decide attack success; create extra morale systems  
Rules engine / dice engine | Determine applicability and mechanical results under encoded rules | Generate creative interpretation outside encoded authority  
Rules referee (optional later) | Cite source-backed interpretations of genuinely ambiguous cases | Introduce new rules or silently change game state  
Narrator (optional) | Retell verified events in consistent tone | Add factual effects, treasures, discoveries, dialogue commitments or statuses  
Owner/debug operator | Load fixtures, inspect full logs, approve house rules and explicit corrections | Silently amend prior history without audit entry  
  
**7. Rules corpus and configuration requirements**

**RUL-01** Every implemented rule must have an immutable rule identifier, label, source book/section/page, edition/variant, category, rule type and validation status.

**RUL-02** Store numerical lookup data needed for supported actions (e.g., class or monster attack/hit tables, weapon damage, saves, monster entries, morale, initiative modifiers only where applicable) as validated reference data or executable rule definitions. Identify the actual contents from the owner's inventory and books.

**RUL-03** Record the procedural sequence including prerequisites, timing, conditional branches and permitted decisions. BON must produce a _source-cited combat procedure matrix_ before code is declared compliant.

**RUL-04** House rules must specify identifier, rationale, original rule affected, exact override, effective version, approval date and tests. Never infer a house rule from an AI preference.

**RUL-05** The rule configuration used to begin an encounter must be recorded with the encounter. Changes in rule versions do not silently alter an in-progress or historical encounter.

**RUL-06** An unsupported feature must be represented as **unsupported** and either halt its execution path or request explicit adjudication. Document the difference between unsupported, ambiguous and invalid actions.

**RUL-07** A rules coverage register tracks each table/procedure as inventoried, modelled, tested or deferred. No copyrighted book transcription is required for public examples.

**8. Encounter lifecycle: functional requirements**

**8.1 Setup — before combat starts**

**ENC-01** Create a unique encounter identifier and link to the current campaign/session, if any; otherwise use a stand-alone test fixture.

**ENC-02** Load party participants from authoritative character records (or test equivalents), with ID, class/level and derived combat values, current/max HP, equipment/weapons/ammunition, spells/resources where relevant, statuses and available actions.

**ENC-03** Load opponent instances with monster type/reference, encounter grouping, hit points, attack and defence values, behaviour-relevant known information, special abilities if supported, and any rulebook-prescribed morale data.

**ENC-04** Establish environment: location reference, geometry or abstract distance sufficient for supported actions, terrain constraints, lighting/visibility, current game time, surprise/awareness inputs where relevant, and environmental effects.

**ENC-05** Capture the exact rules configuration and any house-rule overrides, and the currently supported mechanic set.

**ENC-06** Validate missing values, conflicting state, illegal actor IDs, unsupported monster abilities and environment information insufficient to resolve requested actions. Do not begin a rules-inaccurate encounter by defaulting required values silently.

**ENC-07** Store an initial snapshot (or reproducible starting state) and log an EncounterStarted event.

**8.2 Combat round and phase control**

**SEQ-01** Implement an explicit phase/state controller. Its states and transitions must be mapped to the owner's **verified Mentzer sequence** , not the illustrative stages in this document.

**SEQ-02** At each decision point, the orchestrator requests the correct actor intentions at the time required by the rules. The proposed “start-of-round intentions” approach is a design hypothesis; precise timing, declarations, surprise, initiative and side order require rulebook confirmation.

**SEQ-03** Track the current round, current phase, side or actor entitled to act, pending decisions and unresolved effects. Prevent skipping or repeating a phase accidentally.

**SEQ-04** Normalised proposed actions must pass identity, availability, targeting, resource, position, timing and rule applicability checks before execution.

**SEQ-05** Resolve mechanical actions via discrete operations and reference data; never take hit/miss, damage, dice, morale or saving-throw outcomes from an LLM's narrative.

**SEQ-06** Apply rule-specific effects at the proper instant. For example, a combatant rendered unable to act cannot act later if the applicable sequence disallows it. These timings must be derived from the source books.

**SEQ-07** Morale is invoked only when prescribed triggers and conditions hold and applied at the applicable **group level**. Record whether a check was due, performed and its consequences; do not implement fictional individual morale scores.

**SEQ-08** The system must manage round advancement, victory/defeat, retreat/surrender and any other recognised encounter-ending condition without manufacturing extra mechanical rules.

**SEQ-09** Unexpected or unsupported actions enter an explicit adjudication path; do not bypass legality checks merely because an LLM expresses confidence.

**8.3 Closeout and handback**

**END-01** Closeout produces an encounter outcome, final authoritative participants' state, resource-use and casualty records, in-world time progression and a durable event ledger.

**END-02** Closeout must be idempotent: retrying after a crash must not apply HP loss, spell expenditure, rewards or state changes a second time.

**END-03** Treasure, XP, pursuit, lasting consequences and return-to-exploration handoff use explicitly modelled rules; if not yet implemented, create pending post-encounter tasks rather than guess.

**END-04** Preserve a human-readable summary derived from resolved events, distinct from the mechanical ledger.

**9. Proposed minimum domain information (conceptual, not a database schema)**

BON should refine these **logical records** and cardinalities; storage technology and normalisation remain design decisions.

  - **RulesetVersion:** base edition, referenced house-rule set, enabled mechanics, source/provenance.
  - **Character / CreatureInstance:** persistent identity; static stats; current mutable status and resources; link to type/reference.
  - **Party / EncounterSide / CombatantMembership:** who participates and on which side/group; group morale is linked to appropriate encounter grouping.
  - **Encounter:** ID, session/campaign, status, start/end time, outcome and ruleset version.
  - **EnvironmentSnapshot:** geography/distances, lighting, visibility, terrain and other currently relevant environmental facts.
  - **Round / PhaseCursor:** current procedure state and pending intent/action checkpoints.
  - **Intent:** actor or side, literal source statement, structured action proposal, targets, arguments, origin and validity status.
  - **ActionResolution:** executable rule operation, input state references, dice results, rule ID, changes and outcome.
  - **Event:** immutable sequence number, timestamp, encounter ID, event type, source/correlation ID, involved entities, rule provenance and state effects.
  - **EncounterSummary:** short human-facing reconstruction derived from completed events.
  - **Adjudication / Correction:** exception, decision authority, reason and link to corrective event (never overwrite old history silently).



A character may have multiple encounters over its lifetime; the encounter keeps the starting snapshot and logs actual mutations while the authoritative character service retains current state. BON should decide whether an event-sourced store is warranted or whether transactionally consistent state tables plus an append-only event log provide adequate v0.1 guarantees.

**10. AI decision requirements and contracts**

**AI-01** Provide interchangeable ScriptedIntentProvider, HumanIntentProvider and LLMIntentProvider behind the same contract. The engine may not depend on model-specific formatting.

**AI-02** AI input is generated from an **allowlisted context builder** , not unrestricted access to the database or the complete chat transcript. Include only the character/group's relevant knowledge, supported actions, current rules/environment and phase.

**AI-03** Player-intent interpretation returns a structured proposal: source message; actor(s); requested action type; target(s); parameters; unresolved ambiguities. The model must preserve player agency and seek clarification if needed.

**AI-04** Monster/group intentions return structured proposed actions at the permitted decision point. Ordinary monsters remain individual combatant records but need not have separate agents or independently simulated morale.

**AI-05** Every proposal is subject to code-based validation. Reject or request correction for unknown IDs, impossible targets, nonexistent resources, unsupported moves, rule conflicts and disallowed phases.

**AI-06** AI outputs do not directly modify the database. Only validated application commands can produce state changes and events.

**AI-07** Failed or unavailable model responses have bounded retries or a manual/scripted fallback. A model failure must not corrupt an encounter or advance a phase without a valid action.

**AI-08** Record the model/provider version, prompt template version, call identifier, permitted context reference, structured result, validation status, token usage and latency where available. Keep secrets and copyrighted source excerpts out of exported diagnostic logs.

**AI-09** No requirement to spawn an agent per monster. An optional later experiment may compare a single monster controller with specialist delegation **without changing gameplay mechanics**.

**11. State, persistence, history and memory**

**MEM-01** Maintain an authoritative mutable state for each ongoing character/creature, including HP and relevant resources. Changes execute atomically with appropriate event records.

**MEM-02** Preserve each encounter's start state, ordered decisions, rolls, rules consulted, actual effects and closeout state. Retain failed and rejected proposals in diagnostic history where useful, but distinguish them from actions that actually happened.

**MEM-03** Log random results. A recorded run can be reproduced without new dice rolls or new AI decisions; optional seeded randomness is additional assurance, not a replacement for recorded outcomes.

**MEM-04** Support save/pause and restart at a defined phase boundary without losing pending action state or repeating already committed operations.

**MEM-05** Provide read-only history queries by encounter, round, participant, rule and event type; permit a concise narrative recap derived from the history.

**MEM-06** Corrections/overrides require an audit event with actor, reason, before/after values, and approval path. For v0.1 the owner can be the approving authority.

**MEM-07** Keep the objective event record separate from an LLM-generated interpretation or summary. Later campaign memory may retrieve facts but cannot replace the ledger.

**MEM-08** Persist rule/configuration and relevant starting-state version identifiers so historical outcomes remain interpretable after data/models change.

**12. Narration and presentation**

**NAR-01 (P1)** Narration receives verified result events and permitted descriptions; it does not determine mechanics.

**NAR-02** Narrative continuity should be produced from history and supplied context. A separate Narrator Agent is **optional** , to be justified by testing; not required for v0.1.

**NAR-03** Narration cannot invent wounds, tactical movement, items, treasure, promises, deaths, discoveries or mechanical effects absent from events.

**NAR-04** The first user interface may be a Python CLI/harness displaying phase, combatants, legal choices, dice outcomes, narration and audit trail. UI is replaceable; no browser required to validate the core engine.

**NAR-05** Future GUI consumers must use published service interfaces rather than read/write combat state directly.

**13. Non-functional engineering requirements**

  - **NFR-01 Testability:** All deterministic mechanics are unit-testable without network or LLM credentials. Use fixed dice/mock results to cover branches.
  - **NFR-02 Reliability:** Validate inputs before changes; apply state transition and event logging consistently; support crash-safe replay/resume and idempotent closeout.
  - **NFR-03 Observability:** Log encounter/round/phase and trace IDs, rule IDs, tool calls, failures, retries, LLM costs and latency with clear separation of decisions and executed effects.
  - **NFR-04 Security:** API keys via secure configuration; no credentials in Git; least-privilege service interfaces; controlled full-DM versus player/monster views.
  - **NFR-05 Reusability:** Business logic is independent of CLI, web UI and any particular LLM provider.
  - **NFR-06 Maintainability:** Typed command/result contracts, small procedures, migration/version strategy, documented rule citations and a reproducible test fixture suite.
  - **NFR-07 Cost:** LLM calls only at necessary decision/interpretation points; instrument actual calls and tokens before fixing spending targets.
  - **NFR-08 Publication boundary:** Do not expose commercial books, module secrets or workplace code/data through the public repository. Publish original fixtures and architectural documentation.
  - **NFR-09 Performance:** Deterministic actions should be responsive locally; benchmark before setting an artificial latency SLO. AI latency should not block persistence of previous verified events.



**14. Verification and acceptance criteria**

BON should turn these into test cases traceable to rule IDs and exact source pages. Test data below are scenarios, **not assertions of unverified Mentzer dice numbers or sequencing**.

**ID** | **Acceptance scenario** | **Pass condition**  
---|---|---  
AC-01 | Initialise synthetic encounter with party, two monsters and environment | All mandatory inputs validated, starting state and encounter ID persisted  
AC-02 | Complete encounter with scripted intentions and no API credentials | Whole supported sequence executes, closes and yields correct final state/events  
AC-03 | Test fixed dice for hit/miss and damage | Outcomes match independently transcribed and approved book rules/tables  
AC-04 | Trigger a prescribed monster-group morale situation | Correct group-level check at book-required timing; no per-monster invented morale  
AC-05 | Attempt illegal or out-of-phase action | Action rejected or clarification requested, with no unlogged state mutation  
AC-06 | Stop and resume after a committed phase | No roll/action applied twice; cursor, state and events preserved  
AC-07 | Process an encounter closeout twice | No duplicate state changes, awards or events that represent the same committed outcome  
AC-08 | Replay encounter from starting facts and recorded decisions/outcomes | Same final state and mechanically relevant event sequence  
AC-09 | Submit natural-language command through LLM interpreter | Valid typed action or explicit ambiguity; never free-text mutation  
AC-10 | Invoke monster LLM decision | Action limited to available monster knowledge and validated by engine  
AC-11 | Use an unsupported spell/ability or missing lookup | Explicit unsupported/adjudication status; no fabricated rule or success result  
AC-12 | Render summary / optional narration | Summary agrees with ledger; no invented game-state changes  
AC-13 | Update persistent party HP/equipment through encounter | Character state reflects committed effects and survives a fresh application load  
AC-14 | Query historical action, round and dice roll | Exact source event, rule reference and resulting state delta recoverable  
AC-15 | House rule overrides a named base rule | Rule selection and recorded ruleset version are correct and testable  
  
**Definition of done for v0.1:** AC-01–08 and AC-11, AC-13–14 pass for all mechanics declared supported; rules sources are documented; there is a working no-LLM command-line demonstration; no mechanics are falsely represented as supported. AC-09–10 and AC-12/15 can be added at the explicitly agreed next stage, unless BON recommends adjusting the order. “Complete Basic combat” is a later milestone and requires the broader rule coverage matrix.

**15. Delivery sequence proposed for BON and future developers**

**Stage 0 — Requirements and source reconciliation**

  1. Receive the owner's table/rules inventory and approved house-rule list.
  2. Catalogue missing monster, attack/hit and other required tables.
  3. Build a rule-source matrix and exact Mentzer combat procedure/decision sequence.
  4. Define supported first-fixture combat features and explicit exclusions.



**Exit artifact:** signed-off source matrix, requirements traceability and sample encounter fixture.

**Stage 1 — Rules and deterministic combat kernel**

  1. Define typed combat actions, reference-data contract and phase controller.
  2. Implement dice/lookup and rule procedure interfaces.
  3. Implement scripted intent source, validated state transitions, event logging and tests.
  4. Complete an encounter with no AI and demonstrate closeout and replay/resume.



**Exit artifact:** executable CLI combat encounter and passing core acceptance suite.

**Stage 2 — AI at bounded decision points**

  1. Add player-intent interpreter; generate typed proposals.
  2. Add monster/group-intent decision component; scope knowledge appropriately.
  3. Validate every AI proposal; log usage, cost, errors and invalid proposals.
  4. Compare AI decisions with scripted baseline scenarios.



**Exit artifact:** AI-assisted encounter using unchanged deterministic mechanics.

**Stage 3 — Expand combat coverage and narrative layer**

  1. Complete additional Basic combat procedures and reference tables.
  2. Add spell/special ability/environment paths with tests.
  3. Add optional event-grounded narration and further continuity experiments.
  4. Prepare API contract for future exploration, GUI and post-encounter integration.



**Exit artifact:** broader rules coverage with explicit remaining gaps and stable integration contracts.

**16. Decisions BON must own or bring back for approval**

  1. Exact book editions, source-page catalogue, and priority of the owner's extracted tables.
  2. Correct Mentzer phase order, action declaration timing and relevant interrupt conditions.
  3. What counts as the **minimum first executable encounter** , without claiming unsupported rules are implemented.
  4. State storage design: authoritative character tables, encounter snapshots, append-only log, or fuller event sourcing; consistency and rollback semantics.
  5. Action/intent schemas, rule-execution API and approach to source-traceable rule configuration.
  6. How to represent group/side membership and group morale under the actual book rules.
  7. Environmental granularity for initial melee test versus later movement/visibility.
  8. Model choices, JSON/typed outputs and permissions for AI adapters when Stage 2 begins.
  9. Whether a narrator is a formatter, DM responsibility or separate agent, evaluated only after a reliable event ledger exists.
  10. Public GitHub licensing/data boundaries, fixture ownership and repository layout.



**17. Inputs and handoff requested from the product owner**

  - The rule/table inventory already extracted from the Mentzer Basic kit, including any source-page references.
  - Clear list of approved house rules, plus unresolved candidate rules labelled _not approved_.
  - Confirmation of the Basic Player's Manual and DM Rulebook editions used.
  - Character-record format and any existing personal database elements that BON may reuse.
  - A small **synthetic** encounter: e.g., two PCs and two ordinary monsters with explicit gear, HP and simple environment; not unpublished B1 module information.
  - Decisions on the first set of supported mechanics and any open adjudication questions.



**18. Formal handoff to BONNIE**

**BONNIE 's immediate assignment:** Turn this product-level requirements baseline into (a) a source-verified Mentzer combat sequence, (b) a logical information model, (c) a component/API design, (d) the rules/table coverage matrix, and (e) a staged development backlog with testable acceptance criteria. **Do not begin by designing the entire AIDM platform.** Begin with a self-contained, deterministic encounter that can later accept AI intentions and be embedded in the broader game.

**Approval gate:** ALEK and the project owner review BON's Stage 0 deliverables before assigning implementation to the developer agents.

## 29 November 2026 — AIDM-DES-001.7.14 implementation addendum

Monster attacks: encounter actor supplies its Hit Dice expression; defender effective AC comes from existing deterministic provider. Normalize the HD into the printed 14-band chart; use the immutable approved 224-cell versioned Rules.MonsterHitRoll snapshot (AC -6 through 9). The deterministic engine consumes this value before applying its existing modifiers and d20. Character attack rules are unchanged; COSTA owns contextual modifiers. No species lookup or SQL in Combat/browser, no LLM hit calculation.

Trusted bootstrap uses an exact parameterized read and requires a complete Active/Approved version and consistent source metadata. A missing or invalid configured chart fails closed. Original synthetic harness has a separate TEST_ONLY chart; B1 requires an approved chart plus independent encounter gates. BON independently verifies notation, all 224 printed values, source edition/page and actual PEQUOD reader access before ALEK acceptance. No live deployment, approval or B1 activation asserted.

Code-coupled details: [DES-001.7.14 reference contract](../MONSTER_HIT_CHART_DES_001_7_14.md).

### DES-001.7.14 — BON U03 remediation (29 November 2026)

Independent BON review identified the Mentzer Basic Dungeon Masters Rulebook first printing May 1983, p49 chart, with p24 asterisk special-ability/XP annotations. Lookup now accepts contiguous trailing asterisks on otherwise valid HD expressions; only the local normalization text is changed. Preserve source HitDiceText verbatim in the monster profile, encounter actor and definition snapshot; do not waive any separate special-ability capability checks. No changes to chart values, character rules, modifiers or approval status. BON independent retest and live PEQUOD proof remain required. Developer patch: [61a69725](https://github.com/glade90/aidm/commit/61a697259bd6d5c0e6b701b23782e40985a1a76b).
