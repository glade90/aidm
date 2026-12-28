# Performance Review and Optimisation Standard

**Document ID:** GB-STD-PERF-001  
**Programme:** The Golden Braid · AIDM initial adoption  
**Document Type:** Engineering housekeeping standard  
**Version:** 1.0  
**Owner:** ALEK (scope, budget and acceptance); assigned developer (measurement and implementation); BON (functional quality and UAT)  
**Status:** Active on merge  
**Last updated:** 28 December 2026  
**Approval:** Project Owner direction, 28 December 2026.

## 1. Objective

Prevent responsiveness, reliability and cost from deteriorating as capabilities grow. Measure the player's end-to-end experience, identify the actual bottlenecks, and deliver bounded, evidence-backed improvements. Faster but incorrect, unsafe or less useful results are not improvements. Apply at each scheduled performance housekeeping slot; urgent regressions may be investigated earlier. See [iteration close-out](../process/iteration-closeout.md).

Initial method and lessons are derived from the 4.7 [performance analysis](../PERFORMANCE_REVIEW_035_8_1.md), [T07 optimisation](../PERFORMANCE_ROUND_1_035_8.md) and [Prompt Lab](../PROMPT_LAB.md). These are historical evidence/tool guidance, not new governing targets. Use accepted Story evidence for release status. Do not assume the 4.7 results apply to a later integrated build.

## 2. Establish a reproducible baseline

- Pin current accepted main SHA, previous comparable accepted baseline SHA/version, actual runtime build SHA, provider/model/settings, prompt/contract revisions or hashes, hardware/environment, fixture/scenario, configuration, seed where applicable, trace mode and capture date. Explicitly identify missing evidence and incompatible comparisons.
- Reuse existing traces/summary exports, telemetry and deterministic/offline benchmarks first. Capture start/reset, ordinary turns, movement-heavy rounds (e.g. S25/S16), larger or growing battles, daylight/darkness where comparable, clarifications, recovery/retry and long-session/trace growth. Select representative scenarios appropriate to the current application; retain a stable core across slots so regression is measurable.
- Agree a timebox, spend limit and measurable response-time/quality targets with the owner or use already approved limits. Paid live calls require the established owner approval and spend controls. Never submit private payloads or secrets to unauthorised services.
- If no comparable baseline is available, capture one now; do not present unmatched before/after samples as a measured improvement.

## 3. Analyse the critical path

Record sample sizes, mean, median, p95 (when adequately sampled; otherwise state limits), maximum and failure/timeout/repair rates; include end-to-end and user-visible wait, not only model-call averages. Separate application wall/CPU, provider/network latency, SQL and I/O, trace/serialization/payload sizes, client rendering, stage/phase durations and actual overlap. Use the union/critical path of concurrent calls for wall time, not summed overlapping durations. Attribute uninstrumented gaps as unknown until verified; profile offline or add narrowly scoped observability through normal review if needed.

For LLM calls, capture task/operation, calls per turn, serial/parallel execution, input/cached/output/reasoning tokens, provider receipts, retries vs semantic repairs, truncation/deadline failures and measured or explicitly estimated cost. Identify repeated work/context, needless calls, slow tail behaviour, call fan-out and scalability with state/actor count. Keep unknown values unknown. Look for regressions against the prior baseline and investigate outstanding performance issues from intervening iterations.

## 4. Targeted experiments and decisions

Rank bottlenecks by measured contribution, estimated benefit, effort, risk and confidence. Use controlled A/B or deterministic profiling: one change at a time where practical; pair identical recorded requests/scenarios, alternate order, repeat representative distinct inputs and retain both outcomes. Record confidence intervals or paired ranges when appropriate (Prompt Lab uses a 95% range clustered by recorded call); small samples and ranges crossing zero are inconclusive, not proof of equivalence. Compare first-pass and cached cost separately. Prompt Lab “usable” is validation, not semantic or tactical correctness; side-by-side inspect decisions, instructions, targets, legal plans, rules and narration. Compare against baseline variability rather than assuming one historical answer is always correct.

Use evidence for explicit disposition: adopt, reject, defer, or investigate further. Avoid blanket ceiling increases/model downgrades, deadline increases represented as speed gains, arbitrary prompt trimming, removed diagnostics or weakened validators. Preserve deterministic authority, state correctness, legal geometry, tactical quality, player visibility/privacy and recovery. Changes to prompts/models/settings/contracts/rules follow the existing approval and registry process. ALEK/owner approves improvement scope, budgets and any required new Stories; implement only those approved changes under the normal PR/CI and UAT process. If no defensible improvement is identified, record that outcome and next investigation rather than changing code for ceremony.

## 5. Validate the upgrade as integrated

Compare exact baseline and candidate under equivalent fixtures/configuration, using same end-to-end scenario where feasible. Verify the predicted benefit against measured whole-round/operation and tail latency, failure/retry rate, quality and cost. Record offline vs live vs estimated measures distinctly. Run applicable exact-SHA developer tests, CI/regression/coverage and risk-based independent BON functional UAT for observable behaviour. A replay speed-up is not proof of integrated round speed-up; if live validation is required but unavailable, record a blocker and do not claim accepted improvement. Record rollback or revert path and preservation of diagnostics/state and semantics. Analyse only within authorised budget; any larger structural work becomes tracked, estimated follow-up.

## 6. Repeatable record and definition of done

Keep concise evidence in the existing Airtable performance Story's Test Results and Release Notes: reviewed/previous/candidate SHAs, scenario/configuration and measurement counts, trace/run references, before/after metrics with units and uncertainty, bottlenecks, rejected/deferred experiments, adopted scope/approval, test/UAT/CI result, remaining gaps and follow-up IDs, acceptance/rollback. Update an existing canonical technical or operational document if an accepted change alters it. No new standalone performance report without explicit owner approval under [Documentation Review Standard](documentation-review.md). Restricted data and raw traces remain in their approved diagnostic storage.

- [ ] Comparable baseline and selected representative cases documented, or limitation made explicit.
- [ ] End-to-end, per-stage, quality, cost and reliability evidence collected; bottlenecks ranked.
- [ ] Experiments and decisions documented, including negative/inconclusive outcomes and pending approvals.
- [ ] Approved changes integrated and verified with appropriate tests and actual before/after evidence, or explicit no-change/deferred outcome recorded.
- [ ] ALEK accepts review disposition or records owner-approved carry-forward before iteration checkpoint; next review starts from the most recent accepted comparable baseline.

**Change history:** 2026-12-28 | ALEK | v1.0 — formalise 4.7 analysis, paired experiments and measured upgrade acceptance as recurring engineering housekeeping.
