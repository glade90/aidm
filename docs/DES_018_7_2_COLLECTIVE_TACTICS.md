# DES-018.7.2 — Collective enemy tactics

COSTA • Iteration 4.6.2 • PR #105 revision

## Evidence and responsibility

UAT01–06 passed at 0f74b09. Live UAT07 failed. The original six-goblin formation left G4/G6 without an attack in rounds 1–3. The available evidence does not establish that a legal individual route was possible. CB-02 already groups actors by side but elicits individual tactics, normal advance is rebound to a host-selected path, and unequal initiative resolves each mover against stationary allies. PR105 remains the mechanical oracle for swept paths and cumulative allowance.

## Call sequence

At the declaration boundary, retain CB-01 for human intentions and the separate allied NPC CB-02. For a hostile movement-enabled side use a single collective CB-02 packet. Round one requests a qualitative strategy assessment before the order rows in the same response. Subsequent calls receive that assessment, their own previous orders and actual outcomes; the model may update its assessment when justified by material changes. No intelligence score or species classifier. Missing evidence is explicitly unknown. No opposing orders or hidden statistics.

The packet contains sourced creature/ability descriptions, side observation, active own-side conditions and weapons/action offers, approved terrain and footprint dimensions/orientations, bounds, round grants, current contacts and graph version. Include only observed opponents and spatial objects. Supply exact coordinates in feet, no model tools or mechanical outcomes. Output is one complete strategy and one order per entitled side actor, an explicit path of absolute planar waypoints/destination or stationary action, a named attack target, and a brief tactical rationale. The model selects the maneuver. HR-010 remains source/condition/morale qualified; coordinated advance is legitimate purposeful repositioning.

Preview the side as a batch on the pinned starting snapshot. Validate every segment, grants, stale identity, obstruction identity and actual target eligibility. Treat proposed shortened paths/blocked or missing intended contacts as factual feedback. At most one collective repair before initiative, with all affected actors and prior proposal; model can accept a justified partial advance or choose new tactics. No per-obstacle calls. No extra action or dice. After initiative the declarations are frozen. At the actual side movement checkpoint recheck against current occupancy, truncate at first contact, and journal deviations for the next round. No mid-round attack re-selection introduced. Tie uses shared simultaneous sweep; unequal initiative executes each side's collective paths in its own movement phase. Ordinary player paths and existing allied control remain unchanged.

## Rules and authority

HR-006 v1.0 permits move + one melee/missile attack; HR-007 reserves defence without extra attacks; HR-008 v1.0 stops both movers at first contact on ties; HR-009 v1.1 preserves corpse positions and excludes dead occupancy. HR-010 v1.0 already permits REPOSITION with a concrete advantage and preserves morale/source/condition priority. No SQL or profile alterations required for collective unengaged paths. Source PM60 governs withdrawal/retreat; existing code prohibits normal movement from melee. Owner ruling 20 Dec: continuous contact throughout the path is mandatory. Implement a signed arc selected by CB-02 around a stationary circular melee opponent. Python proves exact anchor contact, swept obstacle clearance, arc length and scene bounds. Existing noncircular footprints remain valid for ordinary swept movement; contact arcs for those footprints are unsupported and fail closed. A moving anchor invalidates the declared arc at the actual phase. BON should record the interpretation in the rules register. Existing HR-006/008 movement/attack authority and HR-010 reposition allowance unchanged.

## Release gate

Keep PR105 isolated; preserve old controlled path/initiative tests, add collective contract, batch interception, strategy continuity, obstruction repair, formation and all initiative outcomes. The configured provider emits existing per-call audit timing/token receipts. Offline doubles cannot demonstrate live intelligence. BON/ESTER rerun original formations and comparative enemy descriptions on exact candidate SHA. Round 4 modifier/transport recovery stays with DES-014.

### BON / ESTER verification

On PEQUOD, use the exact candidate checkout, selected approved movement profile and original S25 six-goblin formation. Verify the fixture selector, movement authority receipt (profile and scene review refs), starting positions and footprint pins against the approved database snapshot. Record comparable three-round runs for the original formation and an independently approved instinct-driven creature formation. Do not change formation to manufacture successful contact. Collect CB-02 assessment and side order rows, complete proposed paths, batch preview obstruction IDs, committed paths, and actual eligible/attempted attacks. Report every model send, elapsed time, input/output token usage and repair reason from provider audit; distinguish transport retry from semantic proposal repair. Verify the first side assessment is included in the first CB-02, no extra assessment call on later rounds, and one side call per round except a bounded repair. Party NPCs and CB-01 continue separately. Where a path fails after initiative owing to intervening opposing movement, compare the next round's plan with the committed receipt. Live data and timings unavailable in the offline development environment. No claim of live success.

The contact-arc rule is implemented for circular footprints; live UAT07 remains outstanding. Controlled cases include an engaged fighter moving along the boundary and admitting another attacker.

## Restored LLM tactical authority — UAT07 reset (20 Dec 2026)

Principle: **the LLM is the tactician; Python is the mathematician, referee and executor.**

The repair at b22afc3 let the model answer `approach=true, movement=null` and had Python choose
the destinations. Live UAT07 (trace `20261220-202901-a425e6886cf6`) showed Python generating
conflicting destinations for G1/G4 and G3/G6. That commit (ca25659) is reverted by a new commit; it
remains in Git history.

Baseline: f5a0fd1 (collective planning, strategic assessment, swept batch validation and the
owner-approved contact arc). Retained unchanged: ESTER-accepted approach geometry (1823801,
d6236fc, 0f74b09), `preview_batch` validation, and the single whole-side obstruction repair
(feedback only; Python proposes nothing).

Changes in this revision (TASK-CB-02 1.8.0, BIND-CB-02 1.15.0, resource set 1.33.0):
- The collective prompt requires the model to choose target, destination and waypoints, to
  calculate each route length itself and to return it as `movement.calculated_distance_ft`, and
  to plan allies' routes and destinations jointly. It states that the referee will not choose
  destinations or reroute.
- `calculated_distance_ft` is parsed into `MoveIntent.claimed_feet`. It is a claim only and is
  never used for validation or execution; Python independently validates actual distance,
  allowance, footprint and obstacle intersections, bounds and attack eligibility.
- `approach=true` remains rejected in collective mode (`COLLECTIVE_PATH_REQUIRED`).

Isolated test: `python -m aidm.combat.test.live_cb02_isolated --approve-live --out DIR` makes
exactly one collective CB-02 call on the approved offline S25 six-goblin formation and records
the complete prompt, raw response, per-actor start/destination/waypoints, LLM-claimed and
Python-calculated distance, allowance, validation result, latency, tokens and an SVG. There is
no retry, repair, fallback or automatic correction.

## Per-combatant destination step with a stop-point tool (owner direction 20 Dec 2026, experimental)

The isolated CB-02 test on `gpt-4.1-mini` (one sample) gave 4 of 6 legal routes first time. The two
failures were different problems, now separated:

1. **Wrong destination.** The team call fixes each combatant's target and rough intent. One combatant
   at a time then resolves its precise destination (`aidm/combat/destination_step.py`). Python validates:
   the swept path is legal against obstacles, non-moving creatures and the **already-fixed destinations
   of earlier combatants** (treated as obstacles); the destination is exactly where the route stops;
   melee contact with the target is achieved, or else the route is closer to the target and uses the
   full allowance.
2. **Wrong distance.** The model gets a read-only `stop_point(destination, waypoints)` tool that reports
   the exact stop point along its path (allowance, first contact, blocker ids, bounds) and whether
   melee contact is achieved. It measures only; it never chooses or changes a destination.

A failed validation is returned to that combatant, with the specific reason, for exactly one revision;
a second failure is reported, never corrected by Python. Unresolved allies are obstacles at their
current positions. Not wired into the session or prompt registry. Run:
`python -m aidm.combat.test.live_cb02_isolated --approve-live --stepwise --out DIR [--model NAME]`.

First stepwise sample (gpt-4.1-mini): 5 of 6 combatants legal first time; G6 failed twice although three of the tool's
own stop points for it would have been accepted. Tweak: each tool result now carries `answer_if_chosen`, `would_be_accepted`
with the validation reason, and `tool_calls_remaining`; the cap is 8 calls; the prompt tells the model to return a tool
result's answer unchanged and never a point no tool returned. Validation is unchanged and still decided by the model's choice.

Second stepwise sample: 5 of 6 placed, G4 failed twice (and G6 once) after exhausting the tool calls and then returning
coordinates no tool had returned. A legal route existed for G4 (full allowance along y=7). The final answer is now
`chosen_result`: the number of the measured tool result whose route the model selects; the host copies that result's
destination and waypoints. The model can no longer invent coordinates; it still decides which measured route to use.

## Three-stage destination step (owner direction after stepwise samples)

Owner direction: the group decides a target; each combatant then chooses a non-conflicting
melee spot on the target (regardless of distance); then the combatant is moved toward that spot,
avoiding collisions and stopping when the allowance is exhausted.

- Stage 1 (team call): target and weapon per combatant. Unchanged.
- Stage 2 (per combatant, sequential): the model calls the read-only `contact_slots` tool, which lists
  the 12 clock positions on the target's contact ring with `free`/`conflict` and straight distance.
  The model chooses; Python never picks. A slot overlapping an opponent, solid object, bounds, or an
  earlier combatant's goal or final position is not free and is rejected as `GOAL_CONFLICT`.
- Stage 3: the model supplies destination and waypoints and measures them with `stop_point(goal_slot,
  destination, waypoints)`, which returns where the route actually stops (allowance, blockers, contact)
  and whether it would be accepted. The final answer is a numbered tool result (`chosen_result`).
- Validation (reasons returned to that combatant only, one revision, no Python correction):
  `GOAL_CONFLICT`, `PATH_ILLEGAL`, `DESTINATION_NOT_REACHED`, `NOT_DIRECT_ENOUGH` (route ends farther from
  the goal than the straight reference, so padding bends are refused), `SHORT_OF_CONTACT`.
- Development test only; not UAT evidence. Not merged; owner review required.


## Draft routes removed; wave batching (owner direction after the 10-run batch)

- The CB-02 team call (TASK-CB-02 1.9.0, BIND-CB-02 1.16.0, resource set 1.34.0) now chooses target, weapon and
  reason only. `movement` is null, `approach` is false, and a route or distance claim in that call is rejected
  (`COLLECTIVE_ROUTE_NOT_ACCEPTED`). The ten-run baseline showed 5/10 team-call batches rejected, with distance
  claims off by up to 24 ft; the stepwise stage ignored those routes in all ten runs.
- After the team call, every ATTACK_MELEE actor not already in contact with its target is planned by the
  per-combatant step (`contact_slots` then `stop_point`). Engaged actors get no step and no movement.
- Waves: as many combatants per wave as possible, never two on one target (`plan_waves`). Two attackers per
  target give two waves; six attackers on one target give six. Members of a wave plan concurrently against the same fixed
  earlier waves, then are settled in order: each is re-validated against earlier waves and accepted wave-mates, and a
  clash gets that one combatant its single revision with the specific reason. Nothing is corrected by Python.
- A combatant that still fails fails the plan (`MOVEMENT_STEP_FAILED` with the reason). No resolver configured fails the
  plan (`STEP_RESOLVER_UNAVAILABLE`). There is no fallback.
- Removed with this change: model-supplied contact arcs in collective mode (the engaged-reposition capability is
  not offered by the team call; engaged actors stay put or attack). Needs an owner decision before UAT if arcs matter.
- Not yet measured: live wall time with waves. The step calls use the provider transport directly, so they do not pass
  through the provider audit or request guard.

## Wave ordering, deferral and slots in context (after the second 10-run batch)

Ten-run batch on the waves build: 59/60 placed, 56/60 first-attempt legal, mean 27.7 s wall per side, 4/10 runs over the 30 s
turn deadline (worst 36.2 s). The one unplaced goblin (run 2) planned concurrently with a wave-mate whose final spot then blocked
its line, and its single revision failed.

- Waves are ordered by distance: the closest attacker of each target is in wave 1, the second closest in wave 2, and so on, and
  members of a wave are settled closest first.
- A route that is legal against the earlier waves but conflicts with a wave-mate already settled (blocked by it, or competing for
  the same spot) is not corrected and does not spend the revision. The combatant moves to the next wave and plans again with the
  wave-mate fixed. If that wave already holds an attacker of the same target, that attacker is bumped to the following wave, and
  so on; a new wave is created when needed. Every wave settles at least its first member, so this terminates.
- The `contact_slots` list is given in each combatant's starting context (computed at the start of its wave, and again for a
  revision or re-plan) instead of being a tool call. `stop_point` is the only tool. This removes one model round-trip per combatant.

Third batch (waves, distance order, slots in context): 59/60 placed, 58/60 first-attempt legal, mean wall 24.9 s per side
(2/10 runs over 30 s, worst 37.7 s), tool calls 9-19, mean input 45k tokens. One goblin unplaced (run 7): the team call sent the
farthest goblin (G6) at the farthest opponent (alho), its straight line crossed a wave-mate's swept route, it was deferred
to wave 3 correctly, and then tried only straight lines to seven different goal spots, never a waypoint, in both attempts. Its
revision feedback said "SHORT_OF_CONTACT", which hid the cause. Change: a route stopped by a creature now says
`BLOCKED: ... stopped by <ids> ... add a waypoint that goes around the blocker`, `stop_point` lists the blockers with their start
and (if fixed) final positions, and the step instruction says a different goal spot rarely fixes a blocked line.

Owner rulings after the third batch: (1) no tactical nudge in the team call; (2) a goblin whose step fails twice stays stationary: its
order becomes HOLD (no weapon, no target) with `tactical_reason` "Movement step failed twice (<last reason>); remains stationary.",
a `collective_step_failed` warning naming the actor, target and both validation reasons, and the same reasons in the route trace
(`stationary`). The rest of the side is unaffected. A missing step resolver still fails the plan (`STEP_RESOLVER_UNAVAILABLE`).

Fourth batch on gpt-4.1-mini (build 5639426, BLOCKED feedback): 8/10 runs placed everyone, 56/60 first-attempt legal, mean wall 29.9 s,
4/10 runs over 30 s (worst 59.5 s). The two unplaced goblins (runs 3, 4) failed both attempts with the explicit BLOCKED message
and still never proposed a waypoint: the model's limit with this task, not feedback wording. Six deferrals fired and all recovered.
gpt-4.1-mini is deprecated, so the harness gained `--reasoning-effort` (optional `reasoning.effort` for both the team call and the
steps; test-harness only), provider errors and incomplete responses in a step are now reported with the provider's own text instead of
raising, and the next batch uses `--model gpt-6-luna`.

## Harness-only experiments: tool-call cap and reasoning escalation

Run 4 of the 10-run `gpt-6-luna` batch used 21 tool calls: one goblin (G6, far target, boxed in by two wave-mates)
spent 12 of them (8 on its first attempt, which reached the cap, then 4 on the revision) and 39 s of the 49.7 s step
time. Luna does use waypoints and does recover from a BLOCKED result, but by trial and error.

Three harness flags exist to test whether the tail can be shortened without adding Python corrections. They are
empty/unset in production and change no behaviour unless passed to `live_cb02_isolated`:

- `--max-tool-calls N` overrides `MAX_TOOL_CALLS` (default 8) for the test.
- `--escalate-after-blocked EFFORT` sets `reasoning.effort` for every later round of a step once a `stop_point`
  result was BLOCKED.
- `--escalate-revision EFFORT` sets `reasoning.effort` for the revision attempt (the one carrying the validation reason).

The effort used on each round is recorded as `efforts` in each attempt of `report.json`.

### Escalation batch (Luna, cap 5, effort `high` after BLOCKED and on revision)

9/10 placed, 58/60 first-attempt legal, mean 23.9 s per side (baseline Luna 21.9 s). Two failures were not about routing:
the per-request `max_output_tokens` (1500) includes reasoning tokens, so at `high` effort the model was cut off
(`INCOMPLETE_RESPONSE`) in runs 6 and 7 (G6, in run 6 on its revision, leaving G6 stationary). The result is confounded.
`--max-output-tokens N` (harness only) now lifts that cap, and truncated responses' tokens are counted in the step totals.

### Measuring tool reports more facts, and several routes per turn (option 3)

The slow case is trial and error: one blocked line per model turn. Three changes, all measurement, none chooses a route:

- A BLOCKED `stop_point` result lists each blocker's whole fixed `track_ft` (start, waypoints, end) with its footprint,
  not just its start and final positions.
- (Removed again, see below.) Every result briefly gave `best_possible_remaining_ft` and `lost_to_obstruction_ft`.
- The step instructions ask the model to test several routes in the same turn (parallel `stop_point` calls, for example
  one on each side of the blocker). The cap still counts calls; calls beyond it in one turn are answered with
  `TOOL_CALL_LIMIT`.

Python still validates only. Untested live at this commit.

First probe batch, run 3: 29 tool calls and 51.7 s of step time. Luna does issue parallel calls, but it chased
`lost_to_obstruction_ft` towards zero after it already held a legal route (G5 had an accepted route at call 4 and spent
three more calls to gain 0.4 ft). Both fields were removed; blocker tracks and the parallel-probe instruction stay.

## Turn deadline and team-call reason (owner decisions, 2026-12-21)

- The default `AIDM_REQUEST_TIMEOUT_SECONDS` is raised from 30 to 45 s (`aidm/config.py`, `.env.example`,
  `docs/CONFIGURATION.md`) so a turn can hold the player's declaration call plus the collective plan. Measured on the
  offline S25 fixture with `gpt-6-luna`: mean 19.7 s and slowest 27.3 s for the monster side alone (10 runs); the player
  call is not yet timed. A `.env` or launcher that sets the variable explicitly overrides the default. As before, a turn
  that times out may still complete in its worker: no rollback is implied (see DES-018.7 notes).
- In collective mode the team-call schema now requires `tactical_reason` to be a string (it was nullable). One of ten Luna
  runs returned null for all six orders, which `validate_order` rejects (`UNJUSTIFIED_TACTICAL_MANEUVER`) for coordinated
  moves; the schema, not Python, now prevents it.

### Default live model (owner decision, 2026-12-21)

`aidm/config.py` `DEFAULT_LLM_MODEL = "gpt-6-luna"` is used when `AIDM_LLM_MODEL` is unset or blank. It does not enable
live mode (`AIDM_LIVE_LLM`). An explicit `AIDM_LLM_MODEL` in the environment or a development `.env` overrides it, so a
local `.env` that still names `gpt-4.1-mini` must be edited or cleared to take effect.
