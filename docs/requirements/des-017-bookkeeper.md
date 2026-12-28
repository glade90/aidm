# AIDM-DES-017 — Bounded Bookkeeper and state handoff v1.0

> Historical OneNote design baseline, migrated 20 December 2026. Original status retained; later approved decisions and implementation guides take precedence. Airtable governs live story status.

<div>
			<p><span>AIDM-BK-001 v1.0 | 13 December 2026 | BON | Sprint 4 / Iteration 4.5 | 0.25h estimate | DESIGN — pending ALEK acceptance</span></p>
			<p>Source baseline: integrated <a href="https://github.com/glade90/aidm/commit/dabd2b2deffc45fb1c4a275ce88f32ed88847363">dabd2b2deffc45fb1c4a275ce88f32ed88847363</a>. Supersedes the broad historical DES-017 deliverable only for Sprint 4. DES-037 Engineering Standards &#167;15.2/15.4, DES-017.2 accepted GameClock design, DES-006.2/.4/.5 and DES-040 preferred local recovery direction remain governing. Design only; no implementation, test execution, SQL inspection, durable save or new story claimed.</p>
			<h2>1. Architectural decision BK-01 — one expedition, one authority</h2>
			<p>Bookkeeper is a deterministic Python ownership and handoff boundary, not an LLM, database, event bus or parallel state engine. For the single active party/expedition, it coordinates the existing domain authorities and the versioned transfer of actor working state. The host owns capability issuance and trusted composition. A domain service can commit its own authorised fields while it owns them. No second writable copy, no direct Combat/DM/browser/model SQL write. During combat, CombatEngine remains sole writer of combat HP, current selection, enabled ammo/resource counters and encounter-local mechanics; ConditionStateService remains sole writer of conditions; GameClock remains sole writer of elapsed game seconds. Between encounters, the accepted in-memory boundary value is the sole actor working-state authority for supported carried fields. Inactive snapshots are immutable evidence only, not competing live state. Move ownership under one host lock; never run two authoritative engines for one expedition. Logical Bookkeeper does not require a new Meta service or general-purpose storage framework now.</p>
			<h2>2. Exact source reconciliation</h2>
			<table>
				<tr>
					<td><span>Existing implementation</span></td>
					<td><span>Implication / gap</span></td>
				</tr>
				<tr>
					<td><a href="https://github.com/glade90/aidm/blob/dabd2b2deffc45fb1c4a275ce88f32ed88847363/aidm/combat/state.py">state.py</a> Combatant immutable definition; encounter_actor_id, origin, source_ref, HP/max, equipment, optional wielded ref, status_tags, overrides. EncounterSnapshot.from_dict is mock fixture roundtrip.</td>
					<td>source_ref denotes external character/creature definition, not universal instance key. MockEncounterState/fixture snapshots are not live export/import. Keep fixture definitions immutable; stable campaign actor ID and explicit encounter binding needed.</td>
				</tr>
				<tr>
					<td><a href="https://github.com/glade90/aidm/blob/dabd2b2deffc45fb1c4a275ce88f32ed88847363/aidm/combat/engine.py">engine.py</a> constructor initializes _hp from definition, _wielded_refs, _ammo from MissileScene, _version=0, round=1, processed IDs and events; snapshot() returns limited live diagnostic dict. Journal defensive copy; saving throw, modifier and morale services composed.</td>
					<td>Live snapshot lacks full restorable state, including selected equipment/ammo, conditions/clock and action ledgers. Do not restore a live engine from this dict or private field assignment. Existing morale initialization rejects nonpositive HP/status tags; carried actors must pass explicit supported-roster preflight, not reset HP or strip conditions to satisfy constructor. Distinguish definition from current state.</td>
				</tr>
				<tr>
					<td><a href="https://github.com/glade90/aidm/blob/dabd2b2deffc45fb1c4a275ce88f32ed88847363/aidm/combat/session.py">session.py</a> _fresh_encounter creates new encounter UUID, engine and dice; START reuses active fixture, RESET replaces test state and rejects a condition-runtime encounter; _ActiveEncounter holds tokens, draft/history, seen action IDs and per-session lock.</td>
					<td>Current fixture battles deliberately restart. Introduce explicit host-only begin/end handoff distinct from RESET, scoped to expedition and unique encounter. Do not turn isolated test selector into campaign persistence implicitly. No carried round intentions/tokens or hidden combat history in next encounter.</td>
				</tr>
				<tr>
					<td><a href="https://github.com/glade90/aidm/blob/dabd2b2deffc45fb1c4a275ce88f32ed88847363/aidm/timekeeping/clock.py">clock.py</a> GameClock.handoff_clock versioned read; snapshot/restore carry receipt/fingerprint/event/round/settlement/turn indexes. One clock ID/campaign.</td>
					<td>Reuse same object in normal handoff. Restore creates a separate clock; publish only after retiring old authority. No elapsed advance on boundary itself.</td>
				</tr>
				<tr>
					<td><a href="https://github.com/glade90/aidm/blob/dabd2b2deffc45fb1c4a275ce88f32ed88847363/aidm/combat/conditions.py">conditions.py</a> ConditionStateService owns condition-only actor rows and local versions, full ConditionLedgerSnapshot, receipt/fingerprint/source-event/processed-clock indexes. restore demands exact actor-ID set. process_due checks clock sequence and expires independent instances atomically.</td>
					<td>Cannot simply restore encounter A&#39;s condition snapshot into encounter B with changed roster. Need controlled persistent actor index/registration or explicit lossless rebind that retains historical rows and dedup indexes. Preferred shared campaign service with stable actor keys and archived encounter-only actors; current service must be extended, not copied. No prune/reset of replay history in Sprint 4.</td>
				</tr>
				<tr>
					<td><a href="https://github.com/glade90/aidm/blob/dabd2b2deffc45fb1c4a275ce88f32ed88847363/aidm/combat/condition_runtime.py">condition_runtime.py</a> creates fresh ConditionStateService and authority each encounter; optional factory injection in session/web app; _handled and _facts are local. <a href="https://github.com/glade90/aidm/blob/dabd2b2deffc45fb1c4a275ce88f32ed88847363/aidm/combat/condition_bridge.py">condition_bridge.py</a> checks original canonical clock receipt object, catches up via reconcile_clock.</td>
					<td>Inject/rebind existing shared service and trusted authority at campaign composition boundary, current encounter view separately. A shared clock alone is insufficient. Factory presence does not prove normal deployment shares a campaign ledger; local runtime does not explicitly wire one. Reconcile expiry outside combat through trusted owner, not fake combat hits.</td>
				</tr>
				<tr>
					<td><a href="https://github.com/glade90/aidm/blob/dabd2b2deffc45fb1c4a275ce88f32ed88847363/aidm/spell_handoff.py">spell_handoff.py</a> MockExpedition, PreparedInstance, CombatSpellInput and synthetic spend/mock receipt.</td>
					<td>Explicit test double only; preserve contract/version and distinguish known spellbook from prepared/expended instances. DES-017.4 / DES-021.1/.2 own real resource reconciliation. Missile fixture ammo remains limited to its approved provider until DES-017.1.</td>
				</tr>
			</table>
			<h2>3. BK-02 — identity, version and ownership contract</h2>
			<p>Proposed typed values (names illustrative, no new framework): ExpeditionHandoff v1 = campaign_id, expedition_id, boundary_id, handoff_action_id, correlation_id, from/to domain, expected expedition_revision, new expedition_revision in receipt, prior encounter ID if any, pinned actor identity mapping, rules/profile/source revisions and overlays, build SHA and data-contract identifiers, ActorCarryState tuple, canonical ClockRead/ClockSnapshot and ConditionLedgerSnapshot references/values, committed receipt references/fingerprints, terminal/close event identity, status. Read-only snapshots are defensive immutable values. Keep expedition revision monotonic per accepted boundary; engine version per encounter, clock version, condition version per actor, resource version independent; never compare them as one integer or use build VERSION as snapshot version. Context packets contain only required scoped facts, not ledger/capabilities.</p>
			<p>Stable campaign actor_instance_id allocated once by trusted host from explicit character/instance identity; source_ref/version is a source pin, not identity. Reuse stable ID directly as encounter actor ID where supported; otherwise explicit bijection at boundary and canonical mapping of condition actor/source identities. New creature instances get unique campaign-scoped IDs even if fixture labels/source refs repeat. Preserve PC/NPC/retainer identity independent of controller and side. Encounter IDs are unique; no reuse on subsequent battles. Persistent characters stay indexed outside combat, departed creatures retained as historical records, not eligible live targets; eligibility/projection uses active roster, not entire ledger. No inference from display name or catalogue. Carry current/max HP, life/authorised statuses, current selected/equipped item references, existing committed resource quantities only when their authority/provider supports transfer. Source definition, overrides and rule pins retained separately. Unknown/missing values explicit; no implicit healing, rest, resurrection, replenishment, rule upgrades or inferred inventory. DEFER unsupported state rather than discard. Carry conditions via their existing ledger, not duplicated tags; derived AC/penalties recalculated by supported rule hooks, not persisted as extra authority.</p>
			<p>Encounter-local only: initiative/round/phase, lanes, pending simultaneous effects, decision tokens, accepted draft/history, local combat journal/receipt indexes, encounter-specific morale and modifier scope, positions/geometry and dice context. Retain read-only completed encounter evidence, not active control state. Do not carry combat-only effects as persistent effects without an explicit rule; unsupported active effect scope blocks handoff rather than silently clearing. Movement/positions across encounters require explicit future Geometry/Expedition input. No new dice draws on export/import; next encounter rolls only when a genuinely authorised new action/phase executes.</p>
			<h2>4. BK-03 — boundary lifecycle</h2>
			<p>Proposed host-only interfaces: begin_encounter(trusted boundary command, current expedition revision, pinned definition/actor mapping); export_boundary(expected encounter version, verified close receipt, action ID); accept_boundary(envelope, expected expedition revision); read_boundary_receipt(action ID). A single coordinator may combine export/accept into one locked operation. Pure read snapshot is not a transfer. Initial seed only from approved character/fixture input; later start uses accepted carried state, not catalogue initial HP. Reject if another encounter active, source/mapping unavailable, actor state unsupported or pending changes unresolved. Validate all inputs before publishing new owner; reserve unique encounter ID; compose shared clock/condition services and Engine from typed carry input, not mutating private fields. Current fixture mode unchanged.</p>
			<p>End: require verified terminal or explicitly authorised exceptional close (not browser RESET). Quiesce engine/session under existing lock; pending simultaneous HP, declarations with unresolved effects, modifier/save/condition errors or unfinished round block ordinary handoff. Existing HR-004 final started round accounting and normal clock settlement remain; exceptional close only via verified GameClock operation, not a new exception rule. Do not fabricate normal closure for interruption. Reconcile committed condition/effect and clock receipts before export, including zero-delta close. Snapshot at consistent cut; check clock and condition cursor match; include all committed actor/resource deltas or final values with owning receipts. Publish new revision and immutable handoff receipt, revoke old mutation route, release expedition to Encounter/Expedition. Duplicate end returns original receipt, not a second settlement. Next begin uses this revision and same clock/condition authority. Read queries/VIEW_LOG never advance time. Between battles, authorised exploration completions advance same clock (600s in existing profile); expire due instances through canonical bridge/condition process, not wall time. No live expedition scheduler required: test with trusted synthetic completion events.</p>
			<h2>5. BK-04 — atomicity, idempotency and recovery safety</h2>
			<p>Use fixed command identity (expedition + operation + action ID), canonical fingerprint including scope, actor mapping, source event, input/version and intended payload, and original immutable receipt. Same action+fingerprint returns same receipt even after later revision; changed payload same key → conflict; same source close/advance under new key → reject. New command requires expected revision and current owner, verified authority. Journal/replay IDs are evidence references, not executable instructions; technical telemetry/LLM logs are not truth. Carry complete clock and condition receipt/fingerprint histories; keep accepted handoff/closed-encounter IDs and source event index in existing ownership envelope. Archive old local command receipts or retain closed-encounter fence; old commands must never reach next engine. No second HP ledger or general event sourcing.</p>
			<p>Boundary transaction: stage validated immutable inputs and outputs, take consistent cut under host ownership lock, verify all domain cursors and receipt chains, publish owner+revision+receipt atomically in memory. No external model call while transferring. Existing domain commits may precede later service failure: do NOT roll back a committed attack, clock advance or roll by rerunning whole turn. Mark BLOCKED/NEEDS_RULING and freeze handoff; query exact action/receipt and reconcile only missing authorised transitions from canonical receipt; if no reliable proof, manual investigation. For clock committed/expiry failed, find original clock receipt and reconcile_clock in order; don&#39;t mint new event or recalculate time. For uncertain condition commit use read_action_receipt; do not call LLM again to infer effect. If in-memory staging fails before publication retain old owner; after publication return original receipt on retry. Cross-domain atomicity of arbitrary mid-round action chains not asserted; full DES-007 deferred.</p>
			<p>Compatibility: envelope schema version separate from app SHA/version, DB contract, pinned rule/profile/overlay and actor/resource/source versions. Require supported schema and matching identity/ownership/receipt chains, nonnegative monotonic versions/time, unique mappings, valid HP bounds, authorised registered conditions, no stale/foreign/unknown fields; reject incompatible or corrupt input before publish. Existing restore validates its own service ledger but cross-service coherence is Bookkeeper responsibility. Condition restore exact roster constraint must be resolved explicitly; verify consumed-clock fingerprints against actual clock receipts and contiguous versions. Restore only trusted isolated in-memory candidate using existing restore constructors and newly host-issued private authorities, retaining receipt data; bind bridge to canonical receipt objects from restored clock. Publish only after all validation, old authority disabled; no overwrite of active newer state. Reject unsupported legacy MockEncounterState or live diagnostic snapshots as recovery inputs; no default invented fields. Scope recovery = in-process boundary failure/isolated snapshot roundtrip, not arbitrary mid-combat resume, file checkpoint or crash recovery. Process loss loses unsaved memory; DES-040 future local checkpoint and DES-017 durable Save Game/End Expedition remain separate; no automatic SQL migrations/restores or code rollback over incompatible state.</p>
			<h2>6. DES-006 and dependent requirements / proposed acceptance matrix</h2>
			<p>DES-006 next design must specify minimal ActorCarryState/EncounterHandoff interface on actual Engine model, identity binding and lifecycle, explicit current HP/equipment/resource initialization without altering definition, roster eligibility including downed/dead/conditioned actors (fail closed when unsupported), version/receipt transaction boundary, shared clock/condition composition including roster changes, authority and safe projections. Identify smallest existing Build owner(s) for bounded in-memory export/import and tests; ALEK approves any missing Build/estimate before work. Do not reopen completed 006.2/.4/.5 or introduce competing state store. 006.3 consumes shared active instances and clock, carries source-backed persistent effects with stable identity, derives mechanics without base mutation; pending one-time effect release/expiry dedup. 017.3 registers DISEASED only, retains across boundary; no disease progression. 017.1 / 017.4 and 021.* retain explicit future resource/SQL scope; no grant of real ammo/spell persistence by this design. DES-007 full event history/replay deferred; minimal invariants below mandatory where implemented.</p>
			<table>
				<tr>
					<td><span>ID</span></td>
					<td><span>Future deterministic acceptance (not run)</span></td>
				</tr>
				<tr>
					<td>BK-T01</td>
					<td>Two synthetic encounters same expedition, different creature roster, same stable PC identity; first authorised HP change remains in second, no fixture reset; actor isolation, old enemy identity not reused. Independent expedition unchanged.</td>
				</tr>
				<tr>
					<td>BK-T02</td>
					<td>Same clock ID, 5 rounds 50s + normal settlement 550s = 600s; boundary no extra time; separately verified exploration turn +600s; next encounter starts at 1200s. HR-004 terminal and exceptional close cases as existing tests.</td>
				</tr>
				<tr>
					<td>BK-T03</td>
					<td>Apply registered indefinite and verified timed conditions, carry actor/version/instance/source through changed roster. Deadline crossing outside combat expires once, indefinite remains; historical receipts queryable, no hidden enemy disclosure. No inferred duration/cure.</td>
				</tr>
				<tr>
					<td>BK-T04</td>
					<td>Repeat exact begin/end action returns original receipt, conflicting/stale/foreign or old encounter token blocked; no extra HP/ammo change, roll, condition expiry or time. Query/VIEW_LOG pure.</td>
				</tr>
				<tr>
					<td>BK-T05</td>
					<td>Export/import compatible isolated boundary values preserve typed fields and dedup history; incompatible schema/rules/actor mapping, inconsistent clock cursor or corrupted receipt reject with no active-owner replacement.</td>
				</tr>
				<tr>
					<td>BK-T06</td>
					<td>Inject failure before publish, after commit before acknowledgement, and clock committed before expiry. Old owner preserved or existing receipt reconciled as appropriate, no reroll/duplicate effects; unresolved state prevents next encounter.</td>
				</tr>
				<tr>
					<td>BK-T07</td>
					<td>Reject handoff mid-simultaneous exchange, unresolved modifier/save/effect or unsupported carry state. RESET retains existing fixture behavior but cannot discard expedition authority. No hidden state to model/browser.</td>
				</tr>
				<tr>
					<td>BK-T08</td>
					<td>Existing canonical melee, missile, condition, clock, replay and safe projection regressions; source-matched canonical CI ≥90% and browser gate. No paid LLM needed for state transfer tests. Functional UAT only on later assigned user-visible builds.</td>
				</tr>
			</table>
			<h2>7. Handback / non-deliverables</h2>
			<p>Architecture impact: proposed narrow campaign composition + ownership/versioned boundary API and shared condition roster lifecycle; no new agent, SQL store, scheduler, general recovery system or mandatory runtime service. Update canonical Architecture &amp; Execution by additive cross-reference, preserving accepted future persistence direction. No full SQL persistence, Save Game, End Expedition, backup/restore implementation, timed file checkpoints, mid-combat restart, multi-party concurrency, full event replay, resource mechanics, or new gameplay. No new implementation ticket or capacity change authorised here. ALEK accepts DES-017 design before BON starts DES-006. Existing 15m estimate retained; actual effort not inferred. Source review only; no CI or live tests executed. Proposed interface and ownership/identity choices require acceptance; code gaps explicitly not delivered.</p>
			<h1>8. Scope correction v1.1 — Combat-only Bookkeeper interface (13 December 2026)</h1>
			<p><span>Current governing design for Sprint 4; supersedes v1.0 &#167;&#167;1–7 where they require cross-encounter implementation or acceptance.</span> Owner directs BON to define broad role, drill down only on combat and design the interface and deterministic/LLM division. Retain earlier cross-encounter design as deferred reference, not a gate for Geometry, spell effects or creature conditions. Exact source basis dabd2b2deffc45fb1c4a275ce88f32ed88847363 as reviewed in &#167;&#167;1–2. No change to 15m design estimate, dependencies or implementation allocation; ALEK acceptance pending.</p>
			<h2>8.1 Role and scope</h2>
			<p>Bookkeeper is deterministic Python, NOT an LLM agent, rule interpreter, dice roller, geometry solver or storyteller. It is the logical authoritative read/validated-write interface for what is currently true in a game. Eventually the scope includes expedition/world state, inventory, wealth/XP, preparation/rest, encounters, durable SQL and save/recovery. None of those wider workflows are required in this increment. Current scope is a single active combat encounter, using existing Engine and injected domain services; no second mutable state object, new generic ledger, agent, database, provider or cross-encounter registry. Logical ownership need not imply moving code out of CombatEngine now. Keep existing lock/validation/commit paths; expose or adapt only the narrow missing interfaces in later approved builds.</p>
			<table>
				<tr>
					<td><span>Combat information</span></td>
					<td><span>Current authoritative backing / design disposition</span></td>
				</tr>
				<tr>
					<td>Actor identity, side, controller, base attributes, HP max, source rule/equipment refs</td>
					<td>Immutable Combatant/EncounterDefinition and pinned source snapshots; source_ref not instance identity. Use encounter_actor_id within encounter. Current HP, life/withdrawal and outcome read from actual Engine/condition/morale authorities; no duplicated HP or inferred death at zero. No character-sheet write or cross-encounter mapping requirement.</td>
				</tr>
				<tr>
					<td>HP, selected weapon, equipment, ammo</td>
					<td>CombatEngine _hp/_wielded_refs/_ammo and existing authorised resolution paths. Definition is not current HP. Equipped source items are read-only except supported selections/consumption. Expose supported current values; unknown inventory/quantity is UNKNOWN or unsupported, never zero or infinite by guess. No new equipment inventory or persistent ammunition service. DES-017.1 remains future.</td>
				</tr>
				<tr>
					<td>Spells</td>
					<td>Known spellbook is pinned read-only catalogue reference, not expendable. Distinct prepared instances (even same spell), resource version and expenditure receipts. Current spell_handoff.MockExpedition / CombatSpellInput / SyntheticSpend are explicit test-only contracts; no live integrated spell resource authority asserted. For approved six-spell build, use one encounter-scoped prepared-availability authority from explicit authorised input, validate available instance and legal cast, commit expenditure exactly once per verified casting rule at correct phase, preserve known membership, no regeneration on retries. Do not infer prepared slots from known book. DES-001.4.11/001.4.2 specify source-based consumption/interruption semantics; DES-021.1/.2 and 017.4 retain future real preparation and persistence. No premature spell build under 017.</td>
				</tr>
				<tr>
					<td>Conditions and active magical effects</td>
					<td>Existing ConditionStateService owns active instances, actor-local versions, provenance and deadlines. DES-006.3 extends missing source-approved effect parameters/derived hooks; do not add second effect store or bake derived AC into base stats. DISEASED registration via 017.3, flags only. Shared GameClock owns time; expiry via canonical receipts. Do not invent condition rules or durations.</td>
				</tr>
				<tr>
					<td>Position and spatial facts</td>
					<td>Current encounter spatial provider/graph; Geometry 018.* owns distance/LOS/cover/path/lighting calculation. Bookkeeper interface reads authoritative positions or references and records verified movement outcome through owning spatial service. Do not store an extra graph or calculate reach. Current geometry capabilities explicitly limited; future 018.7 supplies mutation/refresh.</td>
				</tr>
				<tr>
					<td>Round/phase, initiative, intentions, morale, saves, modifier receipts</td>
					<td>Existing Engine/session and specialised services own these combat-local execution records. Expose read-only scoped view/receipt refs as needed, not a duplicate game journal. GameClock&#39;s elapsed seconds is distinct from round/phase.</td>
				</tr>
			</table>
			<h2>8.2 Proposed typed Python interface (illustrative names; map to existing APIs before adding any method)</h2>
			<p>Trusted host creates one encounter-bound context: encounter_id, session/owner identity, pinned rule/profile/overlay/source revisions, current domain version tuple. Engine version, condition version per actor, resource version and clock version remain separate; no new global version counter solely for facade. Position version supplied by Geometry when supported. Every result typed and immutable/defensive. Read-only queries do not advance dice, clock or state. Model never receives Python capability or raw private snapshot. Public DM queries use actual closed facts_for/player_query_actors projection; internal Combat/Rules queries receive only facts needed for their task. Meta/browser is player-safe projection only.</p>
			<table>
				<tr>
					<td><span>Query (proposed)</span></td>
					<td><span>Return / mapping</span></td>
				</tr>
				<tr>
					<td>read_actor(context, actor_id, fields)</td>
					<td>Identity, authorised current/max HP, base attributes, selected equipment, verified life/condition and effective-stat facts where available. Engine/player_character_statistics + condition view. No invented defaults; typed unavailable fields.</td>
				</tr>
				<tr>
					<td>read_roster(context, scope)</td>
					<td>Current eligible/visible actor IDs and permitted facts; separate player and privileged projections. Not raw roster dump to DM.</td>
				</tr>
				<tr>
					<td>read_resources(context, actor_id)</td>
					<td>Verified equipment, ammunition if supported, known spell keys, prepared instance availability and resource version when supplied; explicitly unsupported for not-yet-wired spell resources.</td>
				</tr>
				<tr>
					<td>read_effects(context, actor_id)</td>
					<td>Current condition/effect instances and rule-authorised parameters/deadlines, version; public view codes only where visible. Existing get_active/get_player_safe.</td>
				</tr>
				<tr>
					<td>read_spatial(context, actor_ids)</td>
					<td>Current positions and authorised spatial facts/version from Geometry; no independent calculations or store.</td>
				</tr>
				<tr>
					<td>read_time(context); read_receipt(context, action_id)</td>
					<td>GameClock.read_clock and existing domain receipt/journal queries; return committed, not committed when proved, or unknown/blocked. No reroll.</td>
				</tr>
			</table>
			<p>Mutation envelope: encounter_id, action_id, correlation_id, source_event_id, expected owning-domain version(s), target actor/instance IDs, typed resolved payload, pinned rule provenance and trusted server-issued proof. Do not expose a generic set_state(field,value) or execute arbitrary LLM-authored patches. A read result is not write authority. Preflight checks scope/phase/legality and versions; owning deterministic service applies only verified outcome under its existing lock. Receipt: original action/source/correlation, affected IDs, before/after version(s), permitted committed changes, status, rule/roll/event references. No claim of change from proposal alone.</p>
			<table>
				<tr>
					<td><span>Logical write operation</span></td>
					<td><span>Authorised backing / restriction</span></td>
				</tr>
				<tr>
					<td>record_resolved_damage/healing(command)</td>
					<td>Existing Engine commit of verified resolution, not second post-attack HP decrement. Damage/HP bounds, death/status and healing determined by supported rules; no arbitrary set HP. Healing interface reserved where not implemented.</td>
				</tr>
				<tr>
					<td>record_equipment_selection / consume_ammunition(command)</td>
					<td>Existing Engine legal selection and missile execution/consumption. Resource checked before execution, no duplicate debit; no invented gear or ownership. Unsupported operations blocked.</td>
				</tr>
				<tr>
					<td>record_spell_expenditure(command)</td>
					<td>Proposed future combat resource boundary for approved spell build; exact prepared instance/spell/source/version and verified legal expenditure event, one receipt, never remove known spellbook entry. No universal expenditure timing assumed.</td>
				</tr>
				<tr>
					<td>apply_condition / remove_condition(command)</td>
					<td>Existing typed ConditionStateService via trusted bridge and independently verified rule/effect fact, not raw model JSON. Source-approved expiry through existing canonical clock receipt path only. Pending magical release validated once via 006.3 hook.</td>
				</tr>
				<tr>
					<td>record_verified_movement(command)</td>
					<td>Future 018.7 Engine/Geometry authoritative move commit with expected spatial/actor version; Geometry validates permitted destination and refreshes graph, no direct coordinate writes by models.</td>
				</tr>
				<tr>
					<td>record_completed_round(command)</td>
					<td>Existing trusted GameClock completion/settlement operations and bridge reconciliation; no independent time counter or clock increment per attack/read.</td>
				</tr>
			</table>
			<p>These operation names describe contract semantics, not permission to add wrappers everywhere. Implement only absent seams needed by scheduled stories. Engine may call the same domain service directly under existing typed contract; no duplicate mutation via Bookkeeper afterwards. For simultaneous combat, stage/validate and commit at the existing resolution boundary. Record receipts only after committed outcome. Exact repeated action with same payload returns original receipt where supported or blocks replay without effect; conflicting ID or stale new request rejected. If outcome unknown, consult canonical receipt/journal before retry; never repeat committed dice/HP/resource/time operations. If one domain committed before downstream failure, freeze unresolved action, reconcile only missing verified effects or require ruling. No general ACID transaction across every service claimed, and no full DES-007 recovery design.</p>
			<h2>8.3 Deterministic vs LLM</h2>
			<table>
				<tr>
					<td><span>Component</span></td>
					<td><span>Authority</span></td>
				</tr>
				<tr>
					<td>DM LLM</td>
					<td>Understand player language, decide conversational route, request scoped information, narrate verified outcome. No state mutation, dice or private fact inference.</td>
				</tr>
				<tr>
					<td>Combat Agent LLM</td>
					<td>Interpret actor intentions, choose among offered legal autonomous actions, propose source-grounded modifiers/effects or ask ruling. No direct writes, invented rules or numerical resolution authority.</td>
				</tr>
				<tr>
					<td>Rules / Combat Python</td>
					<td>Retrieve approved rule facts; deterministic tables, validate eligibility/target/phase and model proposals, resolve dice, damage, saves, mechanics and produce verified completion/effect events. Ambiguous unimplemented rules pause, not guessed. LLM-assisted interpretation remains bounded proposal only.</td>
				</tr>
				<tr>
					<td>Bookkeeper Python</td>
					<td>Authoritative scoped reads, validated outcome commits via existing owning services, state versions and receipt/replay integrity. Does not decide what rules apply, roll dice, generate geometry or make autonomous choices.</td>
				</tr>
				<tr>
					<td>Geometry / GameClock / ConditionStateService Python</td>
					<td>Deterministic spatial facts, time and condition lifecycle respectively; one authority each. Bookkeeper references those services rather than duplicates them.</td>
				</tr>
			</table>
			<p>Example melee: player asks Alho attack → DM/Combat Agent propose legal intent → Engine validates and resolves using existing dice/rules → existing Engine commits damage once and records receipt → Bookkeeper read interface returns authoritative HP and permitted outcome → DM narrates. No second damage call. Example spell: check known book separately from explicit prepared instance → verify legal cast and source-defined expenditure point → deterministic engine/resource authority consumes instance once and resolves/records authorised outcome; active effects use shared service and expiry; known book unchanged. These are interface illustrations, not proof spellcasting is implemented.</p>
			<h2>8.4 Acceptance and DES-006 handoff</h2>
			<p>Design acceptance: state ownership/read-write contract and LLM boundary reviewed by ALEK. Subsequent implementation acceptance, when assigned: (C1) actor queries reflect real Engine HP after deterministic attack and do not change state/dice; (C2) unknown/foreign actor, raw model mutation and stale new command blocked; exact replay cannot debit/roll twice; (C3) supported weapon/ammo query and single authorised consumption, no inferred inventory; (C4) explicit prepared instance expenditure does not change known book; test only when real resource build authorised, synthetic not live proof; (C5) conditions coexist, authorised expiry once via clock and derived effects without base mutation; (C6) authorised geometry movement updates same spatial authority, no extra graph or fabricated positions, only once Geometry build available; (C7) private monster HP/AC/equipment and private effects excluded from DM/browser; (C8) same encounter snapshot/read-only projection and uncertain outcome receipt reconciliation, no new state/time/roll from query; existing canonical CI and browser tests at exact source for assigned build. No inter-encounter continuity, process restore, file snapshots or SQL tests required. Cross-encounter v1.0 BK-T01–08 retained as deferred reference, not acceptance gate.</p>
			<p>DES-006 to specify concrete single-encounter actor/effect fields, domain version and typed read/write seams, ownership/commit boundaries and reuse mapping; do not design campaign actor registry, encounter export/import, cross-encounter condition rebind or recovery. DES-006.3 consumes same active conditions/effects; 017.3 registers DISEASED and tests within encounter only, cross-encounter retention deferred. Geometry follows DES-006/005 as planned. No new implementation story or estimate now; ALEK accepts revised DES-017 before BON starts DES-006. Keep future full Bookkeeper/017.1/.4/021/040 scope intact. No code, tests, paid calls or actual effort asserted.</p>
			<h2>9. ALEK final design acceptance — 13 December 2026</h2>
			<p>ACCEPTED: AIDM-BK-001 v1.1 &#167;8.1–8.4, owner agreed scope. Reviewed actual Engine HP/weapon/ammo, session optional condition-runtime factory, ConditionStateService, condition bridge/runtime, GameClock and synthetic spell handoff at exact integrated main dabd2b2deffc45fb1c4a275ce88f32ed88847363. Accept logical deterministic Python read/validated outcome-write interface, distinct domain ownership/versioning, scoped projections, receipt and stale/replay/uncertain-commit safety. No new facade/store mandated, LLM has no mutation authority. Cross-encounter continuity, campaign mapping, export/import, SQL and Save Game deferred; v1.0 BK-T01–08 future reference only. C1–C8 future build acceptance as applicable, not tests executed. DES-017 Complete/ALEK; BON released to DES-006 single-encounter design. No implementation, paid calls, test execution or actual time inferred.</p>
			<p>Owner separately authorizes DES-017.2.2 COSTA and DES-017.2.3 DAVOS, 30m each, functional builds in 4.5; reuse existing GameClock/conditions, explicit nonzero fixture time and read-only server projection. BON integrated UAT before PLAN-031. No calendar or persistence.</p>
		</div>

## 28 December 2026 — Owner-approved spellcasting reconciliation

[DES-001.4.11](des-001-4-spell-phase.md) establishes the Bookkeeper's role in normal combat spellcasting: check actual memorised availability through the trusted resource interface, retain effect instances and source-bound natural-language criteria, apply validated conditions and removal/expiry events, and record exact-once resource consumption after authorized cast or verified interrupted loss. Known spellbook stays intact. A previously cast pending Magic Missile is a distinct timed effect; releasing in a later round uses the combat action, not another preparation. The generic pending-resource lifecycle belongs to 006.3 and the casting/memory integration to 001.4.2 via the existing synthetic preparation interface for this encounter-scoped slice. GameClock controls duration, Geometry provides destination/area/illumination; no durable Expedition or Bookkeeper persistence extension is approved here.
