# DES-035.8.1 — Combat performance review (iteration 4.7)

**Developer:** COSTA · **Priority:** P1 · **Baseline:** PR #117, head `a46d6fae259df47e5efed68adc73857056aa40ef` · **Return to:** BON and ALEK before the final lighting UAT · **Merge/close:** ALEK only. Nothing in this story is merged.

**Status, stated precisely:** the review is complete and its findings are below. The only code change is behaviour-neutral observability (section 10). No prompt, schema, model, token budget, timeout, rule or database change is made, and none of the recommendations in section 7 is applied: each one that would change a prompt, a budget, a timeout or a rule is the owner's decision. Functional acceptance is not claimed.

**Scope note.** The Airtable Story is a design-only spike whose text says no application code modifications and no merge; the owner's later instruction in chat (24 December) was "Make changes as necessary". The only application-code change is the behaviour-neutral recording of section 10, held in one draft pull request (#119, stacked on #117) that ALEK or the owner can accept, split out or decline. The findings do not depend on it; the per-round-trip movement data of section 11 does.

## 1. Verdict

1. **The application is not the bottleneck.** Outside model calls a real round costs 0.07 to 0.22 s (median 0.07 to 0.09 s), about 2% of a round. The HTTP layer adds 1.7 ms. Offline, with zero-latency scripted models, a declared round costs 35 ms at 4 combatants and 0.6 to 0.8 s at 16. SQL is not on the per-turn path. Geometry, Bookkeeper, lighting, trace generation and browser rendering are each too small to matter today (section 3.5).
2. **The time is model time, and most of it is serial.** An ordinary round is a chain of five model calls (DM-01, CB-01, CB-02, CB-06, CB-05) taking 9.1 to 12.1 s. Only the two CB-02 calls overlap. Per-call latency is `0.65 s + 5.1 ms per output token` (R² 0.93); reasoning tokens are 42 to 54% of output tokens. Input size has no measurable effect on latency (section 3.3).
3. **The movement stage is the dominant cost, and it was invisible.** The stepwise destination calls were not recorded in any trace. Measured as the gap between planning and assessment, the stage took 4.8 to 53.7 s (median 24 s) and made up 40% of all combat-turn time in the two traces that have per-call detail. Movement rounds took 19.0 to 73.5 s (median 41 s); 4 of the 8 exceeded the 45 s HTTP deadline and returned a 504 whose worker later finished (section 3.2).
4. **Two reliability defects, both in the dark UAT session:** one turn was lost when DM-01 spent its whole 800-token budget on reasoning three times (14.4 s wasted; each retry repeated the same facts and added only a generic repair reason), and four requests hit the HTTP deadline. Neither session shows a problem with rules, lighting, state or traceability.
5. **Lighting is not shown to cost time.** Both supplied traces were fought in ambient darkness with a lantern, so there is no post-lighting daylight sample. What can be said: darkness is not slower in the application; nine sessions captured before lighting reached live combat already contained DECLAREs of 52 to 72 s and five HTTP deadline hits; mean provider time per call did not rise (section 5).
6. **Release assessment:** nothing found blocks iteration 4.7 on correctness. The movement stage blocks a comfortable 6-mover lighting UAT in practice unless the interim deadline mitigation (R5) is approved. The lost-turn defect (R3) should be fixed or consciously accepted before release. Section 9 gives the conditions.

## 2. Evidence and method

| Source | What it is | Used for |
| --- | --- | --- |
| Session A, `20261224-174812-11166b3cdd5e` | 24 Dec, S12: Alho and Sho-Rembo (human), Evro (allied agent) against 4 gnolls, 7 combatants. Ambient **darkness**, Alho's lantern. 18 comments, 15 DECLAREs, 2 movement rounds, 49 model calls. | per-call and per-stage timing |
| Session B, `20261223-001818-d7601cec2600` | 23 Dec 00:18, BON's lighting UAT: S25 (6 goblins, 9 combatants) and S20 (4 bandits, 7 combatants). Ambient **darkness**. 43 comments, 25 DECLAREs, 6 movement rounds, 92 model calls. | per-call and per-stage timing |
| Eleven other sessions, 21 to 24 Dec | `summary.json` only (no pages). | per-session DECLARE statistics (appendix A) |
| `scripts/benchmark_combat_round.py` | Offline application benchmark, scripted zero-latency models, real HTTP declaration, geometry, lighting, Bookkeeper, dice, settlement. | application time and its split |
| Playwright with headless Chrome | Request to last DOM mutation, long tasks, GeoViewer ready time. | browser rendering |
| Source and git history | Round flow, token budgets, timeouts, when each stage was added. | structure and growth |

**Configuration under test**, read from the 141 provider requests and responses of the two detailed sessions rather than assumed. Model `gpt-6-luna` on every call. Request bodies carry only `model`, `instructions`, `input`, `max_output_tokens`, `store` (false) and, for the structured tasks, `text`: no `reasoning`, `temperature` or `prompt_cache_key`. The responses therefore echo the provider defaults: reasoning `effort: medium`, `mode: standard`, `context: all_turns` (141 of 141 calls), service tier `default`, temperature 1.0, top-p 0.98, cache retention 24 h with no cache key. Recorded output budgets: DM-01 800, CB-01 1,200, CB-05 250, CB-06 4,096, CB-02 1,200 for the single allied agent and 4,096 for the hostile side. Status: 135 completed, 6 incomplete at the budget. The HTTP deadline (`AIDM_REQUEST_TIMEOUT_SECONDS`, default 45 s) is the one the four 504s show. The movement-step calls, which carry tools, are not in these traces. The HTML trace was armed. The source SHA of the traced builds is not recorded in the pages; offline figures are from PR #117's head `a46d6fae259d` plus the recording of section 10.

Definitions used throughout (the same as `aidm/trace_performance.py`): **wall** is the operation's `duration_ms`; **model wall** is the union of the model-call intervals in the page (so overlapping calls are counted once); **application time** is wall minus model wall; the **plan gap** is time on a `combat-plan` thread outside any recorded model call, which in these builds is the movement stage. Latency models are least-squares fits of call duration on output tokens, excluding responses that ran out of budget.

Reproduce every trace figure with `python -m aidm.trace_performance <session folder> [...] [--json out.json] [--markdown out.md]` and every application figure with `python scripts/benchmark_combat_round.py --sizes 2x2,3x3,3x6,4x6,6x6,6x8,8x8 --repeat 3 --profile --step-stage`. Neither calls the provider. The sandbox that produced this review has no provider access, so **every provider-side number comes from the owner's traces**.

## 3. Measured breakdown

### 3.1 Anatomy of an ordinary round (items 1, 4)

Sequence and concurrency, from call timestamps (session A, comment 13): DM-01 starts at 0.0 s and ends at 2.3 s; CB-01 runs 2.3 to 3.3 s; the two CB-02 calls start 0.02 s apart on `combat-plan_0` and `combat-plan_1` and end at 6.6 and 6.7 s; CB-06 runs 6.8 to 10.6 s; the engine executes in about 17 ms; CB-05 runs 10.6 to 12.1 s.

Six ordinary rounds (no movement needed, foe plan made; session A comments 13 and 15 to 18, session B comment 18):

| Stage (calls) | Mean s | Share |
| --- | --- | --- |
| Interpret the player's text (DM-01) | 1.9 | 18% |
| Human plan (CB-01) | 1.3 | 12% |
| Opposition plans (CB-02: two concurrent calls, one for the allied agent and one for the hostile side; the slower one counts) | 2.8 | 26% |
| Round assessment (CB-06, one call for all combatants) | 3.1 | 29% |
| Narration (CB-05) | 1.3 | 12% |
| Application work (engine, geometry, journal, trace) | 0.2 | 2% |
| **Round (wall)** | **10.5** (median 10.6, range 9.1 to 12.1) | |

Where those 10.3 s of model time on the critical path go, by cause: **fixed cost of five serial calls 3.2 s (32%)**, reasoning tokens 2.8 s (27%, range 2.2 to 3.6 s), visible output tokens 3.8 s (37%), remainder 0.4 s (4%). Per round: 6 calls, 29,000 input tokens (40% cached), 1,530 output tokens of which 650 are reasoning.

Concurrency is real but small: CB-02's two calls overlap, which hides 1.7 to 3.3 s per ordinary round (mean 2.2 s). Over all of session A's timed rounds 108.3 s of summed call time ran in 93.4 s of model wall time (14% hidden). Every other call waits for the one before it.

### 3.2 Movement rounds (items 1, 4, 5)

When the hostile side has to move, the round gains a stage between CB-02 and CB-06: `resolve_routes`, then waves of per-combatant movement steps (members of a wave in parallel, waves in sequence, each step a tool loop of up to 8 `stop_point` calls with one revision, a second failure holding the combatant). Its model calls were not in the trace. The table gives the stage as the gap between the end of CB-02 and the start of CB-06.

| Session, scenario | Comment | Movers | Round s | DM-01 + CB-01 | CB-02 (slower) | **Steps (gap)** | CB-06 | CB-05 | HTTP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A, S12 | 6 | 4 | 19.0 | 2.4 | 7.8 | **4.8** | 3.7 | none recorded | 200 |
| B, S25 | 39 | 6 | 29.7 | 2.9 | 8.6 | **10.8** | 5.5 | 1.6 | 200 |
| B, S25 | 14 | 6 | 30.4 | 2.6 | 4.7 | **19.1** | 2.8 | 0.9 | 200 |
| A, S12 | 5 | 4 | 33.1 | 2.8 | 10.1 | **14.3** | 4.2 | 1.5 | 200 |
| B, S25 | 11 | 6 | 48.6 | 4.5 | 8.5 | **29.4** | 4.5 | 1.5 | **504** |
| B, S20 | 37 | 3 | 54.4 | 2.7 | 5.3 | **41.4** | 3.5 | 1.3 | **504** |
| B, S20 | 34 | 4 | 55.7 | 2.6 | 7.6 | **39.0** | 2.8 | 3.4 | **504** |
| B, S25 | 7 | 6 | 73.5 | 4.4 | 10.6 | **53.7** | 4.6 | none recorded | **504** |

- The stage is 25 to 76% of a movement round. Across both sessions the eight movement rounds are 20% of the DECLAREs and 40% of their time (212.8 s of 526.7 s).
- It does **not** scale with the number of movers: 3 movers took 41.4 s, 6 movers took 10.8 s. It is a heavy-tailed tool-loop process (round trips per mover, revisions, second failures), which only per-round-trip data can explain. That data is recorded from this build on (section 10).
- The CB-02 hostile call is also heavier in movement rounds: 845 to 1,887 output tokens (332 to 948 of them reasoning) and 4.7 to 10.6 s, against 250 to 754 tokens and 1.9 to 3.8 s in ordinary rounds. It is 10 to 41% of a movement round (median 16%).
- **The stage is provider time, not geometry.** A movement round's own application time is the same 0.07 to 0.22 s. One `stop_point` call costs about 4 ms; with zero-latency scripted models and all six S25 movers probing to the tool cap on both attempts (99 round trips in 2 waves) the application's whole part of the stage is 0.55 s (`--step-stage`, section 2). For scale, one mover at the cap on both attempts needs up to 18 sequential model round trips; at 1 to 2 s each (the fitted latency of a 100 to 250 token response) that is 18 to 36 s, and waves run one after the other. The observed gaps fit several movers using many round trips, but only the new rows can show it.
- In the two rounds with no narration call (comments 6 of session A and 7 of session B) the round paused for the player's target choice and a later request (session A comment 10, session B comment 8) executed and narrated it.
- Once the foes have closed, rounds are ordinary: session A ran 9.1 to 12.1 s in comments 13 to 18, session B's comment 18 11.1 s.

### 3.3 Model calls: number, duration, tokens (items 2, 8)

Session A (49 calls, 114.0 s):

| Task | Calls | Seconds | Mean s | p95 s | Max s | Input tokens | Cached | Output tokens | Reasoning | Incomplete |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DM-01 | 11 | 20.3 | 1.85 | 2.25 | 2.29 | 55,056 | 21,222 | 1,977 | 925 | 0 |
| CB-01 | 9 | 9.7 | 1.08 | 2.00 | 2.64 | 33,389 | 11,880 | 523 | 262 | 0 |
| CB-02 | 14 | 45.6 | 3.26 | 8.60 | 10.11 | 59,257 | 22,584 | 6,091 | 3,105 | 0 |
| CB-06 | 8 | 28.9 | 3.61 | 5.18 | 5.69 | 78,991 | 37,348 | 4,166 | 1,796 | 0 |
| CB-05 | 7 | 9.4 | 1.34 | 1.55 | 1.57 | 5,824 | 0 | 1,139 | 557 | 0 |
| **All** | 49 | 114.0 | | | | 232,517 | 93,034 | 13,896 | 6,645 | 0 |

Session B (92 calls, 267.9 s):

| Task | Calls | Seconds | Mean s | p95 s | Max s | Input tokens | Cached | Output tokens | Reasoning | Incomplete |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DM-01 | 26 | 57.2 | 2.20 | 4.74 | 4.94 | 123,720 | 56,259 | 8,173 | 5,442 | 3 |
| CB-01 | 28 | 71.7 | 2.56 | 5.29 | 7.13 | 99,263 | 42,625 | 10,125 | 7,937 | 1 |
| CB-02 | 14 | 63.8 | 4.56 | 9.34 | 10.61 | 77,371 | 22,584 | 11,073 | 5,545 | 0 |
| CB-06 | 17 | 63.7 | 3.75 | 7.19 | 7.28 | 196,826 | 90,246 | 11,714 | 3,184 | 0 |
| CB-05 | 7 | 11.4 | 1.63 | 2.90 | 3.44 | 6,144 | 0 | 1,357 | 732 | 2 |
| **All** | 92 | 267.9 | | | | 503,324 | 211,714 | 42,442 | 22,840 | 6 |

Movement-step calls are in neither table. In movement rounds the recorded calls are 5 or 6 (session A comment 5: 29,544 input and 2,907 output tokens; session B comment 7: 33,854 and 3,757).

**Latency model.** Pooled over 135 completed calls: `duration = 0.65 s (±0.06) + 5.12 ms (±0.12) per output token`, R² 0.93 (session A alone 0.67 s + 5.84 ms, session B alone 0.56 s + 5.03 ms). Adding input tokens to the fit gives no positive coefficient (95% interval for the input effect is entirely at or below zero after output tokens), so prompt size is a cost lever, not a latency lever. Reasoning is 48% of output tokens in session A and 54% in session B, about 154 of 382 model seconds (40%). The 0.65 s intercept is the network round trip, provider queueing and prefill together; it cannot be reduced by this application except by making fewer calls.

### 3.4 Provider latency against application latency (item 8)

| Layer | Evidence | Ordinary round |
| --- | --- | --- |
| Provider and network | Provider receipts: model wall 9.0 to 11.9 s of a 9.1 to 12.1 s round | about 10.3 s (98%) |
| of which fixed cost per call | intercept 0.65 s × 5 serial calls | 3.2 s |
| of which reasoning tokens | 550 tokens × 5.12 ms | 2.8 s |
| of which visible output tokens | 745 tokens × 5.12 ms | 3.8 s |
| Application | wall minus model wall, per round: median 0.07 to 0.09 s, maximum 0.22 s | about 0.1 to 0.2 s (1 to 2%) |
| HTTP layer | `http_elapsed_ms` minus operation `duration_ms`, 57 requests: median 1.7 ms, maximum 3.7 ms | negligible |

Heaviest application functions in the 5,565 trace rows of both sessions: `ComputedSpatialProvider.preview_batch` 282 calls, 905 ms in total (3.2 ms each); `CombatSessionService._execute_managed_round` 27 calls, 459 ms (17 ms each); `plan_context` 62 calls, 351 ms (5.7 ms each). The other traced functions are containers whose time is model time. No traced function touches SQL, and `aidm/test/test_b1_live.py` asserts no database access after fixture bootstrap.

### 3.5 Application components, scaling and the browser (items 1, 5)

Application time of the first declared round with scripted zero-latency models (median of three, ms; `scripts/benchmark_combat_round.py`):

| Party × foes | Combatants | Daylight | Darkness | Daylight, HTML trace on | Darkness, HTML trace on |
| --- | --- | --- | --- | --- | --- |
| 2 × 2 | 4 | 35 | 34 | 112 | 85 |
| 3 × 3 | 6 | 61 | 58 | 167 | 172 |
| 3 × 6 | 9 | 131 | 117 | 270 | 263 |
| 4 × 6 | 10 | 151 | 149 | 278 | 311 |
| 6 × 6 | 12 | 259 | 219 | 442 | 438 |
| 6 × 8 | 14 | 474 | 371 | 640 | 593 |
| 8 × 8 | 16 | 780 | 589 | 833 | 872 |

- Cost grows faster than linearly with combatants (4 to 16 combatants: 22× for 4×). At today's 7 to 10 combatants it is 0.06 to 0.15 s, consistent with the 0.07 to 0.22 s measured in the real traces.
- At 16 combatants, share of application time: geometry and movement 69.6% (daylight) and 68.2% (darkness), standard library and packages 23.6% and 24.0%, other AIDM code 3.9% and 3.5%, combat engine 1.8% and 2.5%, **illumination 0.6% and 1.2%**, party plan 0.3%, trace writing 0.1% and 0.2%, **Bookkeeper 0.0% and 0.1%**. `movement.resolve_moves` and `nonoverlapping` are the hot spots.
- Darkness is not slower than daylight (8 × 8: 589 against 780 ms); the reason was not investigated (fewer visible targets is the likely one).
- Arming the HTML trace adds roughly 0.05 to 0.3 s per round at these sizes. It is a development switch, off by default; the owner's traces were captured with it on.
- Movement-step stage, application part only: 0.55 s for six movers probing to the tool cap on both attempts (section 3.2).
- Browser (headless Chrome, software GL, loopback, so an upper bound on rendering cost only for that setup): request to last DOM mutation 25 to 41 ms with no long tasks; the GeoViewer is ready about 530 to 570 ms after START.
- SQL is not on the per-turn path (section 3.4).

### 3.6 What the turns were (item 3)

Session B's 25 DECLAREs by what the human-plan call decided:

| Turn class | Turns | Seconds | Share of time |
| --- | --- | --- | --- |
| Round with foe plan (6 movement, 1 ordinary) | 7 | 303.4 | 73% |
| Clarification asked (CB-01 `CLARIFY`) | 8 | 46.7 | 11% |
| Plan accepted, no foe round yet | 4 | 25.8 | 6% |
| Order unsupported (`UNSUPPORTED`) | 4 | 20.8 | 5% |
| No plan: DM-01 output budget exhausted (comment 6, turn lost) or no model call | 2 | 15.9 | 4% |

27% of the session's DECLARE time went to turns that did not produce a round. In session A, 5 of 12 timed DECLAREs were such turns and averaged 2.0 s (maximum 2.9 s). START and RESET also call CB-06 (STANDING): 5.7 s (A, START), 7.3 s (B, START) and nine RESETs in B at 2.1 to 7.2 s (29.5 s in all, mean 3.3 s).

## 4. Redundant calls, repeated context, repair attempts (item 3)

- **Repair and retry waste, session B:** six responses ran out of output budget (26.6 s of provider time) and seven calls were second or third attempts (20.5 s); together 37.5 s, 14% of model time. Session A had none. Specifics:
  - Comment 6: DM-01 returned `incomplete` at 800 of 800 output tokens three times with the same input (4,410 tokens each): 14.4 s, and the turn was lost.
  - Comment 5: CB-01 ran out at 1,200 of 1,200 (7.1 s), then succeeded in 2.9 s.
  - Comment 16: a lighting command ("Alho lights her lantern") made CB-01 return essentially the same `CLARIFY` three times (inputs of 4,002, 4,018 and 4,018 tokens): two redundant calls, 2.7 s.
  - Comments 12 and 13: one repair each (an extinguish order that cannot be represented; a `HOLD` carrying a path rejected as `MOVEMENT_PATH_REJECTED`).
  - Comments 34 and 39: CB-05 narration ran out at 250 of 250 tokens.
  These are from a build before the 23 to 24 Dec final integration corrections (lighting commands are now completed intentions), so the comment 12, 16 and similar patterns may already be fixed; no later dark trace exists to confirm.
- **CB-06 ROUND assessments changed nothing:** all 14 observed ROUND assessments returned all-zero hit and damage modifiers (13 with no effects, one with six effects and zero net modifiers). They cost 50.1 s of model time (mean 3.6 s). STANDING assessments do matter: 4 of 11 returned modifiers or effects (for example damage +1 for four gnolls). Whether a ROUND assessment can ever matter is a rules question, not a performance one (R6).
- **Repeated context:** each ordinary round sends about 29,000 input tokens across six calls. By a strict test (a long string value, 25 characters or more, appearing verbatim in two or more calls of the same round) 31 to 46% of the long text recurs; for CB-06 about 60% of its long strings are repeated from other calls. The real overlap is higher, because numbers, positions and short values are not counted. In the round examined (session A, comment 15) CB-06's `subjects` block is 71% of its input (13,775 of 19,484 characters) and the CB-02 hostile call's `actors` block is 8,129 of 13,444. Because input size has no measurable latency effect, trimming this saves cost, not time (R10).
- **Caching:** about 40% of input tokens are served from the provider cache (93,034 of 232,517 in session A, 211,714 of 503,324 in session B): the static instruction prefix. CB-05 never caches (its prompt is 800 to 1,000 tokens, under the provider's usual 1,024-token minimum). The request bodies carry no `prompt_cache_key`.
- **Batching:** CB-06 already assesses all combatants in one call; CB-02 already plans each side in one call. What remains serial is DM-01 then CB-01.

**Later evidence, 30 December 2026** (AIDM-DES-001.4.2, BON's live evaluation on `cbae58c`, technical log). Recorded for R2 and R3; nothing outside that Story was changed.

- Nine CB-02 plans for one creature, at the provider's default effort and the 1,200-token limit: two ended `incomplete` with 1,200 and 1,081 reasoning tokens, two more came within 45 tokens of the limit. One plan took three tries and 21.6 s. Its two failures were HTTP 200 replies, not outages, although the planner's code calls them `MODEL_UNAVAILABLE`. In the same log 24 hostile plans at `low` effort used 60 to 337 reasoning tokens.
- The approved plan of the party's own NPC has the same limit and effort, so the same risk. That is a case for R2.
- A retry after `incomplete` repeats the same facts at the same limit, and its repair reason, `MODEL_UNAVAILABLE`, does not tell the model that it ran out of space (R3).
- `alternative_reposition_options` offers points at exactly the full allowance with 15 digits. A model that copies one with fewer digits can exceed the allowance by a hair, which costs a repair call.

**Browser test of the same evening on `9d9bc84`** (technical log, 23:24 to 23:48 New York):

- The four plans of the charmed creature at `low` effort took 0.9 to 1.6 s with 53 to 149 reasoning tokens, each at the first try.
- In rounds 4 and 5, with foes walking in, 15.1 and 12.2 s passed between the reply to the hostile plan and its acceptance, without any logged call: the movement steps of section 3.2, still unrecorded (R1).
- Three declarations cost nine planner calls (16.8 s) only to be dropped. One of them now needs no planner call, the others one each.

**BON's spell UAT, 30 December 2026 to 1 January 2027** (technical log, 68 calls of CB-05). Recorded for R2 and R3:

- 63 stories arrived, one call failed at the provider (504), and **four were cut off at 250 output tokens and thrown away**, after 153 to 222 tokens of reasoning. One of them was the round in which the players should have read why a statue did not strike.
- The 63 that arrived used 90 to 238 tokens, a quarter of them more than 200. The limit is too close for ordinary stories as well.
- AIDM-DES-001.4.2 proposes 600 tokens for battles with casting only, without a retry. For all other battles 250 stays until the owner decides on R3.

## 5. Does it deteriorate? (items 5, 6)

**With the number of combatants.** The application scales faster than linearly but is small (section 3.5). CB-06 cost scales with subjects: 2.7 to 3.0 s with 4 subjects, 2.8 to 4.2 s with 7, 2.8 to 5.5 s with 9 (least squares over the 14 ROUND calls: 1.7 s + 0.27 s per subject). The movement stage does not scale with the number of movers (section 3.2).

**As combat progresses.** Within a fight the time falls, not rises: session A went 33.1, 19.0 s (foes closing) and then 12.1, 10.0, 9.1, 11.1, 9.4 s; its CB-06 subject count dropped from 7 to 4 and the call from 4.2 to 2.7 s. Casualties shrink the context. There is no evidence of per-round growth beyond a slow rise in DM-01's input (4,287 to 5,364 tokens over session B, +25%) that adds no latency.

**With the growth of the pipeline.** Each capability added a serial call or loop. CB-06 entered on 17 Dec (`86f6d9e`); collective CB-02 planning on 20 Dec (`4189d9d`); wave-batched per-combatant steps reached the live path on 20 Dec 23:04 UTC (`d51a1d4`) and began probing several routes per turn at 00:28 on 21 Dec (`ed0c3e3`). The first captured sessions with a DECLARE over 45 s are 21 Dec 23:10 and 23:27 (appendix A). Mean provider time per recorded call did not rise: 2.5 to 4.2 s per call in the nine sessions of 21 to 22 Dec, 2.9 s on 23 Dec and 2.3 s on 24 Dec. The deterioration is the structure of the round, not slower calls.

**Daylight and darkness.** Every request in both supplied sessions carries `"ambient": "DARKNESS"` with Alho's lantern, so **no post-lighting daylight trace exists**. The evidence available:

1. Application, controlled: darkness equal or faster than daylight (section 3.5).
2. Provider, pre-lighting: nine sessions captured 21 Dec to 22 Dec 18:48 (before lighting reached live combat, inferred from capture time; the summaries carry no build identity) include DECLAREs of 61.9, 71.7, 63.4 and 51.9 s and five HTTP deadline hits. Slow turns and deadline hits predate lighting.
3. Provider, per call: the lighting block is about 690 characters (roughly 170 tokens) per planning call; with no measurable latency effect of input size it adds no seconds. Mean provider time per recorded call was 2.5 to 4.2 s in the nine pre-lighting sessions and 2.9 s and 2.3 s in the two darkness sessions.
4. What the two dark sessions do show, and what they cannot: the movement stage varied 11-fold between rounds (4.8 to 53.7 s) and was longer in session B (median 34 s over 6 rounds) than in session A (4.8 and 14.3 s); CB-01 was slower in session B (median 2.27 s against 0.92 s, for plans as well as clarifications; 362 output tokens per call on average against 58, 78% of them reasoning). Scenarios, mover counts, commands and builds all differ between the sessions, so none of this can be attributed to lighting or to anything else.

The controlled comparison is a capture plan, not an existing result: same scripted commands, same build, ambient daylight against darkness, HTML trace armed, at least five movement rounds each (section 11).

## 6. Ranked bottlenecks

| Rank | Bottleneck | Evidence | Effect |
| --- | --- | --- | --- |
| 1 | Movement-step stage (serial tool loops, unrecorded until now) | 4.8 to 53.7 s, 25 to 76% of movement rounds, 40% of all combat-turn time; 4 of 8 movement rounds over the deadline | the cause of every 504 in the two detailed sessions |
| 2 | Five serial calls with reasoning | 3.2 s fixed cost + 2.8 s reasoning of a 10.3 s round; only CB-02 overlaps | ordinary rounds ≈ 10.5 s |
| 3 | CB-06 ROUND assessment | 3.1 s (29%) per round; 14 of 14 no net modifiers; 50.1 s of model time | largest single call on the critical path |
| 4 | Hostile CB-02 call in movement rounds | 4.7 to 10.6 s, 0.8 to 1.9K output tokens | 10 to 41% of a movement round (median 16%) |
| 5 | Failure handling | 37.5 s (14% of session B model time) in incomplete and repeated calls; one lost turn; the same facts resent with a generic repair reason | reliability, not speed |
| 6 | START and RESET standing assessments | 2.2 to 7.4 s each; 29.5 s over nine RESETs | UAT friction |
| 7 | Narration after the result | 1.3 s mean, 3.4 s worst | perceived time |
| 8 | Application, SQL, geometry, browser, trace | 0.07 to 0.22 s per round; ≤ 0.8 s offline at 16 | not a bottleneck |

## 7. Recommendations

Benefit figures are **estimates** from the measured latency model and the call timelines above, not measurements. Effort: S under half a day, M one to three days, L a new Story. None is applied by this Story. **Quick wins** (small, reversible, no prompt text change): R3, R5 and the language-task part of R2. **Structural** (design, tests and owner approval): R1, R4 and R6 to R9. R10 and R11 change cost and headroom, not latency.

| ID | Change | Estimated benefit | Risk | Effort | Decision |
| --- | --- | --- | --- | --- | --- |
| R1 | **Plan the opposition while the player decides.** Start CB-02 and the movement stage when a round opens for orders; consume the result only if the engine state version is unchanged, otherwise discard. The foe plan is independent of the human plan by design (`independent_plan` takes only the engine and the required actor ids; its parallel branch is "immutable pre-initiative facts and grants only"). | ordinary round about −2.8 s (−26%); movement round: most of the 5 to 54 s stage hides behind the player's thinking time | wasted calls when a prefetch is discarded (session B: 16 of 23 DECLAREs with a human-plan call never reached a foe round, session A 2 of 9, so prefetch per round, not per utterance); state-version check; background lifecycle on RESET and START; `engine._pending_collective_assessments` is scratch state; trace attribution | L | owner |
| R2 | **Reasoning effort and output budgets per task.** The request bodies carry no `reasoning` parameter, so every call runs at the provider default, which the responses echo as `effort: medium` (141 of 141 calls). Lower effort for DM-01, CB-01, CB-05 first; measure CB-02 and the movement steps in the isolated harness before touching them. | −0.5 to −0.9 s per ordinary round for the language tasks; up to −2.8 s if all reasoning went away (it will not) | tactical intelligence and rules accuracy; needs a live A/B of plan legality and quality | S to M | owner |
| R3 | **Never resend the same facts and budget after `incomplete`.** Retry once with a larger budget (DM-01 800 to 1,200, CB-05 250 to 500; `_invoke` allows up to 1,200), and record why. | removes the lost-turn class (1 of 25 in session B) and its 14.4 s | low; changes retry behaviour of live calls, not prompt text or schema | S | owner |
| R4 | **Bound the movement stage after measuring it.** Capture one dark 6-mover round with this build, then evaluate: round-trip cap per mover, several `stop_point` probes per round trip, skipping the step when the collective plan is already a valid destination, lower effort for steps. | potentially the largest; unknowable until the step rows exist | tactical intelligence of movement | M after measurement | owner |
| R5 | **Interim deadline.** Set `AIDM_REQUEST_TIMEOUT_SECONDS` to about 90 for the S25 UAT. | removes all 4 observed 504s (maximum 73.5 s); latency unchanged | a hung provider call can keep the browser waiting up to 90 s (per-call timeouts stay 10 and 15 s); today the client already polls the original outcome for up to 60 s after the deadline, so a 504 costs an uncertain-state wait, not the turn | none, configuration only | owner (the owner set 45 s deliberately, to allow for the player call) |
| R6 | **CB-06 ROUND.** In increasing risk: drop free-text reasons from zero rows; leave `HOLD` subjects out (10 of 58 session B subjects, 17%; none in session A); reuse unchanged subjects (only 19 of 65 subjects, 29%, repeat exactly between consecutive rounds, so at most about 1 s). | about −1.5 s for halving the output (mean 590 tokens) | rules accuracy; schema and prompt change under the prompt registry | M | owner and BON; **no skip logic for 4.7** |
| R7 | **Two-phase response.** Return the deterministic result as soon as the engine has executed, then the narration. | −1.3 s perceived (−12%) | client and API protocol change; keeps traceability | M | owner |
| R8 | **START and RESET.** Start the standing assessment at scenario load and join it before the first DECLARE. | up to the whole 5.7 to 7.4 s of START, perceived, if it finishes before the first DECLARE | standing modifiers must be in place before the first round resolves | M | owner |
| R9 | Merge DM-01 and CB-01 into one call. | −0.7 to −1.0 s | interpretation quality; prompt and schema change | M | owner; not for 4.7 |
| R10 | Prompt trimming and caching (CB-06 subjects, repeated blocks, `prompt_cache_key`). | cost only; no latency | low | S to M | owner |
| R11 | Geometry (`movement.resolve_moves`, `nonoverlapping`). | ≤ 0.8 s at 16 combatants | low | M | revisit above 16 combatants |

If R1, the language-task part of R2 and R7 were all adopted the ordinary round would be about 10.5 − 2.8 − 0.7 − 1.3 ≈ 6 s perceived. That is an arithmetic estimate, not a promise.

## 8. Proposed performance targets

| Measure | Measured now | 4.7 acceptance | After R1 to R3, R7 |
| --- | --- | --- | --- |
| Ordinary round (foe plan, no movement) p50 / p95 | median 10.6 s, maximum 12.1 s (n = 6) | p50 ≤ 12 s, p95 ≤ 15 s | p50 ≤ 8 s, p95 ≤ 11 s |
| Movement round, 3 to 6 movers | median 41 s, maximum 73.5 s (n = 8) | p95 inside the configured deadline | p50 ≤ 15 s, p95 ≤ 25 s perceived |
| Turn without a round (clarification, unsupported order, lighting command) | median 5.0 s, maximum 14.5 s (n = 18, session B); 8.0 s without the two budget-exhaustion cases | p95 ≤ 8 s | p95 ≤ 6 s |
| START or RESET | 2.2 to 7.4 s | ≤ 8 s | ≤ 4 s perceived |
| HTTP 504 at the configured deadline | 4 of 25 DECLAREs (session B) | 0 | 0 |
| Lost turns (budget exhausted on every attempt) | 1 of 25 | 0 | 0 |
| Application time outside model calls | 0.07 to 0.22 s per round in the real traces (HTML trace on); 0.6 to 0.8 s offline at 16 combatants (trace off) | ≤ 0.5 s at 12 combatants, ≤ 1.0 s at 16 (trace off) | same |
| Trace completeness | rows lost in earlier sessions | no model call omitted at 16 combatants | same |

## 9. Release assessment for iteration 4.7

- **Does not block 4.7 on correctness.** Nothing here touches rules accuracy, lighting, state integrity or traceability. A timed-out turn is not lost: in all four 504s the worker finished normally (`worker_outcome` `NEEDS_PLAYER_INPUT` after 73.5, 48.6, 55.7 and 54.4 s) and the client polls the original outcome for up to 60 s after the deadline (`recoverAfterDeadline`, 30 polls 2 s apart). Whether the player saw "Recovered original turn" is not in the trace.
- **Blocks a comfortable 6-mover lighting UAT in practice.** In session B 4 of 6 movement rounds returned 504 before the result. Either R5 is approved for the UAT, or BON is told to expect the error and the recovered turn.
- **Should be fixed or consciously accepted before release:** the lost turn (R3). It is cheap and does not change any prompt.
- **Recommended before the final lighting UAT:** one fresh capture on the build under test (section 11): S25 darkness and the same script in daylight. It both closes the daylight gap and gives the first per-round-trip view of the movement stage, which decides R4.
- **Not recommended for 4.7:** R1, R6, R8 and R9 (design changes with their own risk and approval) and any skip logic for CB-06.

## 10. Changes made in this story

All are behaviour-neutral: they change what is recorded, not what is decided.

- `aidm/combat/destination_step.py`: every movement-step round trip is recorded as a model row (`CB-02S`, request delta, response, tokens, cached and reasoning tokens, failures and incomplete responses as error rows; opaque reasoning by length only); a per-wave `resolve_side · wave N` span with each combatant's outcome summary; `stage_totals`; step threads named `combat-step_N` that inherit the trace context. Geometry tool calls inside a step are summarised, not itemised.
- `aidm/combat/collective.py`: `resolve_routes` is one row with the order, the attackers and every combatant's outcome (the failure reasons its docstring always promised), and the always-on `movement_timing step_stage` log line.
- `aidm/turn_trace.py`: `span` and `quiet`, and the 60-row model-call reserve (leaf Python rows stop at 340 of 400).
- `aidm/trace_performance.py` and `scripts/benchmark_combat_round.py` (including `--step-stage`): the two tools of section 2.
- Tests: new cases in `test_destination_step.py`, `test_collective_tactics.py`, `test_turn_trace.py`, `test_trace_performance.py`, `test_benchmark_combat_round.py`. Mutation checks (context copy removed, quiet removed around member planning and `stop_point`, failure recording removed, opaque content kept, unguarded recording, reserve removed, span not finishing, `resolve_routes` unwrapped) each failed the test written for them and were restored. Outcomes of `resolve_side` and `resolve_routes` are unchanged with and without a trace (asserted).
- Not changed: prompts, schemas, models, budgets, timeouts, SQL, the browser client, any rule.

Verification of this tree: see the pull request and the Airtable Test Results entry for the exact commit, the full-regression run id and the CI result.

## 11. How to capture the next trace

1. Use a build that includes the recording of section 10 (the head of PR #119 is PR #117 unchanged plus the recording; on `a46d6fa` alone the movement stage is again only a gap). Arm "AIDM HTML trace log" in the PEQUOD Control Panel (development mode only) on that build.
2. S25, ambient darkness: START, then the same scripted commands for at least five movement rounds. Repeat in ambient daylight with the same script and build. Do not mix scenarios in one session.
3. Run `python -m aidm.trace_performance <session folder> --markdown out.md`. The movement stage now appears as `CB-02S` rows under `resolve_side · wave N`, with round trips, tokens, `provider_s`, `geometry_tool_s` and unresolved combatants. With the trace off, the `movement_timing step_stage` log line gives the same totals.
4. Return the session folders (`summary.json` and the pages) to COSTA.

## 12. Limitations and owner decisions

- Both detailed traces are **darkness**; there is no post-lighting daylight sample. They come from different builds (23 and 24 Dec) and scenarios; **build identity is not recorded in the pages**.
- Movement-step calls were not recorded in either trace, so the stage is measured as a gap, not per round trip. Its internals (round trips per mover, revisions, waves) are unknown until the next capture.
- Eleven sessions are summary-only. The pre-lighting reading of nine of them is inferred from capture time.
- Offline application numbers use scripted zero-latency models and a sandbox browser with software GL on loopback; the movement-step stage was not exercised offline with a real transport. The sandbox has no provider access.
- No controlled comparison with an earlier accepted baseline was possible. The sandbox cannot call the provider (paid live runs need the owner's approval), the offline benchmark drives the lighting fixtures that `main` does not have (`aidm/illumination` is new in PR #117), and no earlier session has per-call detail. The nearest comparisons are Appendix A (DECLARE time of earlier sessions) and the per-call fits of the two detailed sessions.
- S25 in daylight and the larger S16 fixture were not run: both need live provider calls. Offline sizes up to 16 combatants (8 x 8, scripted models) stand in for a larger fixture.
- Benefit figures in section 7 are estimates from a latency model. Effects of reasoning or budget changes on tactical quality are unverified and need the live isolated harness.
- Owner decisions requested: R5 (interim deadline), R3 (retry policy), R2 (effort and budgets), whether R1 becomes a Story, and whether BON repeats the S25 capture on this build before the final lighting UAT.

## Appendix A. DECLARE time per captured session

Wall time of DECLARE operations from each `summary.json`. Mixed turn classes; movement-enabled or not is not recorded.

| Session | DECLAREs | Mean s | Median s | Max s | Over 45 s | HTTP 504 | Model calls | Retries | Validation failures | Error calls |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 21 Dec 00:43 | 7 | 9.2 | 11.9 | 15.0 | 0 | 0 | 31 | 0 | 0 | 0 |
| 21 Dec 11:40 | 5 | 6.7 | 3.9 | 18.6 | 0 | 0 | 14 | 0 | 0 | 0 |
| 21 Dec 11:58 | 7 | 14.1 | 5.2 | 32.4 | 0 | 0 | 26 | 0 | 0 | 0 |
| 21 Dec 23:10 | 3 | 35.3 | 39.2 | 61.9 | 1 | 1 | 16 | 0 | 0 | 0 |
| 21 Dec 23:27 | 2 | 38.4 | 38.4 | 71.7 | 1 | 1 | 12 | 2 | 3 | 2 |
| 21 Dec 23:31 | 10 | 12.5 | 12.0 | 33.2 | 0 | 0 | 44 | 3 | 6 | 0 |
| 22 Dec 15:31 | 11 | 23.2 | 13.4 | 63.4 | 2 | 2 | 55 | 0 | 2 | 0 |
| 22 Dec 17:05 | 9 | 10.4 | 5.7 | 30.7 | 0 | 0 | 33 | 2 | 4 | 0 |
| 22 Dec 18:48 | 8 | 15.8 | 5.3 | 51.9 | 1 | 1 | 25 | 0 | 0 | 0 |
| 23 Dec 00:18 (session B) | 25 | 16.5 | 7.2 | 73.5 | 4 | 4 | 92 | 7 | 12 | 4 |
| 24 Dec 17:48 (session A) | 15 | 7.6 | 2.9 | 33.1 | 0 | 0 | 49 | 0 | 0 | 0 |
| **All** | **102** | | | | **9** | **9** | | | | |

Two further sessions (22 Dec 21:21, 24 Dec 17:43) contain no DECLARE.
