# Iteration close-out and documentation maintenance

Documentation is part of the iteration outcome, not deferred administration. ALEK owns completion of this gate; BON and developers identify documents, runtime prompts, SQL and architecture material changed by their work.

## Mandatory close-out gate

Before an iteration is closed:

1. Close accepted work in the iteration in which it was completed. Carry forward only genuinely unfinished work.
2. Update the relevant requirement, standard, prompt, implementation guide or SQL source for every accepted change.
3. Reconcile status language: distinguish proposed, accepted, implemented, technically tested and functionally accepted claims.
4. If document routing or role behaviour changed, update `docs/READ_FIRST.md`, `AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md` and the affected role prompt.
5. Run `python scripts/update_doc_indices.py`.
6. Run `python scripts/update_doc_indices.py --check` and the proportionate test suite.
7. Commit the source changes and generated indices together. Record the commit or PR in the iteration closure evidence.

An iteration is not administratively complete while its indices are stale. The CI check detects ungenerated index changes on every pushed branch; the close-out checklist supplies the lifecycle trigger that CI cannot infer from an iteration number.

## Migration rule

New AIDM standards, requirements and persistent engineering prompts are created in GitHub. Do not create a second governing copy in OneNote. If historical OneNote material is still needed, migrate it into the appropriate repository directory, retain source provenance, reconcile it with current code and decisions, and add it through the same index gate.
