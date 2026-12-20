# OneNote-to-GitHub migration ledger

## Scope

The migration covers AIDM engineering standards, persistent role prompts and requirements. It deliberately excludes sprint/iteration plans, course readings, progress reports, personal projects and the other Golden Braid strands.

## Batch 1 — 20 December 2026

Twenty OneNote pages were exported with deterministic Markdown conversion and imported without fidelity warnings:

- Nine standards: Engineering Foundations; Sprint and Iteration Planning Rules; Engineering Standards; Sprint Reporting Standard; Documentation Standards & Templates; Architecture Standards; Agent Evaluation Standard; Functional UAT Standard; House Rules Register.
- Five prompt resources: ALEK; BON; COSTA; DAVOS; Developer Resource Map and Retrieval Procedure.
- Six foundational requirements: Combat Engine Requirements; Architecture & Execution; DM Agent Principles; Meta Service / Runtime Harness; DES-003 Rules Profile; DES-020 Encounters.

The standards were reconciled to make GitHub authoritative for migrated AIDM engineering material. The resource map and cross-tool entry instructions were rewritten for repository-first discovery.

Private OneNote account URLs and opaque page IDs were removed from the repository copies. The source pages remain unchanged in OneNote.

## Batch 2 — 20 December 2026

Twenty further requirement/design pages were imported without fidelity warnings:

- Core agents and orchestration: Dungeon Master Agent; Generic Agent; Request Dispatch and Orchestration; HTML Player Interface; Combat Agent Architecture and Decision Register.
- Evaluation and operations: Agent Evaluation Register; Local Deployment and Recovery; Python Tool Catalogue; Skills, Function Calling and MCP Assessment.
- Combat foundations: Dice and Roll API; Mock Battleground and Combat State Fixtures; Human Combat Roundtrip; Mentzer Combat Sequence; Missile Phase; Spell Phase; Two-Handed Weapons and Strategic Weapon Data; Shared GameClock.
- Monster requirements: Mentzer Monster Catalogue; Monster Combat Test Requirements; Special Encounter Requirements by Monster.

Each imported page carries a migration notice preserving its original Working/Proposed/Accepted status. Private OneNote URLs and page IDs were removed.

## Batch 3 — 20 December 2026

Nine final identified pages imported as historical design baselines. Original approval language retained; existing implementation guides and later accepted decisions take precedence. This batch uses sanitized HTML inside Markdown to retain source tables and emphasis. No source images or attachments were present.

- [AIDM-DES-001.7 — ORC-T001 LLM Combat Regression Test](../requirements/des-001-7-orc-regression.md)
- [AIDM-DES-001.7.12.1 — BON Five B1 Encounter Readiness Matrix (29 Nov 2026)](../requirements/des-001-7-first-five.md)
- [AIDM-DES-042.2 — Runtime prompt inventory and resource architecture v1.0](../requirements/des-042-2-runtime-prompts.md)
- [AIDM-DES-017 — Bounded Bookkeeper and state handoff v1.0](../requirements/des-017-bookkeeper.md)
- [AIDM-DES-006 — Authoritative combat state model v1.0](../requirements/des-006-combat-state.md)
- [AIDM-DES-018 — Shared Geometry Engine architecture v1.0](../requirements/des-018-geometry.md)
- [AIDM-DES-018.1 — Distance, reach, LOS and cover v1.0](../requirements/des-018-1-spatial-relations.md)
- [AIDM-DES-018.6 — Combat movement and spatial updates v1.0](../requirements/des-018-6-movement.md)
- [AIDM-DES-030.3 — Local-first release and deployment strategy v1.0](../requirements/des-030-3-release.md)

All 49 identified in-scope pages have repository copies. Standards consolidation and cross-reference reconciliation remain follow-up work. No OneNote source pages were deleted or modified.
