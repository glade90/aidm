# DES-018.7.2 — Collective enemy tactics

COSTA • Iteration 4.6.2 • PR #105 revision

## Evidence and responsibility

UAT01–06 passed at 0f74b09. Live UAT07 failed. The original six-goblin formation left G4/G6 without an attack in rounds 1–3. The available evidence does not establish that a legal individual route was possible. CB-02 already groups actors by side but elicits individual tactics, normal advance is rebound to a host-selected path, and unequal initiative resolves each mover against stationary allies. PR105 remains the mechanical oracle for swept paths and cumulative allowance.

## Call sequence

At the declaration boundary, retain CB-01 for human intentions and the separate allied NPC CB-02. For a hostile movement-enabled side use a single collective CB-02 packet. Round one requests a qualitative strategy assessment before the order rows in the same response. Subsequent calls receive that assessment, their own previous orders and actual outcomes; the model may update its assessment when justified by material changes. No intelligence score or species classifier. Missing evidence is explicitly unknown. No opposing orders or hidden statistics.

The packet contains sourced creature/ability descriptions, side observation, active own-side conditions and weapons/action offers, approved terrain and footprint dimensions/orientations, bounds, round grants, current contacts and graph version. Include only observed opponents and spatial objects. Supply exact coordinates in feet, no model tools or mechanical outcomes. Output is one complete strategy and one order per entitled side actor, either a semantic approach (referee-computed route), an explicit path of absolute planar waypoints/destination, or a stationary action, a named attack target, and a brief tactical rationale. The model selects the maneuver. HR-010 remains source/condition/morale qualified; coordinated advance is legitimate purposeful repositioning.

Preview the side as a batch on the pinned starting snapshot. Validate every segment, grants, stale identity, obstruction identity and actual target eligibility. Treat proposed shortened paths/blocked or missing intended contacts as factual feedback. At most one collective repair before initiative, with all affected actors and prior proposal; model can accept a justified partial advance or choose new tactics. No per-obstacle calls. No extra action or dice. After initiative the declarations are frozen. At the actual side movement checkpoint recheck against current occupancy, truncate at first contact, and journal deviations for the next round. No mid-round attack re-selection introduced. Tie uses shared simultaneous sweep; unequal initiative executes each side's collective paths in its own movement phase. Ordinary player paths and existing allied control remain unchanged.

## Rules and authority

HR-006 v1.0 permits move + one melee/missile attack; HR-007 reserves defence without extra attacks; HR-008 v1.0 stops both movers at first contact on ties; HR-009 v1.1 preserves corpse positions and excludes dead occupancy. HR-010 v1.0 already permits REPOSITION with a concrete advantage and preserves morale/source/condition priority. No SQL or profile alterations required for collective unengaged paths. Source PM60 governs withdrawal/retreat; existing code prohibits normal movement from melee. Owner ruling 20 Dec: continuous contact throughout the path is mandatory. Implement a signed arc selected by CB-02 around a stationary circular melee opponent. Python proves exact anchor contact, swept obstacle clearance, arc length and scene bounds. Existing noncircular footprints remain valid for ordinary swept movement; contact arcs for those footprints are unsupported and fail closed. A moving anchor invalidates the declared arc at the actual phase. BON should record the interpretation in the rules register. Existing HR-006/008 movement/attack authority and HR-010 reposition allowance unchanged.

## Release gate

Keep PR105 isolated; preserve old controlled path/initiative tests, add collective contract, batch interception, strategy continuity, obstruction repair, formation and all initiative outcomes. The configured provider emits existing per-call audit timing/token receipts. Offline doubles cannot demonstrate live intelligence. BON/ESTER rerun original formations and comparative enemy descriptions on exact candidate SHA. Round 4 modifier/transport recovery stays with DES-014.

### BON / ESTER verification

On PEQUOD, use the exact candidate checkout, selected approved movement profile and original S25 six-goblin formation. Verify the fixture selector, movement authority receipt (profile and scene review refs), starting positions and footprint pins against the approved database snapshot. Record comparable three-round runs for the original formation and an independently approved instinct-driven creature formation. Do not change formation to manufacture successful contact. Collect CB-02 assessment and side order rows, complete proposed paths, batch preview obstruction IDs, committed paths, and actual eligible/attempted attacks. Report every model send, elapsed time, input/output token usage and repair reason from provider audit; distinguish transport retry from semantic proposal repair. Verify the first side assessment is included in the first CB-02, no extra assessment call on later rounds, and one side call per round except a bounded repair. Party NPCs and CB-01 continue separately. Where a path fails after initiative owing to intervening opposing movement, compare the next round's plan with the committed receipt. Live data and timings unavailable in the offline development environment. No claim of live success.

The contact-arc rule is implemented for circular footprints; live UAT07 remains outstanding. Controlled cases include an engaged fighter moving along the boundary and admitting another attacker.

## Referee route authority — UAT07 repair (candidate after f5a0fd1)

**Root cause.** UAT07 at f5a0fd1 failed before Round 1 initiative after three whole-side CB-02 attempts (~24.4 s). The architecture made the model do geometry Python can do exactly, and then discarded the whole side's plan on any single slip: (1) the prompt required hand-written waypoint lists, so a path summed beyond the actor's allowance (`MOVEMENT_PATH_REJECTED` / `ALLOWANCE_EXCEEDED`); (2) the model fell back on the legacy semantic `approach=true`, which the collective parser rejected outright (`COLLECTIVE_PATH_REQUIRED`) although `best_approach` already computes that route; (3) every per-actor geometry rejection aborted the side's proposal and spent one of three attempts, with no deterministic degradation. The cause of the third logged failure is not in the repository (trace is a git-ignored report); the same code path covers allowance, bounds, plane and disengage rejections.

**Division of labour.** The model decides objectives, targets, weapon/action and tactical intent, and may name a deliberate lane. Python calculates and validates all movement geometry:

- `approach=true`, `movement=null` is accepted in collective mode; the existing bounded detour search (`best_approach`) computes the route, then the whole side is previewed and swept together as before.
- An explicit path is fitted by `collective.fit_route`: it is stopped at the actor's allowance, at the footprint bounds, and held on the actor's plane. The result is always a prefix of the proposed route; nothing is invented. Contact arcs are clipped to the allowance. First contact is still resolved by the existing sweep.
- If an explicit ordinary melee path is still rejected (for example a linear move out of melee), the order keeps its actor, weapon and target and is replaced by the referee's approach route. Arcs, missile and other actions are never rewritten.
- Adjustments are logged (`collective_route_adjustment`) and are given to the model with the single collective repair when one occurs; on their own they cost no extra model call.

No rule, allowance, phase order, initiative handling, HR-006/008/009/010 or contact-arc ruling is changed, and no extra movement or attack is possible. The prompt (TASK-CB-02 1.7.0) now tells the model not to compute path lengths, allowances or bounds.

**Verification added.** `aidm/combat/test/test_collective_tactics.py` reproduces each failure class on f5a0fd1 (seven tests fail there with the UAT07 error codes) and passes on the candidate: semantic approach under every initiative outcome, over-allowance path, out-of-bounds/non-planar path, geometry rejection fallback, repair feedback, arc clipping and an unchanged legal path.
