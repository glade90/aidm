# Iteration close-out and documentation maintenance

Documentation is part of the iteration outcome, not deferred administration. ALEK owns completion of this gate; BON and developers identify documents, runtime prompts, SQL and architecture material changed by their work.

## Recurring engineering housekeeping phase

Every ordinary iteration includes one distinct, budgeted housekeeping Story before its version/checkpoint PLAN Story. ALEK plans the next slot and reconciles capacity, assigns an owner, specifies the standard, captures acceptance/evidence and maintains the cycle across Sprints. Use the owner-approved 26 December three-slot cadence: performance review/optimisation → documentation review → code health/refactor. The initial 4.7 performance slot anchors 4.8 documentation, 4.9 refactor, 4.10 performance, 4.11 documentation and 4.12 refactor. A targeted urgent investigation does not replace its scheduled slot; a later explicit owner decision may change the cadence. I0 planning and END release-only are not extra housekeeping iterations.

| Slot | Governing standard | Deliverable |
| --- | --- | --- |
| Performance | [GB-STD-PERF-001](../standards/performance-review.md) | Reproducible baseline, bottleneck analysis, experiments, approved and validated improvements or explicit no-change/defer decision. |
| Documentation | [GB-STD-DOC-REVIEW-001](../standards/documentation-review.md) | Current canonical documentation, consolidation and new-document proposals, checked indices and accepted evidence. |
| Code health/refactor | [Architecture Standards](../standards/architecture.md) and [Engineering Standards](../standards/engineering.md) | Targeted behavior-preserving refactor and technical checks, recorded debt/follow-ups; no gratuitous code churn. |

Reserve the slot in Sprint planning and each iteration transition. Link its Story and governing standard in the checkpoint PLAN acceptance criteria. ALEK verifies accepted review evidence or explicit owner-approved carry-forward (reason, destination Story/iteration, owner and next action) before checkpoint closure. Record the decision, PR/SHA or no-change evidence and next slot in the existing PLAN Story and iteration report. Do not silently drop a review or count ordinary Story doc updates as the recurring review. Do not create a separate review report without explicit owner approval.

## Mandatory close-out gate

Before an iteration is closed:

1. Close accepted work in the iteration in which it was completed. Carry forward only genuinely unfinished work. Verify the assigned housekeeping Story and acceptance or explicitly approved carry-forward before closure.
2. Update the relevant requirement, standard, prompt, implementation guide or SQL source for every accepted change.
3. Reconcile status language: distinguish proposed, accepted, implemented, technically tested and functionally accepted claims.
4. If document routing or role behaviour changed, update `docs/READ_FIRST.md`, `AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md` and the affected role prompt.
5. Run `python scripts/update_doc_indices.py`.
6. Run `python scripts/update_doc_indices.py --check` and the proportionate test suite.
7. Commit the source changes and generated indices together. Record the commit or PR in the iteration closure evidence.

An iteration is not administratively complete while its indices are stale. The CI check detects ungenerated index changes on every pushed branch; the close-out checklist supplies the lifecycle trigger that CI cannot infer from an iteration number.

## Migration rule

Explicitly owner-approved new AIDM standards, requirements and persistent engineering prompts are created in GitHub. Prefer updating/consolidating existing documents; never create a new standalone maintained document without explicit Project Owner approval. Do not create a second governing copy in OneNote. If historical OneNote material is still needed, migrate it into the appropriate repository directory, retain source provenance, reconcile it with current code and decisions, and add it through the same index gate.
