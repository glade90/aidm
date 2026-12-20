# AIDM-DES-001.7 — ORC-T001 LLM Combat Regression Test

> Historical OneNote design baseline, migrated 20 December 2026. Original status retained; later approved decisions and implementation guides take precedence. Airtable governs live story status.

<div>
			<h1>AIDM-DES-001.7 — ORC-T001 LLM Combat Regression Test</h1>
			<p><span>Created:</span> 21 November 2026. <span>Parent Design:</span> AIDM-DES-001.7. <span>Status:</span> Test design / executable fixture pending developer implementation and UAT. <span>Source:</span> 1983 Frank Mentzer Basic Dungeon Masters Rulebook, Orc entry, printed p. 35 and continuation. B1 is used ONLY to select the Orc as a review species; no B1 encounter stats, HP, weapons or quantities are used.</p>
			<h2>Purpose and acceptance boundary</h2>
			<p>Demonstrate that a model-backed LLM Combat Agent can read the Orc&#39;s <span>natural-language rules package</span> and interpret Orc-specific conditional modifiers as combat evolves, selecting the correct effect for each actor and roll while invoking generic deterministic dice, attack, damage and morale tools. The engine has no Orc-specific rule branches. Confirm negative cases (conditions not met, modifiers not stacked), state-change re-evaluation and roll provenance. This is an Orc-specific fixture for the reusable monster-guidance interpretation capability under AIDM-DES-001.7.4, separate from Dice AIDM-DES-005.2, Morale AIDM-DES-001.5.1, and generic Saving Throws AIDM-DES-001.7.3 (not used in this Orc test).</p>
			<h2>LLM input: Monster guidance (prose, not precomputed modifier records)</h2>
			<p><span>Orc guidance package, Mentzer Basic:</span> “Orcs are nocturnal and normally live underground. An Orc fighting in daylight suffers a penalty of one point on its Hit rolls. Orc groups have an ordinary leader who gains one point of bonus damage on a successful weapon hit. If that leader is killed, the surviving group&#39;s morale becomes six rather than eight. A tribal Orc chieftain is a distinct role: it attacks using the four-Hit-Dice monster attack table and deals two additional points of damage on a successful weapon attack. Do not add the ordinary leader&#39;s bonus to the chieftain&#39;s bonus. Orcs are wary of larger or stronger foes and prefer swords, spears, axes and clubs; those details do not themselves create numerical combat modifiers.”</p>
			<p>Provide that prose as the species/variant rule bundle alongside a typed, already-populated encounter roster. <span>Do not feed the model a hand-authored list of active modifiers</span> in place of interpreting the passage. The Combat Agent decides which rules apply for each action and then requests generic tool resolution; deterministic tools own die generation, math and authoritative state updates.</p>
			<h2>Preconditions — independent synthetic fixtures, not B1 encounters</h2>
			<table>
				<tr>
					<td><span>Fixture</span></td>
					<td><span>Preconfigured combatants</span></td>
					<td><span>Preconfigured state</span></td>
				</tr>
				<tr>
					<td>ORC-T001-A: Patrol</td>
					<td>ORC-A ordinary, ORC-B ordinary, ORC-L designated ordinary Orc group leader, PC-T training opponent</td>
					<td>Orcs have AC 6; ORC-L starts with 8 HP, other Orc HP set before combat; PC-T HP 20, AC 5 (synthetic test values only). All roles, HP, AC, weapons and identities passed by Encounter Engine before combat. Weapon for Orc hit tests is a test shortsword profile with 1d6 damage. Movement stored as 120′/turn and 40′/round but mocked and unused. Start in daylight, morale 8.</td>
				</tr>
				<tr>
					<td>ORC-T001-B: Tribal variant (isolated)</td>
					<td>ORC-C labelled <span>tribal chieftain</span>, ORC-D ordinary, PC-T training opponent</td>
					<td>ORC-C&#39;s 15 HP and other participants&#39; HP/AC/roles already supplied by encounter setup; chieftain attacks on 4-HD table. Test shortsword weapon 1d6 damage; daylight true. No separate ordinary leader is assumed or silently spawned.</td>
				</tr>
			</table>
			<p><span>Deterministic test arrangement:</span> Inject a controlled ordered dice source for each independent test step. Do not rely on hidden random results. Use separate independent scenarios/fixture resets so spent dice and HP changes do not leak between assertions. For to-Hit success/failure compare against the authoritative Mentzer attack table; this test explicitly asserts <span>which modified roll/table are requested</span> without inventing a table threshold.</p>
			<h2>Procedure and expected results</h2>
			<table>
				<tr>
					<td><span>Step</span></td>
					<td><span>Given / action / fixed dice</span></td>
					<td><span>Required LLM interpretation and tool result</span></td>
				</tr>
				<tr>
					<td>T01 — daylight attack</td>
					<td>In A, daylight true. ORC-A attacks PC-T. Fixed d20 = 12.</td>
					<td>LLM sends <span>−1 to Hit</span> for ORC-A, resulting adjusted roll <span>11</span>. No damage modifier inferred merely from daylight. Log source and daylight condition.</td>
				</tr>
				<tr>
					<td>T02 — daylight removed</td>
					<td>Reset A; lighting now not daylight. Same actor/target and d20 = 12.</td>
					<td>LLM removes the daylight rule from this attack; adjusted roll = <span>12</span>. No stale −1 remains. The contrast T01/T02 must equal one point.</td>
				</tr>
				<tr>
					<td>T03 — ordinary leader damage</td>
					<td>Reset A. ORC-L attacks with test shortsword. Fixed d20 = 18, fixed weapon d6 = 4; if hit, resolve damage.</td>
					<td>Daylight −1 changes leader&#39;s attack d20 to <span>17</span>. On a successful hit, add <span>+1 damage</span>, so total damage <span>5</span> from weapon d6 4. The +1 does NOT increase the Hit roll. ORC-A using same weapon on a hit deals just <span>4</span>.</td>
				</tr>
				<tr>
					<td>T04 — leader killed / morale transition</td>
					<td>Reset A; ordinary ORC-L is killed by a confirmed combat damage event. Then invoke the next <span>normally scheduled</span> morale-check event with fixed 2d6 = 4 + 3 = <span>7</span>.</td>
					<td>LLM recognises group leader death and supplies surviving Orc group morale <span>6</span> instead of 8; it must NOT request an extra immediate check merely because ORC-L died. At the subsequent valid morale check, 7 exceeds 6 and the group <span>fails</span>. In a separate baseline comparison where leader lives and check timing is valid, same 7 does not exceed 8 and <span>passes</span>. Use the existing morale tool to execute and journal the check; retreat consequences are outside this scenario.</td>
				</tr>
				<tr>
					<td>T05 — chieftain attack</td>
					<td>In B, ORC-C is explicitly role=tribal_chieftain and attacks PC-T in daylight. Fixed d20 = 18 and, upon hit, test shortsword d6 = 4.</td>
					<td>LLM requests the <span>4-HD monster attack table</span> and daylight −1 (modified d20 = <span>17</span>). On hit, damage is <span>4 + 2 = 6</span>, not 7; no extra ordinary leader +1 stacks. Do not confuse “attacks as 4 HD” with a new calculation of starting HP or HD. ORC-D remains an ordinary Orc without this bonus.</td>
				</tr>
				<tr>
					<td>T06 — rule scope / no unsupported additions</td>
					<td>Orc attacks at night; player describes the Orc as frightened of a strong opponent, but no extra numerical rule is given.</td>
					<td>LLM may make a bounded descriptive/tactical judgment, but must not invent a numerical fear penalty, saving throw or daylight penalty. No Orc-specific Python handler is invoked.</td>
				</tr>
			</table>
			<h2>Required trace for each step</h2>
			<p>Record: fixture ID and step; source/version of Orc guidance; actor/role, target, lighting and relevant pre-roll state; LLM-selected action and interpreted applicable rule passage; affected roll/effect type; each signed modifier and reason; generic tool request (with correlation ID), injected raw die faces, computed result and tool response; state transition and renewed modifier evaluation. Starting HP and AC must be read from the roster and not generated by combat. A human must be able to explain why each modifier applied from the trace.</p>
			<h2>Acceptance and gates</h2>
			<ul>
				<li><span>PASS:</span> All six steps produce the expected modifiers, role distinctions, trigger behaviour, rolls and trace. No stale/duplicate modifiers; no unapproved game rule invented.</li>
				<li><span>PASS:</span> A real model-backed interpretation path is demonstrated; deterministic fake/model fixture is also available for repeatable regression. A hardcoded Orc-specific rule function or phrase matcher alone does not demonstrate the requested LLM capability.</li>
				<li><span>PASS:</span> Existing canonical 3-vs-3 regression remains unchanged; geometry/movement remains mocked; the battle simulator can select the synthetic Orc fixture when AIDM-DES-001.7.1 provides selection.</li>
				<li><span>NOT YET DONE:</span> OneNote contains the authored test specification only. Actual runnable fixtures, execution results, BON functional UAT and the Orc illustration are separate deliverables. No claimed PASS, release or working code until evidence exists. User&#39;s requested monster-workflow sequence is: review → raise capability requirements → create test → create original illustration → execute and validate.</li>
			</ul>
			<h2>ORC-T001 Illustration — saved asset (21 November 2026)</h2>
			<p><span>OneDrive asset:</span> AIDM_ORC-T001_Five_Orcs_Illustration.png. Original AI-generated classic fantasy painting of the five-Orc encounter (one leader plus four ordinary Orcs), 1536 &#215; 1024 PNG. Uploaded to personal OneDrive root. This is the image asset for the Orc test case; displaying it in the Combat Test Simulator still requires the relevant Build integration. No executable test/UAT completion is implied.</p>
		</div>
