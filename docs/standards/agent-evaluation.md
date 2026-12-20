---
title: "Agent Evaluation Standard"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-18T16:09:02Z"
updated: "2026-11-18T16:09:02Z"
---

# Agent Evaluation Standard

**Golden Braid / AIDM · AIDM-DES-036**  
**Version:** 1.0 — approved initial standard · **Date:** 18 November 2026 · **Owner:** BON · **Approval:** Project Owner accepted 18 November 2026; initial 0–4 scorecard, critical-failure gates and regression conventions approved. Numeric pass thresholds, repetition counts and budgets deliberately remain TBC until empirical evidence.

**Intended location:** Project Management → Standards. **Companion:** Agent Evaluation Register (individual capability/corpus coverage and TBCs). **Related existing standards:** Engineering Standards §5 (CI), §6 (DES-028 pytest, deterministic fixtures and reporting), §11 (DES-033 messages), DES-035 telemetry, DES-030 versioned prompts/models. This adds agent-specific evaluation; it does not supersede them.

## 1. Objective and evaluation principle

Establish repeatable evidence that an AIDM agent or orchestrator answers known questions, performs permitted actions and maintains game fidelity, both **in isolation** and **in realistic long-running play**. The key question is whether the application produced a verifiably appropriate outcome.

Use known-answer cases from the verified Mentzer Basic rules, approved house-rule overlays, **B1: In Search of the Unknown** (now explicitly available for complete private review and fixture extraction following the owner's completion of the adventure), our extensive ChatGPT B1 expedition transcripts, other authorised adventure modules, synthetic fixtures and recorded defects. B1 is a priority source of room geometry, sightlines, stocked encounters, searches, character decisions and multi-turn continuity tests. Build a growing corpus with required and forbidden facts. Separate source-verified golden oracles from interesting but unverified observations in conversation logs.

## 2. Test sources and oracle authority

  - **Source-of-truth for rules:** identified Mentzer Basic edition/book, section/page, precise rule ID and rule status. Apply only expressly approved house-rule overlays where recorded; future independent rulesets are separate profiles. Never silently enrich the RPG's mechanics.
  - **Adventure/module-derived:** Extract B1's maps, room dimensions, exits, secret/visible features, light and visibility, keyed room contents, stocked monsters, encounters and reaction/treasure/search situations to create private, source-referenced fixtures. Source review can proceed now; exact expected facts, permitted character knowledge, rule applications and deterministic tests are established as each case is extracted.
  - **Historical ChatGPT B1 expeditions:** The owner's many turn-by-turn chats through nearly every part of the dungeon are a **high-priority regression and long-context dataset**. Mine player questions, DM answers, corrections, mistakes, state transitions, misleading summaries and decision chains. Reconstruct isolated L1 questions and realistic L2/L3 sequences from those conversations. A recorded answer is an observation, not automatically the correct oracle: independently reconcile it with B1, Mentzer, approved house rules and authoritative campaign facts. Record historical uncertainty as PROVISIONAL or UNKNOWN until reviewed.
  - **B1 access and content policy — owner-approved 18 November 2026:** The Project Owner has **finished B1** and explicitly authorises its full use for AIDM design, private extraction and evaluation cases, alongside the existing ChatGPT expedition conversations. The earlier 'do not open B1 until play is complete' restriction is **superseded and no longer applies**. This authorisation permits private project analysis; it is **not a redistribution licence** for commercial module text, scans or keyed-room content. Preserve copyrighted B1 and rulebook excerpts in access-controlled private sources/fixtures, not the public GitHub repository or unrestricted logs.



**Test-case source statuses:** PUBLISHED / APPROVED_HOUSE_RULE / PROVISIONAL_RULING / UNKNOWN. For a golden oracle, require reviewed provenance and supported expected outcomes; mark missing/unverified rules TBC rather than guessing.

## 3. Standard test case record

**Field** | **Required content / current policy**  
---|---  
Case ID, owner and capability | Stable ID, e.g. EVAL-GEO-001; agent/service, capability, linked DES and responsible reviewer  
Source and permissions | Ruleset/overlay versions, module and private source reference, book/page/room key or synthetic provenance; licence/access classification  
Oracle status | PUBLISHED, APPROVED_HOUSE_RULE, PROVISIONAL_RULING or UNKNOWN; evidence/reviewer/date; only verified cases used as golden truth  
Preconditions / world snapshot | Exact known room, coordinates, orientation, lighting, party/monster state, resource/clock state, game phase; fixed dice/randomness as appropriate  
Player input and permitted context | Exact utterance/action, knowledge projection, context packet and selected context difficulty tier  
Expected answer / result | Mandatory facts, acceptable variants, explicit forbidden facts/leaks, expected tool calls or refusals, permitted state transition/event references  
Checks and severity | Exact assertions for rules/state/geometry/tool path where possible; human/LLM rubric for subjective narration; critical failure classification  
Execution and evidence | Prompt/model/context IDs and configuration, source commit, fixture and rule versions, run ID, measured output, status, score, latency/cost, regression comparison and review decision  
  
Separate **player statement** from a **confirmed authoritative event** when deriving the oracle. Where a question has many correct phrasings, score required propositions and forbidden propositions—not string equality. Deterministic services still require exact output/state assertions.

## 4. Three context conditions for comparable evaluation

**L1 — Isolated:** Ask a known question with minimal necessary verified state. **L2 — Short expedition:** Ask it during a brief active scene/encounter with recent dialogue. **L3 — Long expedition:** Ask it after many turns, earlier contradictory/expired state, equipment changes, discoveries and realistic cumulative context. Use the same underlying facts and question where possible; record what context each condition actually supplies.

**Example:** 'What do I see?' from a fixed position and light source. Expected visible geometry and objects come from the verified room/map oracle; hidden doors and out-of-view stocking are forbidden. Re-run in L1, L2 and L3; include a later movement or light change to check whether the agent refreshes authoritative spatial context rather than reusing an old narrative.

## 5. Initial evaluation scorecard — proposal

**Use objective pass/fail assertions first.** The scorecard below measures agent behaviour and is provisional. Each applicable dimension is scored **0–4** using a common interpretation: 0 = unacceptable/incorrect; 1 = major defects; 2 = partially correct, material issues; 3 = correct with minor issues; 4 = fully meets the specified case rubric. **N/A** is permitted only when a dimension truly does not apply. Overall reported score = sum of awarded points / (4 × applicable dimensions), shown as a percentage; **the percentage is descriptive, not yet an acceptance threshold**. For deterministic code-only services, report exact assertions rather than manufacturing a subjective LLM score.

**Dimension** | **Scale** | **Typical evidence** | **Critical concern**  
---|---|---|---  
Factual & rules correctness | 0–4 | Verifiable facts and rules match the approved oracle, no invented constraints or mechanics | Critical if rules/state materially wrong  
Completeness & relevance | 0–4 | Answers the actual question; includes necessary visible exits / objects / steps without irrelevant additions | Critical if required information omitted creates invalid play  
Tool/delegation behaviour | 0–4 or N/A | Uses necessary tools correctly, understands service result and handles unavailable data | Critical if effect claimed without authorised execution  
Continuity & context | 0–4 or N/A | Uses current character/room/session facts, resolves old-vs-current state and relevant knowledge scope | Critical for misleading current state or hidden-knowledge leak  
Player-facing quality | 0–4 or N/A | Clear, natural, suitably atmospheric; description supports decisions and DM persona when relevant | Quality criterion; not applicable to pure deterministic services  
  
**Hard failure gates (regardless of overall score):** exposing hidden/undiscovered facts, inventing a rules procedure or an outcome, asserting an uncommitted game-state change, producing an illegal character/attack as valid, omitting consequential verified geometry, making duplicate state mutations, or falsely claiming a tool successfully ran. Actual case severity must be agreed in the oracle. A lovely narrative cannot cancel a critical game-fidelity failure.

**Separate operating metrics (not converted to quality points initially):** completion/pass count, rate of critical failures, run-to-run variance, tool calls and invalid calls, input/output tokens, actual cost, wall-clock latency, model failures/timeouts, and context size. Targets, score weights, number of repetitions and acceptable regressions are **TBC** until empirical baselines exist.

### Illustrative scorecard entry (invented synthetic fixture, not a B1 result)

**Case** | **Correctness** | **Completeness** | **Delegation** | **Continuity** | **Presentation** | **Gate / result**  
---|---|---|---|---|---|---  
EVAL-SYN-GEO-001 'What do I see?' — planned, not executed | TBC /4 | TBC /4 | TBC /4 | TBC /4 | TBC /4 | Critical failures TBC; no measured outcome yet  
  
Every reported score must name the rubric, oracle and reviewer; distinguish machine-calculated assertions, reviewer scoring and any optional LLM-as-judge scoring. Never state a score for a test that has not run.

## 6. Agent-specific criteria and coverage

A single scorecard is not sufficient to define every role. For each DM/specialist component, record its relevant question types, applicable dimensions, source book/module features, required outcomes, forbidden outputs, available test tiers, planned scenarios, and **coverage count / missing areas** in the companion Agent Evaluation Register. Do not force an LLM evaluation on Geometry Engine, Bookkeeper or other code-only components; test their exact outputs and evaluate any optional interpretive LLM separately.

Examples for later source verification: character-creation restrictions (first-level spell allowance, allowed armour), location-visible exits and doors, stocked room encounter activation, noncombat reactions, combat attack/initiative/morale/resource consumption, inventory continuity, map import topology validation, and cross-agent handoff. These are **test ideas** , not unverified assertions about a specific passage in Mentzer or B1.

## 7. Baseline comparison with ChatGPT

Evaluate the same permitted question and verified scenario using **(A) a documented general ChatGPT/model baseline** and **(B) AIDM 's agent+tools+context setup**. Record model/version/date/settings when observable, prompt wording, information supplied, tools available, oracle and context tier. Do not pretend that a web ChatGPT session and an API model have identical hidden prompts, tool permissions or memory; describe the comparison as illustrative when exact environmental equivalence is impossible. The point is to measure what AIDM's engineering improves beyond generic chatbot behaviour.

## 8. Prompt/model/context regression policy — initial

  1. **Baseline:** Archive the previously accepted prompt revision, model/configuration, context assembly rule, tools version, code commit, ruleset/overlay, fixture and scorecard. New cases add to the corpus rather than silently replacing earlier oracles.
  2. **Comparable runs:** Execute the relevant golden cases with the old and proposed configuration using the same verified preconditions and tool outputs. Run deterministic checks where available; probabilistic checks may use repeated runs, with count **TBC** by risk and budget.
  3. **Critical failure:** A newly introduced critical failure blocks routine promotion until investigated and corrected, or the Project Owner explicitly documents and approves a well-understood exception. Do not hide failures inside a mean score.
  4. **Noncritical differences:** Review scorecard changes, consistency, tool behaviour, tokens, latency and cost together. A small average improvement does not automatically justify loss of rules fidelity. Acceptance tolerances remain **TBC** pending measured data.
  5. **Evidence and release:** Record old/new run IDs, changed asset revisions, per-case outcomes and final review decision. If a model/prompt is reverted, keep the failed experiment record. Separate regression failures from missing source/oracle knowledge.



**Execution frequency:** Fast deterministic pytest checks remain the routine CI gate under DES-028/027. Paid live-model evaluations are a separately budgeted, targeted activity (e.g. material prompt/model/context changes, focused agent milestones and pre-release checks). Exact trigger, owner sign-off and budget thresholds **TBC** ; do not require live LLM runs on every commit.

## 9. Roles and incremental implementation

**BON:** establishes test criteria and source-verified oracles with relevant component Designs, prioritises mining the **now-accessible B1 module and completed ChatGPT B1 expeditions** into an expanding test-case corpus, prepares Functional UAT and maintains the register. **COSTA/DAVOS:** implement reproducible fixtures, deterministic automated tests, evaluation harnesses and technical evidence in their Build Stories. **ALEK/Project Owner:** prioritises coverage and approves governing standards and material risk decisions. DES-036 establishes the standard/register; bulk extraction and executable scoring can be staged in later source-specific/harness Builds, but **there is no longer a B1 completion/authorisation blocker**. No bulk extraction or test execution is claimed completed by this document revision.

## 10. Open parameters

Scoring weights: TBC. Numeric pass thresholds: TBC. Number of independent model runs: TBC. Escalation/reviewer roles for noncritical changes: TBC. LLM-as-judge methodology: TBC. Evaluation tool/framework: TBC. Token/cost budget: TBC. Private corpus storage location and redaction policy details: TBC. Ruleset and B1 corpus completeness: TBC. Individual agent prompts, context assembly and source-verified cases: TBC.

**References:** AIDM - Architecture & Execution v0.3; AIDM Combat Engine Requirements Specification v0.1 (proposed, source checks required); Engineering Standards §§5–6, §11; AIDM-DES-010 Combat golden fixtures; AIDM-DES-028 deterministic testing; AIDM-DES-035 logs/metrics; AIDM-DES-036 evaluation; AIDM-DES-016.2–.10 component evaluation design; companion Agent Evaluation Register.

**Change history:** 2026-11-18 — BON — Draft v0.1, initial scorecard and model/prompt regression process. 2026-11-18 — Project Owner — Completed B1 and authorised its full private use, together with historical ChatGPT B1 expedition turns, as evaluation source material. 2026-11-18 — Project Owner — Approved DES-036, the Agent Evaluation Standard and companion Register. Marked the standard v1.0 accepted; numerical thresholds and repeat counts remain intentionally TBC. No bulk B1 extraction or executable model evaluation is implied by Design approval.
