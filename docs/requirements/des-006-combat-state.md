# AIDM-DES-006 — Authoritative combat state model v1.0

> Historical OneNote design baseline, migrated 20 December 2026. Original status retained; later approved decisions and implementation guides take precedence. Airtable governs live story status.

<div>
			<p><span>AIDM-CMB-STATE-002 v1.0 | BON | 13 December 2026 | Iteration 4.5 | 15m estimate | Design pending ALEK acceptance</span></p>
			<p>Exact integrated main <a href="https://github.com/glade90/aidm/commit/dabd2b2deffc45fb1c4a275ce88f32ed88847363">dabd2b2deffc45fb1c4a275ce88f32ed88847363</a>. DES-017 AIDM-BK-001 v1.1 &#167;&#167;8–9 accepted by ALEK, predecessor Complete. Scope ONE combat encounter. Reuse DES-006.1/.2/.4/.5, 017.2.1 and existing spatial provider; no duplicate ActorState authority or required new facade. This is logical state design, not implementation or source-specific mechanics.</p>
			<h2>1. Model and ownership</h2>
			<table>
				<tr>
					<td><span>Logical record and concrete fields</span></td>
					<td><span>Authoritative implementation and lifecycle</span></td>
				</tr>
				<tr>
					<td>Encounter: encounter_id, session_id, rules profile/overlay/source pins, party and opposing forces, sides, actor IDs, battleground, outcome, phase/round, engine_version</td>
					<td>EncounterDefinition, CombatEngine and CombatSessionService. Unique encounter-scoped actor IDs; arbitrary roster within supported two-side engine. Immutable definition separate from live execution. Origin and controller independent; no separate PC/monster state models.</td>
				</tr>
				<tr>
					<td>Actor definition: encounter_actor_id, source_ref, display_name, side_id, origin, controller, group_id, hp_max, class/HD/save refs, armor_class_source, ability_scores, scenario_overrides, equipment refs, attack/movement/special refs, initial status_tags, visibility/hidden traits</td>
					<td>Existing frozen Combatant. hp_current on definition is initial seed only. Source_ref is not instance ID. Source attributes retained; overrides explicit; unknown remains unknown. Never overwrite base AC or ability with temporary modifier.</td>
				</tr>
				<tr>
					<td>Actor working state: current_hp, current wielded ref, supported ammo counts keyed actor/item, eligibility/life/withdrawal and conditions</td>
					<td>Engine _hp, _wielded_refs, _ammo, morale and active condition authority. Read from actual current data, not initial Combatant. HP integer 0..hp_max; do not infer universal DEAD condition from zero HP beyond supported engine rules. No direct mutable exposure. No generic full inventory assumed.</td>
				</tr>
				<tr>
					<td>Effect: instance_id, actor_id, code, source_actor_id, cause_event_id, ruleset/source_rule/overlay refs, applied_at_game_seconds, expiry_at_game_seconds optional, typed parameters, lifecycle ACTIVE/REMOVED/EXPIRED, removed_by_event_id; actor condition_version</td>
					<td>Existing ConditionInstance and ActorConditionSnapshot; authoritative service owns versions, receipt/fingerprint indexes. Registry controls stacking; indefinite deadline None. Initial status_tags are source/fixture inputs, not another live condition store. 006.3 extends only missing typed semantics; one-time release uses verified action receipt, not a second active effect registry. 017.3 registers DISEASED only.</td>
				</tr>
				<tr>
					<td>Spatial: entity_id, kind, area_id, frame_id, x_ft/y_ft/z_ft, edge distance_ft/LOS/melee_eligible, graph_snapshot_version, provenance</td>
					<td>Existing SpatialNode/Edge/Snapshot and MockSpatialProvider. Actor node uses encounter_actor_id; objects separate IDs. No x/y/z duplicates in actor working state. Authored edges are not coordinate-derived truth. Geometry 018.* owns actual spatial calculations and movement, graph refresh; unknown edge fails closed. Existing update_nodes validates replacement/invalidation atomically, not live legal movement.</td>
				</tr>
				<tr>
					<td>Spell resources: pinned character/spell keys, known_keys, prepared instance_id/spell/expended, resource_version, expenditure action/source receipts</td>
					<td>spell_handoff.py MockExpedition and CombatSpellInput are synthetic only. Future approved 001.4.11/.4.2 supplies explicit encounter-scoped preparation and legal expenditure, reusing typed contract; known book read-only, no inferred slots, no double consumption. No new real resource authority implemented or persistent preparation.</td>
				</tr>
				<tr>
					<td>Time: clock_id, elapsed_game_seconds, clock_version, profile ref; initial encounter time and completed-round count projection</td>
					<td>GameClock.read_clock and canonical receipts. Existing optional condition_runtime composition; normal browser wiring and fixture nonzero starts 017.2.2 COSTA, projection/UI 017.2.3 DAVOS. Do not prescribe second clock or block those stories on this design. No calendar; clock version is not round count. Terminal top-up is relative to encounter start.</td>
				</tr>
			</table>
			<h2>2. Concrete interfaces and version discipline</h2>
			<p>Reuse the existing typed Python interfaces; logical Bookkeeper read is a projection over them, not a replicated database. Private actor read combines definition, engine snapshot HP/selection/ammunition, condition get_active, geometry snapshot/get_relation and pinned rules facts. Use player_view/player_query_actors and DM facts_for for public facts; only own authorised stats and visible opponent names/status, not raw monster HP/AC/gear or hidden nodes. Effective AC/abilities are calculated using existing rule provider, future verified active effect hooks; no stored duplicate derived stats. Missing capability or field explicit unavailable; do not guess. Queries have no mutation, dice, model calls or time advance in the state layer.</p>
			<p>Read context: encounter_id, session_id, actor scope, engine_version, relevant actor condition_version(s), graph_snapshot_version, clock_version, resource_version where available, pinned rule refs. Versions are independent; compare only corresponding domain. Obtain coherent private decision context under session/engine lock or revalidate all relevant domain versions before commit; no global version counter. Immutable defensive projections; no capability objects in LLM/browser. Pending simultaneous effects not published as committed HP; existing snapshot is diagnostic, not restore format.</p>
			<table>
				<tr>
					<td><span>Operation</span></td>
					<td><span>Actual seam / constraints</span></td>
				</tr>
				<tr>
					<td>Attack/HOLD and supported equipment/ammo</td>
					<td>CombatCommand(command_id,session_id,actor_id,expected_version,decision_token,kind,target_id,modifier_decision,original_player_text,correlation_id) via Engine.submit; validate active encounter in session first, actor/phase/target/versions and approved intention before dice. Existing command IDs reject replay; do not promise identical result replay where unsupported. Engine commits HP once, no second Bookkeeper debit. Existing journal CombatEvent carries sequence, encounter/session, round/phase, actor, before/after engine version, private details, safe message.</td>
				</tr>
				<tr>
					<td>Apply/remove effect</td>
					<td>ConditionCommand(action_id,cause_event_id,actor_id,expected_actor_version,correlation_id,evidence), ApplyCondition/RemoveCondition through trusted bridge. Validate independent source-backed effect and target; receipts keyed action/source, exact replay returns original, conflict/stale rejects. No raw LLM status changes or guessed parameters. Expiry via process_due canonical GameClock receipt only; ordered reconciliation.</td>
				</tr>
				<tr>
					<td>Movement (018.7 future)</td>
					<td>Proposed typed MovementCommand with encounter/session, action/correlation/source IDs, actor, current node/frame, destination, expected engine and graph versions, verified movement rule/phase context. Geometry validates finite coordinates, same supported frame, legal distance/path and obstacles per 018/018.6; prepare coherent next node/edges, invalidate affected relations, publish once under owning lock, receipt old/new graph version and engine event reference. Existing update_nodes only authored test seam; no generic coordinate setter, no move on read or LLM proposal. Geometry design decides exact path/range semantics; no invented speed or collision.</td>
				</tr>
				<tr>
					<td>Time</td>
					<td>Existing ClockRoundCompleted/ClockCombatSettled/exceptional close commands, trusted event proof. ClockRead/ClockAdvanceReceipt, no per-phase or wall-clock advance. COSTA owns minimal initialization change and normal session composition, DAVOS owns display.</td>
				</tr>
				<tr>
					<td>Spell expenditure (001.4.2 future)</td>
					<td>Use explicit prepared instance ID and pinned spell/actor, expected resource version, verified cast event and stable action ID, typed receipt. No expenditure on unsupported/invalid declaration; source decides legal expenditure moment/interruption. No delete known entry; no generic spell setter. Pending effect release/expiry coordinated with 006.3, no double release.</td>
				</tr>
			</table>
			<h2>3. Atomicity and failure handling</h2>
			<p>Session lock scopes active encounter and stale browser token; existing Engine RLock covers validated action and journal. Preflight all relevant known facts/versions and resource availability before roll or mutation. Preserve existing simultaneous HP batch: stage both eligible sides against pre-effect HP, publish aggregate HP once, then condition bridge processes verified committed hit events. Do not expose staged HP as final. For future movement, graph publication and corresponding engine event must be consistent before next decision; reject stale graph or missing relation, do not fabricate edges. No new general transaction framework.</p>
			<p>Use stable action/source IDs and owning-domain receipt/processed IDs; exact duplicate returns original where implemented, otherwise reject without additional effects. Conflict/foreign/stale requests rejected. Unknown commit after HTTP timeout: VIEW_LOG/receipt query, never blindly retry or reroll. If HP committed but condition bridge fails, preserve HP and pause; reconcile missing verified transition only. If clock committed before expiry failure, replay original canonical receipt in order. No rollback by repeating action or restoring old diagnostic snapshot. Full event sourcing, mid-combat save/recovery and cross-encounter transfer deferred.</p>
			<h2>4. Build handoffs and acceptance</h2>
			<p>018/018.1/018.6: design spatial provider around existing actor IDs, node/frame/graph version, no second coordinate state. 018.5/.8/.7: implement only missing object, relation and legal movement/refresh paths, verify stale/replay safety. 006.3: use existing ConditionInstance fields, typed source-backed parameters and derived eligibility/AC/hit/save/behaviour hooks; approved six effects only, exact pending release and expiry, no spell execution. 017.3: register DISEASED, same encounter only. 001.4.11/.4.2: source mechanics, typed prepared expenditure and effects, no durable resource implementation. 017.2.2/.3 already authorised; coordinate existing clock projection, no new dependency or estimate. No standalone new Bookkeeper Build needed on evidence reviewed; any genuinely missing seam belongs to scheduled consumer, raise to ALEK before scope expansion.</p>
			<p>Future deterministic checks: S1 same actor identity, current HP reflects committed action, immutable definitions unchanged; S2 player-safe projection excludes hidden opponent data; S3 stale/foreign commands and duplicate actions do not mutate or roll; S4 simultaneous HP and subsequent effect failure preserve committed truth; S5 multiple authorised effects coexist/expire once, derived stats restore after removal; S6 graph update changes same actor node and version, invalidates stale edges, no duplicate movement; S7 prepared instance expenditure once, known book unchanged when implemented; S8 clock nonzero fixture start, completed-round and settlement receipts, no query advance; S9 full exact-source regression and browser tests for relevant builds. These are design acceptance oracles, not executed tests. Existing consumer-specific UAT retained.</p>
			<p>Design only: no code, SQL, paid calls, test execution or actual effort recorded. ALEK final acceptance before downstream design pickup. Keep estimate 0.25h, current Sprint 4 scope, no cross-encounter or persistence requirements.</p>
			<h2>5. ALEK final design acceptance — 13 December 2026</h2>
			<p>13 DEC 2026 — ALEK FINAL DESIGN ACCEPTANCE PASS: AIDM-CMB-STATE-002 v1.0 reviewed directly in OneNote, against accepted DES-017 v1.1 and integrated main dabd2b2deffc45fb1c4a275ce88f32ed88847363. Verified concrete state.py Combatant/EncounterDefinition, Engine HP/selection/ammo, command/receipt and lock, player projections, geometry.py SpatialNode/Edge/Snapshot and MockSpatialProvider, with previously reviewed ConditionStateService and GameClock. Accept single-encounter immutable definition vs mutable domain authority, typed validated reads/writes, independent domain versions, scoped visibility, simultaneous commits, stale/replay/uncertain outcome handling. Future Geometry owns coordinates/graph, not duplicate ActorState fields; existing authored graph update is not legal movement. Prepared spell expenditure remains future approved consumer scope. S1–S9 accepted as future oracles, not executed tests. No mandatory facade, new Build, cross-encounter transfer, SQL/persistence, or full recovery. DES-006 Complete/ALEK; BON released to DES-018 (DES-005 already Complete). Existing GameClock builds continue independently; no estimate or scope change, no actual time inferred.</p>
		</div>

## 28 December 2026 — Owner-approved spellcasting reconciliation

[DES-001.4.11 owner workflow and R1–R8](des-001-4-spell-phase.md) controls DES-006.3's reusable effect mechanics. Extend the existing authoritative condition service/Bookkeeper with source-linked natural-language criteria, independent effect instances, derived eligibility/AC/modifier/save assessments, event-based removal, exact GameClock expiry and pending-resource consumption. Contextual spell permissions (module text, silence, blindness, and future conditions) are interpreted by LLM from approved rules and current facts; no closed hardcoded spell/condition list. Python validates and applies the proposed typed effects. Preserve unrelated state and deduplicated receipts. A pending Magic Missile can be consumed once; later release is a full combat action (owner R6), enforced by the casting/phase consumer, not by hardcoding the name in the generic effect service. Actual CAST/RELEASE, prepared-spell expenditure and delivery are DES-001.4.2; no new persistence, DDL or live UAT here.
