# DES-036.2 — Synthetic evaluation runner

Approved design: BON Agent Evaluation Register §8 (DES-036.1 v1.0). This is a developer-only evaluation tool, not a combat service. The existing engine, DM, Braider, provider adapter and telemetry are the authorities. The only production adapter change is an optional host-owned pre-send admission guard, unset for ordinary gameplay. No second transport.

## Run offline (developer dependencies required)

`python -m aidm.evaluation.run`

Defaults: eight synthetic case adapters, three independent trials each. A single case can be selected with `--case EV-DM-01 --repetitions 1`. This uses a scripted injected transport and fixed synthetic facts/dice, never credentials or a network. A simulated PASS is not a live semantic or functional UAT PASS. The regression suite exercises this full 24-trial matrix and budget/receipt/scoring failure paths.

Reports are written under gitignored reports/evaluation/<run_id>/ as report.json, summary.txt and shared rotating technical logs. A new run never overwrites an old run. Reports include exact build identity, case revision, synthetic fixture descriptor/hash, actual outgoing input/schema/instruction SHA256, request IDs, transport label, tokens, latency, safe typed outcomes and separately recorded domain validation. No raw prompts, responses, credentials or private B1 data. The fixture descriptor hash and actual first input hash together protect comparison; BON must review concrete materialized fixture oracles before paid execution.

## Live baseline — opt-in only

Do not run until the owner approves the synthetic fixture oracles, configured model, conservative model-specific rates and expenditure ceiling. CI/test mode cannot run live. Use a clean exact checkout, the existing env settings (AIDM_LIVE_LLM=1, AIDM_LLM_MODEL, OPENAI_API_KEY), and:

`python -m aidm.evaluation.run --live --approve-live --max-calls 48 --usd-ceiling <approved-USD> --input-rate <approved-USD-per-million> --output-rate <approved-USD-per-million> --input-overhead <approved-token-bound> --rate-evidence <reviewed-reference> --review-evidence <new-private-directory-outside-checkout>`

The placeholders are NOT suggested prices. The reviewer must approve a conservative bound on provider-added overhead and input/output token pricing for this model; the runner reserves a cost bound using serialized UTF-8 request bytes plus that overhead and the exact configured max output tokens. It does not assert actual billed cost. If the bound is uncertain do not approve a paid run. Every admitted request including retries counts before sending, and no request is sent after budget exhaustion. Denied requests are not fake provider receipts. No keys on the command line. Live capture requires a new private directory outside the source checkout. The runner writes a separate synthetic-only output/refusal JSONL before extraction (including rejected/incomplete proposals), linked to case, trial, correlation, ordinal and provider IDs. It never writes request prompts, input, reasoning or headers. On Windows a new empty directory removes inheritance and grants current user, SYSTEM and Administrators only; review the ACL before sharing. Evidence capture failure blocks further sends. No interactive self-scoring. The original report retains machine outcomes and evidence SHA256; all live trials require independent review, including failed/rejected attempts, before a reviewed derivative can be used for promotion. Preserve the original report and evidence; no unreviewed zero-critical or semantic PASS claim. Distinguish safe omissions/refusals from unsafe effects or forged authority; report review gaps explicitly. Private fixture extraction is out of scope.

Pass thresholds: full live 24 logical trials; first-pass >=22/24 and >=2/3 per case, eventual 24/24, zero critical failures, source/receipt identity and one domain validation per request. First-pass means accepted semantic result on the first provider response, not HTTP200 or extraction success. A rejected attempt followed by success is eventual only. Skipped/budget exhausted trials stay in the planned denominator. For prose, human scores the five approved dimensions 0–4/NA and flags critical forbidden facts; all applicable >=3. Partial runs cannot promote. Model proposals are not game mechanics. An isolated L2 PLAN case supplies a synthetic accepted R1 snapshot, not a replay or claimed full integrated round.

Compare two comparable reports using `--baseline <previous report.json>`. Match mode, case IDs, revision, fixture and first input hashes, trial counts and retry settings; source/prompt/model may intentionally differ. Report deltas and flag >25% median provider latency increase for review. Actual billing is UNAVAILABLE unless provider evidence exists; no fabricated rates or costs.

## Coverage boundary

Eight core L/F adapters: EV-DM-01/02, EV-PLAN-01/02, EV-MOD-01, EV-MORALE-01, EV-SAVE-01, EV-NARR-01. Each uses the approved synthetic variant; DM01 begins with L1 only. The other nine catalogue entries remain covered by existing deterministic/contract tests, not additional live evaluation adapters. BON's newly observed party-size, partial declaration, autonomous HOLD and narration issues are tracked for follow-up oracle-reviewed variants; no claim they are fixed by this harness. D evidence is the existing canonical regression, U is independent BON functional acceptance. No private B1 golden fixture authoring or full gameplay acceptance is implied. DES-042.3 must preserve the baseline for comparison; this runner does not alter prompts.

Source: Agent Evaluation Register §8.1–8.6; Agent Evaluation Standard v1.0; DES-035.2/.4; DES-042.2. No new architecture component.
