# DES-018.2 — Shared mocked spatial provider

Technical Build; synthetic fixture facts only. Not a map, movement engine, LOS
calculator or rule engine. No LLM, DB, UI, spell or missile execution.

Updated by [DES-018.2.1](SPATIAL_MELEE_DES_018_2_1.md): all combat fixture families now use the shared mock, with explicit melee eligibility on each edge.

## Consumer contract

```python
from aidm.combat.fixtures import canonical_spatial_three_vs_three
from aidm.geometry import SpatialError

fixture = canonical_spatial_three_vs_three()
graph = fixture.encounter.battleground.spatial_provider()
version = graph.snapshot().graph_snapshot_version
try:
    fact = graph.get_relation("alho", "orc-01", expected_version=version)
except SpatialError:
    # Consumer blocks/clarifies; never assumes a distance or clear LOS.
    raise
assert (fact.distance_ft, fact.has_line_of_sight, fact.melee_eligible, fact.graph_snapshot_version) == (5, True, True, 1)
```

Each node has an explicit stable entity ID, kind (actor/object/area_origin),
area and local frame, and finite x/y/z coordinates in feet. The edge carries
an independently authored direct distance in feet, a required Boolean LOS,
and a separate required Boolean melee eligibility.
This mock stores symmetric edges once; duplicate or contradictory pairs are
invalid. There is no directional inference contract for a future directional
provider. Lookup uses an indexed unordered pair, not coordinate math or paths.
Missing data, invalid inputs, incompatible frames and stale versions fail with
typed SpatialError codes. Consumers pin the same expected_version for related
queries and discard the decision if any lookup fails. This is a trusted
internal interface, not a player-facing visibility projection.

BattlegroundDefinition accepts an optional immutable SpatialSnapshot and
validates actor IDs against the existing fixture placements and all node areas
against the fixture area. spatial_provider() constructs an isolated provider
for each session; callers retain it for that session. Legacy fixture inputs now
produce a complete, explicitly synthetic graph under DES-018.2.1; genuinely
missing edges in an explicit snapshot remain unknown. The new
original 3v3 fixture has six actors, an object and an area origin, 28 authored
edges and all LOS true. No legacy combat behaviour is modified.

## Versioned updates

```python
from dataclasses import replace
from aidm.geometry import SpatialEdge
before = graph.snapshot()
alho = next(n for n in before.nodes if n.entity_id == "alho")
after = graph.update_nodes(
    (replace(alho, x_ft=1),),
    (SpatialEdge("alho", "orc-01", 4, False, False),),
    expected_version=before.graph_snapshot_version,
)
assert graph.get_relation("alho", "orc-01", expected_version=2).distance_ft == 4
# Other Alho edges are now unknown; unaffected edges persist.
```

Updates validate all inputs before atomic publication under a lock. Every old
edge incident to an updated node is invalidated unless explicitly resupplied.
New area-origin nodes can be inserted through the same update method. New
sessions start from the original immutable fixture. Version numbers are local
to a provider, not global campaign identifiers.

## Rule boundary and test evidence

The consumer, not Geometry, checks range, LOS requirements, targeting and
area membership; caster-only actions need not query enemy edges. T01–T05
exercise authored lookup, invalid/unknown inputs, false LOS, coherent updates,
missile-like range boundary and area-origin boundary with arbitrary roster sizes.
The illustrative owner-approved circular Sleep overlay is radius 22.5 ft
(inclusive), caster range 240 ft (inclusive), distinct from the original
40 x 40 ft square footprint; these are consumer test values, not rules added
to the provider. No spell effect or rule-table verification is claimed.

Run:
```sh
python -m pytest aidm/combat/test/test_spatial_mock.py -q
python -m aidm.test_runner
```

Full regression and applicable Node checks required before ALEK technical
acceptance. No BON UAT for this story. Missile, spell execution and spatial
intention preflight retain their own functional integration/UAT.
