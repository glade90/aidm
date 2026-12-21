---
title: "AIDM — Developer Resource Map and Retrieval Procedure"
source: "Migrated from OneNote on 2026-12-20"
---

# AIDM — Developer Resource Map and Retrieval Procedure

This is the repository-native routing procedure for ALEK, BON, COSTA, DAVOS, ESTER, Claude, Copilot and ChatGPT/Codex.

## Mandatory start sequence

1. Read [`docs/READ_FIRST.md`](../READ_FIRST.md).
2. Retrieve the exact live Airtable Story when the task is tracked work.
3. Use [`docs/INDEX.md`](../INDEX.md) to locate the linked requirement and only the applicable standards.
4. Inspect current `main`, affected code/tests, open dependencies and the relevant runtime prompt entries in `aidm/resources/manifest.json`.
5. Use [`docs/database/INDEX.md`](../database/INDEX.md) to locate SQL source, but inspect the actual target database before asserting deployed schema or data.
6. Report unavailable sources and conflicts; do not fill gaps from chat memory or LLM recollection.

## Source priority

| Need | First source |
| --- | --- |
| Story scope, status, owner, iteration, acceptance and UAT | Live Airtable Story |
| Governing engineering policy | `docs/standards/` |
| Product/domain behaviour and accepted design | `docs/requirements/` |
| Persistent engineering-role behaviour | `docs/prompts/` |
| Runtime application prompt | `aidm/resources/manifest.json` and its referenced file |
| Implemented behaviour | Merged code and tests on `main` |
| Deployed database fact | Read-only inspection of the exact target database |
| Sprint/iteration plan or another Golden Braid strand | OneNote, only when the assignment requires it |

An unmerged branch is provisional. A document title or recent modification date does not prove approval. A committed SQL file does not prove deployment.

## Context budget

Do not load the entire documentation tree. Read the assigned Story, one or more directly relevant requirements, the narrow standard sections that constrain the change, and the affected implementation/tests. Course readings, personal-play notes, unrelated strands and historical sprint archives are outside normal AIDM development context.

## Maintenance

When a document or SQL source is added, renamed or removed, run:

```bash
python scripts/update_doc_indices.py
python scripts/update_doc_indices.py --check
```

At iteration close-out follow [`docs/process/iteration-closeout.md`](../process/iteration-closeout.md). ALEK owns the gate; BON and developers identify and update affected source material.
