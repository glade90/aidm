# AIDM-DES-001.7.12.1 — BON Five B1 Encounter Readiness Matrix (29 Nov 2026)

> Historical OneNote design baseline, migrated 20 December 2026. Original status retained; later approved decisions and implementation guides take precedence. Airtable governs live story status.

<div>
			<h1>FOR ALEK REVIEW — requirements validation only</h1>
			<p>29 Nov 2026. Review baseline: DAVOS f6a0a751b9689b5e2d8669b1a73833d9f5a0e262; <a href="https://github.com/glade90/aidm/actions/runs/46194627211">developer regression passed</a>. <a href="https://github.com/glade90/aidm/pull/32">PR32 loader merged</a>. Board .7.9 still UAT Testing/ALEK despite acceptance reported by owner; ALEK reconcile. No live DB check, runtime execution or Functional UAT in this review. 5/5 source entries authenticated; 0/5 READY.</p>
			<h2>Source and readiness matrix (DM/test restricted)</h2>
			<p>Owner Library: tsr09023 -In Search of the Unknown.pdf, Mike Carr, TSR copyright 1979/1981 (1980 also printed), ISBN 0-935696-04-0, printed pp24–25 / PDF pp27–28; original image inspected. Rules: owner Library tsr01011b - CoreRules - D&amp;D - Basic Rules Boxed Set(2).pdf, Mentzer DM rulebook pp19,24–25,30–31,35 and monster hit chart. All entries are optional stocks; choose 16–20 of 25 in actual dungeon, not required fights. Maximum counts are proposed fixed test selections, not automatic encounter counts. All have one attack, MV90/30. Exact weapon/armour items, room, roles, disposition, surprise, geometry not printed. Source arrays preserved; no new HP invented.</p>
			<table>
				<tr>
					<td><span>ID / reference</span></td>
					<td><span>Count / HP (max)</span></td>
					<td><span>AC / HD / damage / Save / ML</span></td>
					<td><span>Data / mechanics / recommendation</span></td>
				</tr>
				<tr>
					<td>S12, p25 #12</td>
					<td>Gnolls 1–4; 13,7,6,3</td>
					<td>5 / 2 / 2–8 or weapon+1 / F2 / 8</td>
					<td>Printed verified, runtime incomplete; blocked .5.1, .7.4, 1+ to 2 HD band; select conditional. No leader at this size (one per 20). Choose reviewed weapon route; +1 damage only.</td>
				</tr>
				<tr>
					<td>S15, p25 #15</td>
					<td>Hobgoblins 2–5; 9,8,6,4,3</td>
					<td>6 / 1+1 / 1–8 or weapon / F1 / 8</td>
					<td>Printed verified, roles unresolved; blocked .5.1, .7.4, 1+ to 2 band; select conditional. No daylight penalty; actual lair king/guard rule must be resolved.</td>
				</tr>
				<tr>
					<td>S16, p25 #16</td>
					<td>Goblins 1–8; 7,5,4,3,3,3,2,1</td>
					<td>6 / 1−1 / 1–6 or weapon / NM / 7</td>
					<td>Printed verified, roles unresolved; blocked .5.1, .7.4, normalized up-to-1 band; select conditional. Full daylight −1 hit, no torch penalty; 90ft infravision, dwarf hostility; actual lair king/guard rule.</td>
				</tr>
				<tr>
					<td>S20, p25 #20</td>
					<td>Bandits 1–4; 7,5,4,2</td>
					<td>6 / 1 / 1–6 or weapon / T1 / 8</td>
					<td>Printed verified, equipment/reaction incomplete; blocked .5.1, .7.4 gate, normalized HD1; select conditional. NPC thieves; optional higher leader; no automatic class bonus or surprise; confirm class-skill scope.</td>
				</tr>
				<tr>
					<td>S25, p25 #25</td>
					<td>Goblins 1–6; 6,5,5,4,3,2</td>
					<td>6 / 1−1 / 1–6 or weapon / NM / 7</td>
					<td>Printed verified, roles unresolved; same shared gates as S16; select conditional. Distinct original stock entry and HP/count, not renamed copy.</td>
				</tr>
			</table>
			<h2>A. Allocation</h2>
			<p>Retain five existing proposed IDs. Rechecked alternatives: S01/S07 Orcs have no printed 8HP leader required by Mentzer; S23 has 8HP but still requires leader damage+1, ML change and B1 movement override. Kobolds damage −1; skeletons undead immunities/turning; zombies delayed initiative; gnomes disposition and equipment; other candidates introduce poison, paralysis, disease, attachment, splitting, special scene rules. Upper/lower wandering and exceptional rooms reviewed for screening, not certified ready. Existing proposal exactly 39 unique IDs, no collisions: .1 S12 S15 S16 S20 S25; .2 S01–05; .3 S06–10; .4 S11 S13 S14 S17 S18; .5 S19 S21 S22 S23 S24; .6 U01–05; .7 U06 L01–04; .8 L05 L06 R53 R54. Retain as proposal only. .7.1 prior UAT specifically includes two upper wandering sets plus stock; ALEK must reconcile this against all-stock first batch before accepting selector.</p>
			<h2>B. Hard gates and scope</h2>
			<p>Common: actual approved active species versions and source-pinned snapshots, no source approval inferred from loader acceptance. Repo seed rows SourceChecked/Active=0; current live status/dates unverified. All five candidate fixtures Specified/ReadyForExecution=0; SQL deployment not evidenced. B1 labels optional stock as lair; Mentzer specifies royal groups in true goblin/hobgoblin lairs. No printed king HP in selected arrays. Owner/BON must explicitly settle stock group versus full tribal lair/edition override; cannot add or omit royals silently. Bandit class-skill scope also needs clarification. Authored post-Encounter scene with documented role, exact approved weapon, AC, surprise, reaction, positions, visibility, escape path and action constraints, no invented source facts. Prefer legal one-handed weapons; no poison/paralysis/condition/missile/magic story prerequisite unless actual scene requires. .6.1 weapon overlay (flail d8 vs legacy d6) or approved separate party/loadout; .6.2 if two-handed/initiative delay needed. .7.3 savings only if actual save actions arise. .006.5 state integration separate conditional. .5.1 morale: first death either side, half group unavailable, exactly once each; 2d6 adjusted ≤ ML continues; single-creature case first wound and quarter HP; source modifiers and simultaneous effects; mocked ESCAPED only where approved escape path/no pursuit; no false physical withdrawal. B1 morale optional but agreed project gate not silently disabled. .7.4 narrow source-aware capability/typed modifiers and normalized attack bands; no hardcoded monster branches. .7.1 existing selector integration.</p>
			<h2>C. DAVOS handover — not commissioned</h2>
			<p>Manifest and allocation proposal on exact SHA; candidate IDs b1.stock.12/.15/.16/.20/.25, scenarios B1-S12 etc. Correct roster schema (weapon vs equipment), explicit roles, dated version pins, exact source counts and actor IDs, approved scene and evidence refs. Three normalized candidate cases per fixture currently source review Specified, handoff/round Blocked. No auto approval or production writes. Use owner-authorized test fixture deployment only after gates. build_test_handoff and prepare_prototype_encounter currently demand approved scenario, ready cases, role ordinary/standard, weapon, scene approval, exact template actor IDs; reject any nonempty special-attacks text. Replace blanket veto with explicit per-actor capability validation of applicable rules, fail closed unknown. Keep species snapshot separate from source roster/overrides. rules_reference currently supports owner.HD1 only; normalized 1−1/1 and 1+1/2 required (at AC6 thresholds 13 and 12). engine currently morale disabled or blocked, stationary melee, one attack; existing initiative ties simultaneous. Inject verified rule profile/DiceKit per fixture. Bootstrap currently synthetic only; existing Meta START/RESET/UI allowlist and Orc-only targeting/status labels must generalize to trusted server-supplied visible roster IDs and labels. Retain one DM path, no SQL in combat or browser; no secret HP/room data in player projection. Approved receipt is not runtime proof. Regression includes source pins, invalid cases, typed modifiers, deterministic events, DB disconnect after start, five distinct fixtures and original synthetic 3v3. Evidence exact SHA + CI + live reader + BON UAT later.</p>
			<h2>D. Proposed UAT — all NOT RUN</h2>
			<p>For each U01–05 select, verify no mutation before START; START approved exact source ID/count/HP/equipment/role/version/scene in restricted tester evidence; play legal round, verify initiative, hit/miss and damage, morale outcome, RESET new encounter ID same starting values, fixed-dice replay. U01 S12 4 HP array exact, HD2 hit band and +1 damage only. U02 S15 5, 1+1 band and no daylight penalty. U03 S16 8, 1−1 band, ML7 and torch vs full daylight where supported. U04 S20 4, HD1 T1 save profile, no automatic backstab/surprise, ML8. U05 S25 6, distinct HP/count and IDs from S16, no stale actors. U06 negative readiness/unapproved/unknown/version/unsupported mechanic/invalid action checks with no dice or state change. U07 session isolation, cross-fixture switching, stale action, no DB after START, safe projections, original synthetic 3v3 regression. U08 two complete actual browser-to-DM-to-deterministic-combat demonstrations (proposed S12 and S25), real terminal victory/defeat or approved withdrawal, journal and actual model receipts, reset and replay; no simulated results. Morale fixed-dice pass/fail thresholds, first death both sides/half disabled and duplicate event tests. All five must complete at least actual round; independent BON UAT only after development. DnD_Test record later after execution; no PASS claimed.</p>
			<h2>E. Estimate and ALEK decision</h2>
			<p>Provisional: DAVOS fixture/registry/selector integration and regression 3–5h; BON five cases, two demos, evidence 1.5–2.5h; shared .5.1 2–3.5h; narrow .7.4/attack bands 2–3h; independent prerequisite UAT 0.75–1.5h; owner/BON data/scene adjudication 0.5–1h. Optional .6.1 additional 0.5–1h if needed. Shared stories not double counted against DAVOS. Existing .25h placeholder not credible. Rebaseline against Sprint3 20h cap, protected 2h, actuals and existing commitments; no automatic allocation or changes. ALEK to decide scope, resolve source/scene and selector wandering requirement and confirm dependencies; stop pending review.</p>
		</div>
