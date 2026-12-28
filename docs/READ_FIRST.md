# AIDM documentation — read this first

This repository is now the canonical home for AIDM standards, requirements, engineering prompts, code-coupled design and database source documentation. OneNote remains an archive and may still hold material that has not yet been migrated; it is no longer the first routing step for AIDM engineering work.

## Start here

1. Open the [single documentation index](INDEX.md).
2. For a tracked assignment, read the current Airtable Story and its acceptance criteria.
3. Read only the linked requirement and the relevant standard sections.
4. Inspect the current `main` implementation, tests and open dependency work before changing code.
5. Use the [database index](database/INDEX.md) to locate SQL source; verify the actual live schema before relying on it.

The implementation guides are mostly records of one Story, written while it was built. Their technical content is maintained, but a line such as "draft", "candidate" or "UAT pending" describes that moment. Airtable has the current stage, and `main` has the current behaviour.

Do not preload the entire documentation tree. Context should be selected by the assigned Story and affected subsystem.

## Authority by information type

| Information | Authority |
| --- | --- |
| Live Story status, owner, iteration, acceptance and UAT record | Airtable |
| Standards, requirements, persistent engineering prompts and code-coupled design | This GitHub repository |
| Executable code, tests, migrations and runtime prompt resources | This GitHub repository |
| Deployed database facts and active data | The inspected target SQL Server database |
| Historical plans, course notes and unmigrated material | OneNote archive |

When sources conflict, stop and identify the conflict. Do not silently choose the most convenient or newest-looking text.

## Repository map

- `docs/standards/` — governing engineering, architecture, testing, reporting and house-rule standards.
- `docs/requirements/` — AIDM requirements and accepted design baselines.
- `docs/prompts/` — persistent ALEK, BON, COSTA and DAVOS prompts plus the navigation guide.
- `aidm/resources/` — runtime application personas, skills, task prompts and manifest.
- `docs/database/INDEX.md` — generated map of committed database SQL.
- `docs/process/` — lifecycle and documentation-maintenance procedures.

## Document creation and housekeeping

Update existing canonical documents by default. Do not create a new standalone maintained document without explicit Project Owner approval; propose additions and consolidation in the existing Story. Follow [Documentation Standards](standards/documentation.md) and the [Documentation Review Standard](standards/documentation-review.md). Each ordinary iteration has an explicitly scheduled housekeeping slot; ALEK follows [iteration close-out](process/iteration-closeout.md), including the [Performance Review and Optimisation Standard](standards/performance-review.md) in performance slots.

## When documentation changes

Run:

```bash
python scripts/update_doc_indices.py
python scripts/update_doc_indices.py --check
```

Commit the changed source documents and generated indices together. At every iteration close-out, follow [Iteration close-out and documentation maintenance](process/iteration-closeout.md).
