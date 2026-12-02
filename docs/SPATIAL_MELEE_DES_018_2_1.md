# DES-018.2.1 — Melee eligibility and shared fixture graph

Owner decision 2 Dec 2026: store an independent required Boolean
`melee_eligible` on every spatial edge, alongside distance and LOS. It is
not a rule derived from distance, visibility or weapon reach.

The existing fixture authoring seam (BattlegroundDefinition) now constructs
a complete symmetric actor graph for every legacy fixture. Each runtime
CombatEngine and scripted MockEncounterState owns an isolated provider.
Legacy melee rows are retained solely as authoring inputs for backwards
compatible tests; the engine uses the graph for allowed targets and
revalidates the graph before executing a melee command. Missing relations
fail closed. Explicit graph fixtures take precedence over the legacy rows.
B1 admission also reads the graph. New tests can author true or false
independently of the other edge attributes.

The migration uses **synthetic test facts**, not B1 map measurements:
nodes use a synthetic frame, sequential y positions at five-foot intervals,
and default edges are five feet in the same zone, twenty feet across zones,
with clear LOS unless the fixture supplies a known alternative. These are
independent authored conventions, not computed geometric separations.
Known authored zone distances/visibility are retained; historical unknown
zone query results are unchanged by the synthetic graph. Previously
explicitly eligible opposing pairs remain true; unapproved pairs, including
same-side pairs, are false. The graph provenance is
SYNTHETIC_LEGACY_COMBAT_FIXTURE. Use separately authored snapshots for
meaningful range/LOS assertions rather than treat these placeholder values
as a map oracle. No movement, reach, disengagement, real geometry or
new spell/missile rules are introduced.

All combat engine/session entry points share the same construction seam,
including generic catalogue battles and the five approved B1 runtime
fixtures. Tests cover canonical, variable, scripted and reviewed B1/catalogue
examples; PEQUOD private review data and live deployment are separate checks.

Run `python -m aidm.test_runner` for full Python regression and the
existing CI Node browser tests. No new BON UAT unless behavior changes.
