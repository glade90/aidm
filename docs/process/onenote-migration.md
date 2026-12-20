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

## Remaining requirement migration — final bounded batch

The remaining identified AIDM pages are: ORC-T001 LLM Combat Regression Test; First Five encounter readiness matrix; DES-042.2 Runtime Prompt Inventory; DES-017 Bounded Bookkeeper; DES-006 Authoritative Combat State; DES-018 Shared Geometry Engine; DES-018.1 Distance/Reach/LOS/Cover; DES-018.6 Combat Movement; and DES-030.3 Local-First Release Strategy.

The final batch must reconcile these pages against the extensive code-coupled documentation already present in `docs/`. Where GitHub already has the accepted implementation guide, prefer linking or merging the missing requirement context instead of creating a contradictory duplicate.

No OneNote source pages were deleted or modified by this migration.
