# AIDM agent instructions

Read `docs/READ_FIRST.md` before substantive work. Use `docs/INDEX.md` as the single documentation map; do not search OneNote broadly or load unrelated Golden Braid strands.

For tracked work, retrieve the current Airtable Story when available, then read only its linked requirement, applicable standards and affected code/tests. GitHub is authoritative for AIDM standards, requirements, persistent engineering prompts, code-coupled design, executable code, tests, migrations and runtime prompt resources. Airtable is authoritative for live Story workflow and acceptance. The inspected target SQL Server database is authoritative for deployed database facts. OneNote is archival for AIDM unless a document has not yet been migrated.

Runtime application prompts live under `aidm/resources/` and are indexed by `aidm/resources/manifest.json`. Persistent engineering-role prompts live under `docs/prompts/`.

Prefer updating and consolidating existing canonical documents. No new standalone maintained document without explicit Project Owner approval; propose additions and consolidation in the existing Story under `docs/standards/documentation-review.md`. Every ordinary iteration has a planned housekeeping slot under `docs/process/iteration-closeout.md`.

When adding, renaming or removing documentation or SQL source, run `python scripts/update_doc_indices.py` and commit the generated indices. Before iteration close-out or handoff, run `python scripts/update_doc_indices.py --check` and follow `docs/process/iteration-closeout.md`.

Do not commit credentials, private source material or copyrighted rulebook/module text. Preserve deterministic Python authority for mechanics and state changes; LLMs interpret, plan and narrate within typed, validated contracts.
