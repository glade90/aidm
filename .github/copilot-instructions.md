# GitHub Copilot instructions for AIDM

Read `AGENTS.md` and `docs/READ_FIRST.md`. Use `docs/INDEX.md` to locate only the standards and requirements relevant to the files being changed.

GitHub is authoritative for AIDM engineering documentation and implementation. Airtable supplies live Story status and acceptance; the inspected SQL Server target supplies deployed database facts. Do not treat historical OneNote text, an unmerged branch or repository DDL alone as deployed truth.

Keep LLM interpretation and narration separate from deterministic rules, validation, arithmetic and authoritative state transitions. Preserve typed contracts, source/rule provenance, idempotency, visibility boundaries and existing tests.

When documentation or SQL files are added, renamed or removed, run `python scripts/update_doc_indices.py`. The `--check` mode must pass before handoff.

No new standalone maintained documents without explicit Project Owner approval; propose them in the existing Story and prefer consolidation. Follow the recurring housekeeping and close-out policy in AGENTS.md.
