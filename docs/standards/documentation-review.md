# Documentation Review Standard

**Document ID:** GB-STD-DOC-REVIEW-001  
**Programme:** The Golden Braid · AIDM initial adoption  
**Document Type:** Engineering housekeeping standard  
**Version:** 1.0  
**Owner:** BON (execution); ALEK (acceptance and planning)  
**Status:** Active on merge  
**Last updated:** 28 December 2026  
**Approval:** Project Owner direction, 28 December 2026.

## 1. Purpose and scope

Maintain a coherent, current and discoverable description of the system that lets a new Braider work from approved requirements and the actual implementation without depending on chat history. Reduce documentation fragmentation and duplication. This is a recurring housekeeping slot, not a replacement for the ordinary Story delivery and iteration documentation gates. See [Documentation Standards & Templates](documentation.md) and [iteration close-out](../process/iteration-closeout.md).

## 2. Document creation and consolidation

**No new standalone maintained document may be created without explicit Project Owner approval.** This applies to requirements/designs, standards, architecture notes, implementation guides, review reports, OneNote pages and other standalone maintained documentation in every Braider's assignment. A Build or Design assignment, or a requirement to document a change, does not by itself grant permission to create a separate document. Prefer editing the relevant canonical document; use existing Airtable Story fields, code/docstrings and tests for work-specific evidence. Existing explicitly authorised recurring plan/release artifacts, generated indices and required machine-generated test/trace receipts are not discretionary standalone documentation; preserve their established formats and lifecycle. Do not circumvent the rule by renaming, splitting, moving across tools, or adding a supposedly temporary maintained report.

For every review, evaluate whether fragmented or redundant material should be integrated into broader canonical documents. Propose a consolidation list in the Story: existing source(s), target, rationale, evidence/provenance to preserve, links to update, and estimated effort. Apply small, unambiguous consolidations within the approved review scope when no information or historical evidence is lost; obtain ALEK review and explicit owner approval for material reorganisation/removal of governance or requirements, or where sources disagree. Preserve historical status, exact-SHA evidence and decision history; retain links/redirects as appropriate, and rely on Git history for superseded files only when provenance remains discoverable. Do not use the housekeeping task to change accepted requirements.

If no suitable canonical document exists, propose a new document in the Story (title/ID, purpose, audience, scope, authoritative home, proposed owner, why existing documents cannot be extended, alternatives considered). ALEK routes it to the Project Owner and records explicit approval **before** creation. Rejected or pending proposals remain proposals; no placeholder file. Record “none proposed” when applicable. The two standards approved on 28 December are explicit one-time authorisations, not blanket permission for later files.

## 3. Review checklist (every documentation slot)

Pin the exact accepted main SHA and last reviewed baseline SHA (or state a missing baseline); review the intervening accepted changes and related documents. Always spot-check the entry points and indexes; use risk-based sampling and prioritise changed/high-risk areas. A full reread of every document is neither required nor efficient.

| Area | Review and update |
| --- | --- |
| System overview and routing | README, READ_FIRST, index, current capabilities and limitations; distinguish current, proposed, superseded and historical material. |
| Requirements and architecture | Canonical requirements, component responsibilities, interfaces, data flow/diagrams, LLM versus deterministic authority, accepted decisions and dependencies. |
| Technical and code documentation | Implementation guidance, public interfaces/contracts, module headers/docstrings, usage and non-obvious invariants, aligned with source/tests. |
| Agents, prompts, skills and tools | Persistent Braider instructions, runtime resource/registry descriptions, task contracts, capability/ownership boundaries. Document actual accepted behaviour; do not edit runtime prompts under this review. |
| Database | Source index, schema/migration and rules-profile descriptions; distinguish repository source from inspected deployed facts, and flag unverified claims. |
| Operations | Prerequisites, commands, configuration, startup, deployment, rollback, troubleshooting and local/remote workflows. Verify examples against current source; do not expose secrets. |
| Testing and release | Current test/UAT instructions, contracts, verified evidence, exact SHAs, known limitations, release records; Airtable remains authoritative for acceptance. |
| Documentation structure | Inventory, links, ownership/status/version, duplicates, fragmented one-Story guides, canonical targets, and new-document proposals. |

GitHub holds maintained AIDM engineering documents; Airtable holds live Stories, acceptance and review evidence; OneNote is the approved plan/archive or unmigrated source per the [repository routing rules](../READ_FIRST.md). Do not duplicate governing material across these locations. Resolve conflicts with the relevant authority; escalate unresolved contradictions rather than silently choosing one.

## 4. Work and acceptance

1. ALEK assigns a distinct, timeboxed review Story each scheduled documentation iteration (initial planning estimate 30 minutes). BON identifies changed/high-risk areas and records review boundaries. Consult developers for technical clarification.
2. Update existing canonical documents; consolidate low-risk duplication as above. Preserve provenance, source links and approvals; classify each item corrected, checked/no change, proposed, deferred or blocked. Raise material follow-ups in Airtable with owner and estimated effort rather than leaving an implied complete audit.
3. Run the existing documentation index generator and `--check`, check changed links and examples, inspect the diff and run applicable change-aware CI. Docs-only work does not require live gameplay UAT. Docstring/source edits must use the actual CI classification; any executable, runtime-consumed prompt/resource, schema, config or SQL change follows functional/technical change controls, never a disguised documentation edit.
4. Record baseline and reviewed SHA, scope, corrected documents, consolidation decisions/proposals, new-document proposals/approval status, unresolved gaps and follow-up IDs, verification results, and PR/merge SHA in the existing Story's Test Results/Release Notes. No separate review report is required. If nothing changed, record the checks and reason instead of manufacturing edits.
5. ALEK verifies the evidence and accepts the review before the iteration checkpoint, or records an explicit owner-approved carry-forward with next action. In the next slot begin at the last accepted review baseline.

## 5. Definition of done

- [ ] Reviewed SHA and previous baseline recorded; material accepted changes reconciled with canonical sources.
- [ ] Every checklist area considered, actual checks and limitations identified.
- [ ] Duplicate/fragmented documentation addressed or consolidation proposals recorded.
- [ ] New-document proposals recorded (or none); no unauthorised new standalone documents.
- [ ] Changed links and instructions checked; indexes generated and checked; applicable CI passed; documentation changes merged or no-change evidence recorded.
- [ ] Unresolved gaps and follow-ups tracked; ALEK acceptance and checkpoint disposition recorded.

**Change history:** 2026-12-28 | ALEK | v1.0 — establish recurring review, consolidation-first policy and owner approval gate.
