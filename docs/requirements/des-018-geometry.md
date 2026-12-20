# AIDM-DES-018 — Shared Geometry Engine architecture v1.0

> Historical OneNote design baseline, migrated 20 December 2026. Original status retained; later approved decisions and implementation guides take precedence. Airtable governs live story status.

<div>
			<p><span>AIDM-GEO-001 v1.0 | BON | 13 December 2026 | Iteration 4.5 | 30m estimate | ALEK acceptance pending</span></p>
			<p>Reviewed exact integrated main <a href="https://github.com/glade90/aidm/commit/907c15c6ddb3205223f4f01e79920e6e62362f22">907c15c6ddb3205223f4f01e79920e6e62362f22</a>, geometry.py, missile.py, SPATIAL_MOCK_DES_018_2.md, SPATIAL_MELEE_DES_018_2_1.md, accepted DES-006 and current Airtable 018 family scope. DES-005 and 006 Complete. Design only; source-specific combat mechanics deferred to 018.1/.6/.2.4.</p>
			<h2>1. Purpose and bounded scope</h2>
			<p>Single deterministic Python Geometry Service owns encounter-local spatial positions and relations. Reuse existing SpatialProvider; no LLM geometry calculator, separate state store, remote service, database or new framework. Sprint 4: bounded open-space scene, actor and simple positioned object nodes, direct separation, geometric LOS, melee reach facts, cover, legal movement, later illumination and player-safe inspector. Full walls, doors, room/corridor topology, navigation, search, complex collision/occlusion and cross-encounter mapping deferred. Preserve area/frame and object-kind extension seams; 10-ft sparse addressing is future map indexing, not a mandatory movement grid or rounding of coordinates. Existing plan 4.7 viewer 2D XY first increment with Z retained governs release; earlier requested 3D orbit remains future extension unless ALEK/owner explicitly reconciles scope. No change to approved viewer allocation.</p>
			<h2>2. Existing model and actual gaps</h2>
			<p>SpatialNode(entity_id,kind,area_id,frame_id,x_ft,y_ft,z_ft) frozen; actor ID equals encounter_actor_id; kinds actor/object/area_origin. SpatialEdge stores symmetric unordered pair, distance_ft, Boolean has_line_of_sight and independent Boolean melee_eligible. SpatialSnapshot has graph_snapshot_version, immutable node/edge tuples and provenance. MockSpatialProvider indexes pairs, rejects invalid/missing/stale/foreign-frame queries, atomically replaces nodes and incident edges. Existing mock coordinates and edge values independently authored; legacy B1 synthetic graph NOT map geometry. Keep approved stationary fixture behavior; explicit computed-mode fixtures opt in, never silently reinterpret legacy coordinates. Current missile.resolve_scene_facts uses graph distance and LOS plus separate directional CoverFact in scene, including target_immobile and penalty; 018.1/.8 must reconcile cover input and rule authority, not create two competing geometry truths. Current mock has no real collision, derived distance, directional observer visibility, light, public graph projection or legal movement API.</p>
			<h2>3. Authoritative scene and graph architecture</h2>
			<table>
				<tr>
					<td><span>Logical value</span></td>
					<td><span>Contract</span></td>
				</tr>
				<tr>
					<td>Scene/frame</td>
					<td>Encounter/session ownership, area_id, frame_id, local origin/axes convention, feet, bounded open-space extents, explicit completeness/provenance. Proposed Cartesian local frame x/y horizontal, z elevation, z=0 for planar fixtures; no global map transforms or mandatory grid snapping. Exact bounds/occupancy in 018.6.</td>
				</tr>
				<tr>
					<td>Nodes</td>
					<td>Reuse SpatialNode and stable IDs. Actor state links by ID only, no duplicate coordinates. Objects use separate instance ID, minimal optional footprint/material/physical and visibility facts from 018.5; absent footprint is unknown, not zero-sized or transparent. Area origins/impact points typed, not combatants.</td>
				</tr>
				<tr>
					<td>Relationships</td>
					<td>Indexed pair facts with distance in feet, geometric LOS, melee eligibility/reach context, cover fact where supported, graph version and provenance. Distance symmetric; current mock Boolean relation compatible. Direction-dependent cover/observer visibility/weapon-specific rule context must not be collapsed into a symmetric fact; use ordered query or separate scoped fact when needed. Missing individual facts explicitly UNKNOWN via typed result/error; never coerce to false/zero/clear. 018.1 chooses minimal compatible representation and numeric tolerances.</td>
				</tr>
				<tr>
					<td>Provenance</td>
					<td>Distinguish authored mock, calculated geometry and authored obstacle/rule inputs per relevant fact or coherent snapshot; never relabel synthetic legacy B1 coordinates as real map measurements. No hard-coded species or encounter.</td>
				</tr>
				<tr>
					<td>Lighting / perception</td>
					<td>Separate geometric LOS, illumination and observer/player knowledge. Clear LOS does not imply visible in darkness. Later 018.2.4/.3 uses source-approved light source position, active state, duration/clock and authorised illumination facts with spatial version. Do not infer torch radius, infravision or cover penalties here.</td>
				</tr>
			</table>
			<p>Keep indexed materialised graph for bounded encounters, not a physics simulation; direct distance calculated from authoritative coordinates in computed mode, exact metric and boundary rules in 018.1. Compute on scene creation/accepted spatial changes, not from LLM or browser. No need for graph database. Current complete pair graph scales quadratically; future larger dungeon may use sparse/lazy indexing without changing consumer semantics. Authoritative snapshot plus indexes one service, not second mutable state. For actor movement refresh incident relations; for obstacle change also refresh any affected third-party pairs (initial bounded implementation may recompute all pairs for correctness). Atomic publish one coherent next graph version. Light version/context must match current graph; missing/stale light unknown, not cached certainty.</p>
			<h2>4. Interfaces and authority</h2>
			<table>
				<tr>
					<td><span>Operation</span></td>
					<td><span>Owner / semantics</span></td>
				</tr>
				<tr>
					<td>snapshot(), get_relation(a,b,expected_version=...)</td>
					<td>Existing trusted read interfaces; maintain compatible callers. Return typed facts/version or SpatialError. Pin version across related lookups; no mutation/dice/time/model. Future typed query for cover/visibility/area origins only as consumer requires. Rule provider/Combat applies weapon/spell range, attack modifiers, target legality, movement budget and phase; geometry supplies facts, not damage or rule adjudication. Melee eligible produced from verified reach inputs in computed mode, independently authored in legacy mode; no universal five-foot rule assumed.</td>
				</tr>
				<tr>
					<td>Player-safe scene projection</td>
					<td>Server allowlist of permitted nodes, positions/relations and facts; omit hidden actors/objects and edges revealing them, no raw private snapshot to DM/browser. Trusted test inspection may expose additional authorised synthetic data via explicit existing test authority, not public default. Renderer consumes same version, camera never changes state or calculates authoritative facts.</td>
				</tr>
				<tr>
					<td>Verified movement/update</td>
					<td>018.6/.7 owns typed movement proposal and legal validation, actor/action/session/expected engine+graph versions, source/phase refs, destination, coherent graph refresh receipt. Current update_nodes is authored test seam only; not valid movement endpoint. Trusted server preflight and commit under owning locks; invalid/stale/duplicate/foreign request has no additional effect; reconcile committed receipt before retry. No arbitrary coordinate setter.</td>
				</tr>
				<tr>
					<td>LLM/tool boundary</td>
					<td>DM/Combat Agent interprets intent or requests scoped facts via DES-005 catalogue; Python Geometry validates/calculates. No LLM-generated coordinates asserted as truth, no direct model writes. Initial positions from trusted authored fixture/encounter input; future generation requires separate validation. No extra model calls for geometry/renderer. 016.5 owns dispatch profile and evaluation; 018.9 educational MCP adapter remains isolated read-only after actual 018.8 service, not required production architecture.</td>
				</tr>
			</table>
			<h2>5. Design and build sequencing</h2>
			<p>4.5: 018 parent architecture → 018.1 distance/LOS/cover/reach (source check and computed/unknown contract) → 018.6 movement/obstacle geometry (source phase/speed/bounds, receipt) → 016.5 tool dispatch and evaluation register. 4.6: 018.5 base object (no door), 018.8 computed relations, 018.7 movement. 4.7: 018.2.4 light design, 018.2.3 light build, 018.2.2 read-only inspector. Preserve actual planned dependencies and estimates; no new story, no reopening accepted mock 018.2/.2.1, no 018.3 revival. 018.9 educational MCP remains separately scheduled by ALEK after 018.8. No actual code or tests.</p>
			<h2>6. Proposed deterministic acceptance oracles (not executed)</h2>
			<p>G1 original synthetic scene with actors A=(0,0,0), B=(3,4,0), C=(0,0,12) feet; direct Euclidean test candidates 5,12,13 feet, subject to 018.1 confirming metric. Explicit complete unobstructed scene yields geometric clear LOS, no claim of legal attack or visual perception. G2 authored obstacle intersects A-B line; supported blocked fact, unrelated edge unchanged where unaffected; unknown footprint/completeness gives unknown when relevant, not clear; exact intersection policy in 018.1/.6. G3 move B to (6,8,0) under verified synthetic movement command; candidate separation 10 feet, graph version +1, old-version query rejects, unrelated actor state/HP/clock unchanged; legal distance/phase to be source verified separately. G4 hidden object/actor and incident private edges absent from safe projection; unknown/foreign frame rejected; no leakage by error text. G5 obstacle move invalidates third-party occlusion facts even when neither endpoint moves; no mixed versions. G6 old legacy fixtures retain authored melee eligibility and separate authored distances; no silent migration to calculated mode. G7 light toggles/expiry update illumination independently of geometry; inspector renders accepted facts without changing state. G8 malformed/duplicate/stale command and partial publication failure produce no repeated move; exact-source regression on each build, BON functional UAT where scheduled. G1–G8 are synthetic architecture test strategies, not source-backed gameplay or execution evidence; 016.5 adds formal evaluation register entries and 018.1/.6/.2.4 establish rule-specific oracles.</p>
			<p>Handback: ALEK final acceptance of 018 before 018.1. Retain 0.50h estimate, actual not supplied. No implementation, paid calls, source-rule claims or test execution.</p>
			<h2>7. ALEK final design acceptance</h2>
			<p>13 DEC 2026 — ALEK FINAL DESIGN ACCEPTANCE PASS: AIDM-GEO-001 v1.0 reviewed directly against accepted DES-006/017 and source-pinned geometry.py and missile.py at 907c15c6ddb3205223f4f01e79920e6e62362f22. Accept deterministic encounter-local Geometry authority, local feet XYZ, stable actor/object IDs, indexed versioned graph, explicit authored vs computed provenance, scoped safe projection, independent geometric LOS/illumination/visibility and directional cover, atomic refresh including third-party obstacle effects. Preserve authored legacy fixtures and current consumer semantics; computed mode explicit. DES-018.1 must resolve individual UNKNOWN facts without coercing Boolean legacy fields, numerical metric/tolerances/reach, directional CoverFact and rule authority; .6 owns legal movement. G1–G8 future test oracles, not executed. Open-space only; no walls/doors, topology, duplicated state, production MCP or new Build. 4.7 planned XY inspector with Z retained does not authorize removal/regression of existing rotatable prototype; richer 3D scope remains separate. 30m estimate retained; no actual effort inferred. DES-018 Complete/ALEK, DES-018.1 released to BON.</p>
		</div>
