# DES-018.7.2 — Collective enemy tactics

COSTA • Iteration 4.6.2 • PR #105 revision

## Evidence and responsibility

UAT01–06 passed at 0f74b09. Live UAT07 failed. The original six-goblin formation left G4/G6 without an attack in rounds 1–3. The available evidence does not establish that a legal individual route was possible. CB-02 already groups actors by side but elicits individual tactics, normal advance is rebound to a host-selected path, and unequal initiative resolves each mover against stationary allies. PR105 remains the mechanical oracle for swept paths and cumulative allowance.

## Call sequence

At the declaration boundary, retain CB-01 for human intentions and the separate allied NPC CB-02. For a hostile movement-enabled side use a single collective CB-02 packet. Round one requests a qualitative strategy assessment before the order rows in the same response. Subsequent calls receive that assessment, their own previous orders and actual outcomes; the model may update its assessment when justified by material changes. No intelligence score or species classifier. Missing evidence is explicitly unknown. No opposing orders or hidden statistics.

The packet contains sourced creature/ability descriptions, side observation, active own-side conditions and weapons/action offers, approved terrain and footprint dimensions/orientations, bounds, round grants, current contacts and graph version. Include only observed opponents and spatial objects. Supply exact coordinates in feet, no model tools or mechanical outcomes. Output is one complete strategy and one order per entitled side actor, an explicit path of absolute planar waypoints/destination or stationary action, a named attack target, and a brief tactical rationale. The model selects the maneuver. HR-010 remains source/condition/morale qualified; coordinated advance is legitimate purposeful repositioning.

Preview the side as a batch on the pinned starting snapshot. Validate every segment, grants, stale identity, obstruction identity and actual target eligibility. Treat proposed shortened paths/blocked or missing intended contacts as factual feedback. At most one collective repair before initiative, with all affected actors and prior proposal; model can accept a justified partial advance or choose new tactics. No per-obstacle calls. No extra action or dice. After initiative the declarations are frozen. At the actual side movement checkpoint recheck against current occupancy, truncate at first contact, and journal deviations for the next round. No mid-round attack re-selection introduced. Tie uses shared simultaneous sweep; unequal initiative executes each side's collective paths in its own movement phase. Ordinary player paths and existing allied control remain unchanged.

## Rules and authority

HR-006 v1.0 permits move + one melee/missile attack; HR-007 reserves defence without extra attacks; HR-008 v1.0 stops both movers at first contact on ties; HR-009 v1.1 preserves corpse positions and excludes dead occupancy. HR-010 v1.0 already permits REPOSITION with a concrete advantage and preserves morale/source/condition priority. No SQL or profile alterations required for collective unengaged paths. Source PM60 governs withdrawal/retreat; existing code prohibits normal movement from melee. Owner ruling required on whether moving by segments around an opponent with temporary loss of contact but the same start/end melee opponent is normal movement. Until approved, no such movement bypass. A rule change must be recorded by BON and selected through profile authority before live activation.

## Release gate

Keep PR105 isolated; preserve old controlled path/initiative tests, add collective contract, batch interception, strategy continuity, obstruction repair, formation and all initiative outcomes. The configured provider emits existing per-call audit timing/token receipts. Offline doubles cannot demonstrate live intelligence. BON/ESTER rerun original formations and comparative enemy descriptions on exact candidate SHA. Round 4 modifier/transport recovery stays with DES-014.
