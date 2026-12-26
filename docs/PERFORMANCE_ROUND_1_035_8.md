# DES-035.8 — Performance optimisation, Round 1

**Developer:** COSTA · **Iteration:** 4.7 · **Authority:** ALEK / Owner, 25 December 2026 · **Status:** implemented and technically tested; live UAT not yet run; not functionally accepted.

## The change

The hostile side's collective CB-02 planning request now carries `"reasoning": {"effort": "low"}`. Before, no effort was sent and the provider used its default (`medium`).

- **Applies to** the group plan for a movement-enabled hostile side, first attempt and repairs. Host code selects it from the same condition that selects the collective schema and the 4,096-token ceiling, so the model cannot influence it.
- **Does not apply to** CB-01, the allied or stationary CB-02 plans, CB-02S movement steps, DM-01, CB-05, CB-06 or any other request. Those requests are unchanged.
- **Unchanged:** model, ceilings, prompt text, schemas, validators, retry limits and repair messages. No prompt resource, revision or hash moved. The setting is recorded in the [prompt registry](PROMPT_REGISTRY.md) under "Request settings owned by code".
- **Roll back** by reverting the commit. There is no data, SQL or resource change.

## Evidence for T07

Prompt Lab run `20261225-135513-aed1de`, as reported in ALEK's assignment. COSTA could not open the result file (Windows denied access), so these figures were not independently recalculated.

| Measure, hostile CB-02 | Base | Low effort |
| --- | --- | --- |
| Mean latency | 3.09 s | 1.87 s |
| Thinking tokens, mean | 322 | 82 |
| Usable answers | 21 of 21 | 21 of 21 |
| Same decision as the recording | 19 of 21 | 20 of 21 |

Saving 1.22 s per call (39%), 95% range 0.49 to 2.13 s.

What this evidence does not show:

- **Large battles may be under-represented.** 21 answers per side is 7 recorded calls run three times. The two reviewed battles hold 7 hostile plans each. In the 24 December battle they cover 1 to 4 creatures and averaged 339 thinking tokens; in the 23 December battle, 3 to 6 creatures and 609. The base figure of 322 resembles the first. ALEK can confirm which battle was used from the run's trace name.
- **Lighting.** Both recordings came from the lighting candidate (PR #117). This change is built on `main`, which has no lighting.
- **"Usable"** means correct format and offered targets. The replay did not run the movement stage, geometry legality or tactical review. Live UAT covers those.
- **Round time.** A round has several model calls. 1.22 s is the saving on one of them, not on the round.

## Other experiments (ALEK's dispositions; none implemented)

| Test | Disposition |
| --- | --- |
| T01 | Deferred |
| T03, T03.2 | Rejected pending satisfactory narration accuracy |
| T04 | Rejected: incorrect interpretation of repeat intentions |
| T05, T06, T08, T09 | Deferred: insufficient evidence of a meaningful speed improvement |
| T10 | Rejected: latency rose 18% |
| T02, T11, T12, T13 | Not tested |

## For separate ALEK review: repeated orders should be resolved by the host

**Not implemented here.** T04 showed that DM-01 at low effort can pick the wrong round when a player says "same again".

Today the model must supply the round number. DM-01 returns `inherit_round` for a continuation (`aidm/dm/combat_queries.py`), and CB-01 does the same in an inherited order. The host then loads the accepted order for that round (`aidm/combat/party_plan.py`). It checks that the inherited order matches that round exactly. It cannot tell that the player meant a different round. A wrong but valid number therefore passes.

**Proposal to consider:** for an unambiguous repeat ("same again", "keep attacking"), the model returns only that the player wants to repeat, and for whom. The host finds that combatant's latest applicable accepted order. The model supplies a round number only when the player names an earlier round.

Questions for the review:

1. What is "latest applicable" when the last order was HOLD, was forfeited, or was replaced mid-round?
2. What happens when the weapon is no longer wielded or the target is dead? The existing choice and substitution rules should probably apply unchanged.
3. This changes the DM-01 and CB-01 contracts, so it needs its own Story, prompt revisions and owner approval.

A host-side rule should help at any effort level, and might make T04 worth testing again.

## Live UAT plan (for BON; nothing below has been run)

**Set up.** Run the candidate and `main` (`ca530aa`) with HTML tracing on, the same encounter and, as far as play allows, the same player orders. Confirm the running SHA first. Then open one hostile CB-02 call in the trace and check that the request and the response both show effort `low`. On `main` the response shows the default.

| Run | Encounter | Purpose |
| --- | --- | --- |
| A | S25, at least 4 rounds | Movement-heavy: spread hostiles closing on the party |
| B | S16, at least 4 rounds | More hostiles than S25, with reserves that must move up |
| C | S25 and S16, at least 2 rounds each on `main` | Comparison under the same conditions |

Include one round where hostiles must choose between several reachable targets, and one after a hostile or party member falls.

**Capture for every round**

| Measure | Where | Raise it if |
| --- | --- | --- |
| Hostile CB-02 seconds and thinking tokens | Trace, `LLM CB-02` rows with `collective_tactics` | No faster than `main` |
| Whole-round seconds | Trace index | Slower than `main` |
| Tactical quality | `tactical_reason`, and the owner's judgement of play | Reasons contradict the positions, or hostiles ignore an obvious threat |
| Target selection | Accepted orders | Everyone picks one target without cause, or targets change with no reason |
| Geometry legality | Movement receipts and rejected destinations | Any illegal move is carried out (release blocker), or refusals rise against `main` |
| Repair frequency | CB-02 attempts after the first, and their `repair_reason` | More repairs per hostile plan than `main` |

Record the count of plans with each figure. A handful of rounds can show a large fault but cannot prove a small difference. `main` does not trace individual movement steps; that recording is in unmerged PR #119. The stage total is still visible as the gap after the hostile plan.

**Recommended decision rule:** accept if there is no illegal executed move, repairs are not clearly higher than on `main`, and the owner is content with the tactics. If only tactics suffer, revert this setting; nothing else depends on it.

## Integration

Built on `main` at `ca530aa`, not on the PR stack. `main` already holds the hostile collective plan, and #117 (lighting), #119 (tracing) and #120 (Prompt Lab) are unaccepted drafts.

Tests: `aidm/combat/test/test_hostile_plan_effort.py`.
