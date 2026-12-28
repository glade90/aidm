---
title: "Golden Braid — Functional UAT Standard v1.0"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-26T18:16:12Z"
updated: "2026-11-26T18:16:12Z"
---

# Golden Braid — Functional UAT Standard

**Version:** 1.0 proposed operational baseline | **Date:** 26 November 2026 | **Process owner:** BON | **Programme owner:** ALEK | **Approval:** owner review pending | **Scope:** Golden Braid/AIDM Functional Build acceptance; adaptable to other Golden Braid projects.

**Governing separation:** Airtable controls delivery stage, assignments, plan, time and acceptance; DnD_Test.Test controls test specifications and append-only execution evidence; GitHub controls standards, code, source SHA, PR and automated test receipts. Avoid transcribing all case steps or execution logs into Airtable.

## 1. Applicability / classification

**Functional Build:** developer BUILD and source-matched technical TEST → independent BON UAT in an ordinary Sprint iteration → ALEK accepts / Story Complete. No UAT is postponed to Sprint END (END is release-only). **Technical Build:** developer TEST → ALEK acceptance and Complete; independent BON Functional UAT is not mandatory. **Design Story:** acceptance of design deliverable, not executable software UAT. **Hotfix:** ALEK→ESTER→ALEK expedited route; any necessary functional regression is explicitly authorised and recorded rather than silently bypassed. The classification is the Airtable Development Class and governs workflow.

## 2. Canonical SQL Server test register

Target database: **DnD_Test** , schema **Test**. Exactly three active tables, under unified migration in bonnie branch commit a316abf7406b067c44c6dc9539b3088bba73a46b (not yet verified deployed on PEQUOD). Do not assert the live DB has these tables until migration deployment and script 03 verification pass.

**Table** | **One row represents** | **Identifier and important columns** | **Business ownership**  
---|---|---|---  
Test.UATTestScenario | Reusable test context or encounter fixture | ScenarioCode PK; ScenarioKind = MONSTER/STORY/GENERIC; ScenarioName; FixtureRevision; SpecificationStatus; ReadyForExecution; RulesetCode; roster/scene JSON when applicable; OriginReference | BON owns content/oracle, developers may propose fixtures  
Test.UATTestCase | One versioned expected behaviour/acceptance condition within a scenario | PK (ScenarioCode, TestCaseCode, TestRevision); LinkedStoryRef; SequenceNo; TestArea/TestPhase; GivenText; WhenText; ExpectedText; FixtureMode; SpecificationStatus; ReadyForExecution; FixtureRef; additional fixture JSON; AutomatedTestRef | BON defines and reviews functional oracle; owner resolves material rule/scope issues  
Test.UATTestExecution | One actual test attempt, NEVER the test definition | ExecutionId identity PK; FK (ScenarioCode, TestCaseCode, TestRevision); RunGroupCode; ExecutedUtc; TestedBy; EnvironmentName; SourceSha; ExecutionMode; ResultStatus; ObservedText; EvidenceRef/EvidenceJson; DefectRef; Notes | Tester creates evidence; BON owns independent functional verdict  
  
**DB statuses:** Scenario/Case SpecificationStatus is Specified / Ready / Blocked / Deferred / Superseded, with ReadyForExecution=1 ONLY if status Ready and test prerequisites/oracle established. Execution ResultStatus is NotRun / Pass / Fail / Blocked. ExecutionMode is SYNTHETIC / LIVE / MIXED. Case FixtureMode is optional when unknown, not assumed LIVE. A Specified/Ready case is NOT a PASS. A synthetic bridge test does NOT prove live poison/spell gameplay. The schema requires SourceSha and nonblank ObservedText for Pass and Fail; use a full 40-character tested commit SHA, not a branch name. A Blocked result must carry a meaningful reason in Notes/ObservedText. Historical executions are preserved operationally (append new results rather than overwriting old ones); DB itself does not enforce append-only immutability.

**Case revisions:** An altered expected result or scope creates a new TestRevision, preserves prior case+executions, and supersedes old acceptance where appropriate. A rerun of identical specification generates a new Execution row against the same TestRevision. Never rewrite previous Fail to Pass.

## 3. Airtable: exact Story fields and stage flow

Golden Braid base, Stories table. Use existing **Development Class** Functional / Technical / Hotfix; Stage choices Project Backlog → Sprint Backlog → Iteration Backlog → In Progress → UAT Testing → Complete (Descope is an exceptional owner decision); Agent choice COSTA/DAVOS/ESTER during implementation, BON in Functional UAT, ALEK at Complete; Sprint, Iteration, Estimate (Hours), Actual Time (Hours), Requirements / Specification, UAT Plan, Test Results, OneNote Link. No new Airtable UAT case/result tables are required.

**Airtable UAT Plan:** short acceptance scope with link/ref to SQL scenario and required TestCaseCode(s); source/gameplay profile, LIVE/SYNTHETIC expectation, known blockers, prerequisites and expected BON UAT effort already budgeted inside the Functional Story estimate. **Airtable Test Results:** summary only: exact SourceSha, developer pytest/coverage/Node receipts, UAT run group, test counts (Pass/Fail/Blocked/NotRun), failing case IDs/DefectRefs, BON sign-off/date or blocked reason, SQL execution query/reference and PR link. **Actual Time:** owner-confirmed actual, never silently inferred from estimate; avoid double counting a developer component and BON contribution within the same story.

## 4. Mandatory operational sequence

  1. **BON creates acceptance plan during Design/Build elaboration.** Define scope, at least one ScenarioCode (typically STORY:AIDM-DES-xxx; MONSTER scenarios retain their stable encounter codes), one or more TestCaseCode/revisions; precise Given/When/Expected and source-validated oracle; include negative/failure/visibility, and real LIVE or MIXED cases where end-to-end integration is the acceptance promise. Enter definitions into SQL only after DB migration verified. Keep status Specified, ReadyForExecution 0 until fixtures, oracle and dependencies ready. In Airtable UAT Plan enter DB refs and expected coverage; not full duplicative test scripts.
  2. **Developer implements and tests.** Story Stage In Progress; Agent implementing developer. Developer creates/updates the Story's PR on its Story branch, runs focused tests plus full clean exact SHA canonical Python test_runner (&gt;=90% measured line coverage) and separate Node TAP where applicable, confirms regressions, records test receipt, PR URL, SHA, measured coverage, errors, deployment/environment prerequisites and Engineering Standards updates. No test receipt means not ready for UAT; automated pass is prerequisite, not a substitute for independent BON acceptance.
  3. **UAT entry gate.** BON verifies accepted requirements, test case readiness and source rule oracle, selected build/fixture available, source SHA pinned, developer tests passed, UAT scope and effort assigned to an ordinary iteration (NOT END). Mark required SQL cases Ready/ReadyForExecution=1 only when valid. Airtable Stage → UAT Testing, Agent → BON; preserve developer evidence in Test Results. If blocked by missing implementation/infrastructure/rules, do not fabricate Ready or PASS.
  4. **BON independently executes each required case.** Use exact pinned SHA and environment, control dice/time/actor fixtures where needed. Compare observed player-visible behaviour, authoritative state and verified event receipts to expected outcome. Append ONE Test.UATTestExecution row PER attempt with ScenarioCode+TestCaseCode+TestRevision; RunGroupCode identifying the UAT pass, TestedBy BON, EnvironmentName PEQUOD, SourceSha, ExecutionMode (SYNTHETIC/LIVE/MIXED), ResultStatus, ObservedText, EvidenceRef/EvidenceJson, DefectRef if needed. Save relevant logs/screenshots elsewhere and reference; do not put credentials, hidden module spoilers or copied copyrighted text into public artifacts. In SQL store observations/results, not fake snapshots or untested PASS.
  5. **FAIL or BLOCKED.** Append a Fail or Blocked execution; preserve full evidence and a defect reference; update Airtable Test Results with latest run summary and missing requirements. For code defect, return Story to In Progress / developer for fix; for external dependency remain UAT Testing with explicitly blocked status and ALEK decision on reschedule. Developer fixes on branch, records new SHA/test receipt, then BON reruns failed cases plus affected regression; append NEW execution records, not updates. A passing synthetic fixture cannot waive a required blocked LIVE case.
  6. **BON acceptance.** For EVERY required in-scope current TestRevision, the accepted tested SHA has a successful independent UAT execution in required execution mode, with no outstanding Fail/Blocked/NotRun and verified source/visibility rules. Mandatory end-to-end paths must be demonstrated LIVE/MIXED if specified; synthetic-only coverage is not enough. Owner/ALEK may explicitly approve a genuine scope reduction/deferral WITH linked follow-on Story and revised case/Story acceptance; never change Blocked into Pass solely to close. BON writes concise signed UAT receipt in Airtable Test Results: exact SHA, run group, test coverage, observed evidence links, unresolved scope and decision. SQL remains detailed history.
  7. **ALEK closes Story.** Check BON accepted, developer tests/review and branch/PR status satisfied, release-ready prerequisites, owner actual hours obtained, any deferred/defect stories tracked. Airtable Stage Complete, Agent ALEK; link PR, UAT SQL run group and summary. Completion is Story acceptance; separate Sprint END handles release smoke/regression, packaging and release notes. Never make END a deferred UAT window.



## 5. Sample current Story: AIDM-DES-006.5

ScenarioCode STORY:AIDM-DES-006.5; nine seeded TestCaseCodes AIDM-DES-006.5-UAT-01 to -09, TestRevision 1; default Specified/not ready, ZERO PASS executions. UAT-01 through -08 are generic synthetic source-verified condition transition and GameClock expiry evidence; UAT-09 is intended actual model/Combat→State→DM live integration and is blocked by missing real source condition events/live session wiring, unless owner formally changes acceptance scope. Do not mark Story Complete on 14 unit tests or a Draft PR alone. Update 006.5 Airtable UAT Plan with SQL refs once deployed; keep Stage In Progress until developer tests and UAT entry gate actually pass.

## 6. Evidence query for a single Story (read-only example, after deployment)

USE \[DnD_Test\];￼SELECT c.ScenarioCode, c.TestCaseCode, c.TestRevision,￼ c.SpecificationStatus, c.ReadyForExecution,￼ c.FixtureMode, x.ExecutionId, x.ResultStatus,￼ x.ExecutionMode, x.SourceSha, x.TestedBy,￼ x.ExecutedUtc, x.DefectRef, x.EvidenceRef￼FROM Test.UATTestCase AS c￼OUTER APPLY (￼ SELECT TOP (1) e.ExecutionId, e.ResultStatus,￼ e.ExecutionMode, e.SourceSha, e.TestedBy,￼ e.ExecutedUtc, e.DefectRef, e.EvidenceRef￼ FROM Test.UATTestExecution AS e￼ WHERE e.ScenarioCode = c.ScenarioCode￼ AND e.TestCaseCode = c.TestCaseCode￼ AND e.TestRevision = c.TestRevision￼ ORDER BY e.ExecutionId DESC￼) AS x￼WHERE c.LinkedStoryRef = N'AIDM-DES-006.5'￼ORDER BY c.SequenceNo, c.TestRevision DESC; 

**Important:** A latest-execution dashboard alone is NOT the acceptance oracle if it mixes source SHA/branches, case revisions or modes. BON explicitly confirms required Pass executions for the target SHA and mode before signing; NOT TESTED / no execution remains visible, and a historical PASS from another commit does not pass the new commit.

## 7. Responsibility matrix

**Role** | **Responsibility**  
---|---  
Owner | Approves material acceptance requirements, rule/house-rule exceptions, scope changes and actual hours.  
BON | Designs source-grounded scenarios/cases, validates readiness, independently executes Functional UAT, signs PASS/FAIL/BLOCKED evidence.  
COSTA / DAVOS / ESTER | Implements corrections, developer automated tests, fixtures, source-matched SHA/CI receipts and engineering-standard documentation.  
ALEK | Plans Sprint capacity/iteration, stage and assignment movement, resolves blockers and defects, checks UAT signed receipt and closes Story; releases at END.  
  
## 8. Definition of Done / audit checklist

**Functional Story accepted:** appropriate current SQL cases exist and are Ready; all required cases PASS on accepted SHA with proper mode and independent BON identity; no outstanding required FAIL/BLOCKED unless owner approved documented scope reduction; source SHA, environment, source rules, evidence and run group auditable; full developer regression/coverage receipts PASS; dependencies and defect follow-on recorded; BON signs in Airtable; ALEK moves to Complete after owner-confirmed actual effort. **Technical:** developer technical test receipts and acceptance are necessary; BON UAT not mandated. **Rule:** do not invent SQL execution rows or Airtable success statuses before actual tests.

**Implementation state as of 26 Nov:** SQL migration committed to bonnie branch but PEQUOD DB deployment not yet independently verified; this standard documents intended operation after successful migration, not evidence the database currently has three tables or seeded cases. This document is proposed for Project Owner approval before being designated a governing Engineering Standard.
