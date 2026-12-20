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

## Remaining requirement migration

The requirements index is not yet a claim that every historical OneNote design page has been migrated. A subsequent bounded export must reconcile the remaining AIDM requirement/design pages against the extensive code-coupled documentation already present in `docs/`. Where GitHub already has the accepted implementation guide, prefer linking or merging the missing requirement context instead of creating a contradictory duplicate.

No OneNote source pages were deleted or modified by this migration.
