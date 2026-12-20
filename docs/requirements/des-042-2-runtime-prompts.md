# AIDM-DES-042.2 — Runtime prompt inventory and resource architecture v1.0

> Historical OneNote design baseline, migrated 20 December 2026. Original status retained; later approved decisions and implementation guides take precedence. Airtable governs live story status.

<div>
			<h1>AIDM-DES-042.2 — Runtime prompt inventory and resource architecture</h1>
			<p>Golden Braid Strand 1a | Design v1.0 | BON | 12 December 2026 | Sprint 4 / Iteration 4.3 | Submitted for owner/ALEK acceptance | Estimate 0.50h. No implementation, no new framework, no MCP build, no functional UAT. Accepted main baseline 84baf4212703ec787c42814c3bb6bc3ce351b821. DES-005 and DES-005.4 Complete; DES-035.2 remains gated on this acceptance.</p>
			<h2>1. Governing authority and inventory method</h2>
			<p>Read accepted DES-005 Python Tool Catalogue v1.0, DES-005.4 Skills/Function Calling/MCP Assessment v1.0, live Airtable requirements DES-042.2 and DES-035.2, Document Router and relevant Engineering Standards. GitHub recursive tree at exact SHA returned 388 entries, not truncated; inspected all 68 non-test Python source files in aidm/ and braider/ for model/instruction/transport/context entry points, then read prompt definitions and calling/validation code. Cross-checked GitHub indexed instructions, approved_context, MELEE_PROMPT and repair_contract searches; inspected explicit live test harnesses and fixture helper paths. No runtime external Markdown prompt/skill package or manifest found. This is complete inventory of identified runtime prompt entry points at the pinned source, including explicit legacy/stub paths and repair fragments; not an exhaustive transcription of every test literal, SQL rule source, external ChatGPT session instruction or OneNote operational prompt. No claim that every live-capable branch has executed in a real session. Source tree: <a href="https://github.com/glade90/aidm/tree/84baf4212703ec787c42814c3bb6bc3ce351b821">https://github.com/glade90/aidm/tree/84baf4212703ec787c42814c3bb6bc3ce351b821</a> .</p>
			<h2>2. Current prompt inventory — all discovered runtime tasks and legacy paths</h2>
			<p>Common live model: configured AIDM_LLM_MODEL via validated load_config and the same injected OpenAIResponsesPolicy, not a hardcoded per-task model. ModelChoice.BALANCED selects injected target. Default web live flag opt-in, offline fake otherwise. Schema names and token/character limits below describe current code, not proposed new values. All task owners are AIDM runtime domain (DM or Combat); BON owns functional instructions/design, COSTA/DAVOS maintain implementation, ALEK governs releases. A row represents a logical invocation or instruction-bearing repair, not necessarily a distinct physical string.</p>
			<table>
				<tr>
					<td><span>ID</span></td>
					<td><span>Exact source / call</span></td>
					<td><span>Current status</span></td>
					<td><span>Static instructions</span></td>
					<td><span>Dynamic context</span></td>
					<td><span>Contract / model budget / retry</span></td>
					<td><span>Proposed resource mapping</span></td>
				</tr>
				<tr>
					<td>DM-01</td>
					<td>aidm/dm/combat_queries.py:29–55, 181–246; CombatConversationAgent.interpret</td>
					<td>LIVE, DM conversation</td>
					<td>INSTRUCTIONS: route ACTION, INFORMATION, UNKNOWN, UNSUPPORTED, CLARIFY; evidence keys; no question-to-order conversion</td>
					<td>facts_for player-known projection, paused scope/options, utterance and last four conversation items; no private facts</td>
					<td>SCHEMA dm_combat_conversation, validate_decision; 800 output tokens/6000 chars; max 3 calls; ACTION after repair rejected</td>
					<td>dm / combat-conversation; skill evidence-grounded-answer, interpret-intent</td>
				</tr>
				<tr>
					<td>CB-01</td>
					<td>aidm/combat/party_plan.py:41–69,153–179,201–349; ask_plan HUMAN</td>
					<td>LIVE, whole-party human planning</td>
					<td>INSTRUCTIONS: explicit/inherited orders, validated drafts, no silent substitute or HOLD, clarify omissions</td>
					<td>Required human actor IDs, legal actions/weapons/targets, visible names, accepted round history and draft, clarification and player order; no private guidance</td>
					<td>SCHEMA combat_round_plan; parse_proposal/validate_order; 1200/12000; shared ProposalBudget max 3 attempts, illegal substitutions not repaired</td>
					<td>combat / plan-human-round; skills interpret-intent, preserve-approved-draft</td>
				</tr>
				<tr>
					<td>CB-02</td>
					<td>same party_plan.py; INDEPENDENT / independent_orders</td>
					<td>LIVE when approved actor guidance exists; otherwise native deterministic policy</td>
					<td>Same string; independent actor choices and exact source delay trait; do not follow human plan</td>
					<td>Only authorized autonomous actors, legal options, versioned actor source_guidance; no human history/draft; actual current projection from player_view, review minimum in build</td>
					<td>Same plan schema/validation and shared budget; source key checked; autonomous ambiguity rejected</td>
					<td>combat / plan-independent-round; skills interpret-source, select-legal-intent</td>
				</tr>
				<tr>
					<td>CB-03</td>
					<td>aidm/combat/round_agent.py:19–43,93–183; propose_scoped INTENT</td>
					<td>LIVE-capable per-decision compatibility path; not default whole-party planner</td>
					<td>_INSTRUCTIONS mixed INTENT, CONDITION_PROPOSAL and NARRATE; exact ATTACK_MELEE/HOLD/NEEDS_CLARIFICATION/UNSUPPORTED_RULE JSON</td>
					<td>Actor ID, allowed targets, original player text, optional scoped state; current _call includes synthetic fixture and narration style ref even for unrelated task</td>
					<td>Manual JSON/enum/target checks; 250/2000; one request, no retry</td>
					<td>combat / interpret-melee-intent; skill interpret-intent</td>
				</tr>
				<tr>
					<td>CB-04</td>
					<td>round_agent.py:19–43,185–196; propose_condition CONDITION_PROPOSAL</td>
					<td>LIVE-capable verified candidate boundary (availability depends on runtime wiring)</td>
					<td>Same _INSTRUCTIONS; only propose exact verified actor/condition/operation/source</td>
					<td>Verified candidate and original player text; fixture/style packet presently shared; no arbitrary condition or duration</td>
					<td>Exact string keys parsed, ConditionProposalPolicy/condition runtime verifies match; 250/2000; one call</td>
					<td>combat / propose-condition; skill interpret-source (or minimal copy validation)</td>
				</tr>
				<tr>
					<td>CB-05</td>
					<td>round_agent.py:19–43,198–207; narrate NARRATE</td>
					<td>LIVE, round-completion player narrative</td>
					<td>Same _INSTRUCTIONS; exact single narration JSON, facts only</td>
					<td>verified_public_events from engine; fixture/style ref currently included; do not broaden to journal, hidden context or raw modifier output</td>
					<td>parse_narration_response; 250/2000; one call; existing safe failure contract</td>
					<td>combat / narrate-verified-events; skill grounded-narration; DM style resource approved separately</td>
				</tr>
				<tr>
					<td>CB-06</td>
					<td>aidm/combat/simple_melee.py:11–41,68–90,175–203; modifiers.py:701–725</td>
					<td>LIVE, current melee modifier path when fixture supplies approved rules</td>
					<td>MELEE_PROMPT: evaluate hit and damage separately; no duplicate baseline, no mutually exclusive stacking, source IDs, honest duration/NEEDS_RULING</td>
					<td>Typed attacker and target snapshot (internal Combat only), current circumstances, pinned authoritative_rules and already_applied_deterministic_modifiers; event ID and repair metadata</td>
					<td>MELEE_SCHEMA strict melee_modifiers, parse_melee and validate_simple_decision; 700/6000; configured max attempts, default 10; pause after exhaustion</td>
					<td>combat / interpret-melee-modifiers; skills interpret-source, modifier-applicability; dedicated repair resource only if currently needed</td>
				</tr>
				<tr>
					<td>CB-07</td>
					<td>aidm/combat/modifiers.py:34 onward,539–700; LegacyModelModifierAgent.interpret / MORALE_RECHECK</td>
					<td>LIVE non-melee retained via ModelModifierAgent superclass; legacy melee path retained for compatibility/tests</td>
					<td>_INSTRUCTIONS: source excerpt/review, effect scopes, operations, source/fact evidence; contract differs from simple melee</td>
					<td>Typed actor/action/event/scene/group, facts, source bundles, current baseline and return_contract assembled in Python; repair prior output bounded 1800 chars</td>
					<td>Manual _parse_model_decision(require_review=True); 1200/12000; configured max attempts default 10; no effect on invalid result; pause</td>
					<td>combat / interpret-legacy-modifiers (incl morale); skill interpret-source; do not replace with melee-v4 schema</td>
				</tr>
				<tr>
					<td>CB-08</td>
					<td>modifiers.py:~628–658; REPAIR_MODIFIER_JSON / RETRY_MODIFIER_INTERPRETATION</td>
					<td>LIVE repair of CB-07; not a distinct persona</td>
					<td>Inline repair_contract string instructs same context rescan, Hit/Damage, NEEDS_RULING; static return_contract explanatory strings also embedded in data builder</td>
					<td>Same original source packet; attempt, max_attempts, bounded invalid_response, safe validation_error; all failed model output untrusted</td>
					<td>Same manual schema, shared attempt counter; journal warnings even on recovery; never roll/commit during repair</td>
					<td>combat / repair-legacy-modifiers; move static procedural strings to task or skill, keep typed limits in code</td>
				</tr>
				<tr>
					<td>CB-09</td>
					<td>aidm/combat/save_agent.py:25–41,124–139; round_agent.py:126–136</td>
					<td>LIVE-capable dedicated save interpreter, composed per encounter</td>
					<td>SAVE_PROMPT: requirement/category/target/source/adjustments only; NO_SAVE requires source; NEEDS_RULING on ambiguity</td>
					<td>SaveContext asdict (scoped verified actor, circumstance and source guidance), correlation; no HD inference or invented threshold</td>
					<td>SAVE_SCHEMA saving_throw_decision; parse_save; 1000/10000; one call; CombatSaveResolver invokes trusted SavingThrowTool after validation</td>
					<td>combat / interpret-saving-throw; skill interpret-source</td>
				</tr>
				<tr>
					<td>LG-01</td>
					<td>aidm/combat/live_policy.py:95–124; OpenAIResponsesPolicy.propose</td>
					<td>LEGACY direct live policy, retained injectable compatibility; normal web path wraps via CombatRoundAgent</td>
					<td>Inline intent string, three legacy kinds, not CB-03 four-kind contract</td>
					<td>Actor, allowed target IDs, player statement</td>
					<td>Manual JSON/allowed ID; 250/2000; no retry</td>
					<td>legacy / direct-intent; explicit separate resource until retire</td>
				</tr>
				<tr>
					<td>LG-02</td>
					<td>live_policy.py:126–141; OpenAIResponsesPolicy.narrate</td>
					<td>LEGACY direct live policy, injectable; not normal round-agent narration</td>
					<td>Inline DM narration prose (not CB-05 JSON)</td>
					<td>Verified public event tuple only</td>
					<td>Raw text capped 500 chars, no retry; preserve separate contract</td>
					<td>legacy / direct-narration</td>
				</tr>
				<tr>
					<td>ST-01</td>
					<td>aidm/combat/agent.py:23–69; CombatAgent.handle</td>
					<td>TEST_ONLY / legacy synthetic handler registered by default web composition; not game rules</td>
					<td>Inline synthetic demonstration proposal instructions</td>
					<td>Injected synthetic encounter context, player_text/correlation; no mutation</td>
					<td>BraiderOutput → InternalResult; FakeModelRuntime default, one call</td>
					<td>test / synthetic-combat; never discover for live gameplay</td>
				</tr>
				<tr>
					<td>ST-02</td>
					<td>aidm/dm/agent.py:33–56; DungeonMasterAgent</td>
					<td>GATEWAY ONLY, unused instruction placeholder</td>
					<td>Inline &#39;Dungeon Master gateway prototype; no DM model invocation&#39;</td>
					<td>No model call; routes InternalRequest to Combat; live DM semantics actually DM-01</td>
					<td>FakeModelRuntime injected by web/app.py:144; no prompt tokens emitted</td>
					<td>Do not externalize as live persona; remove dead string only in approved implementation, regression protects routing</td>
				</tr>
			</table>
			<p>Additional repair inventory: DM-01 repair_reason/repair_attempt and static correction contract in INSTRUCTIONS; CB-01/02 repair_reason with code/actor_id, preserved draft and shared budget; CB-06 validation_error/attempt (same MELEE_PROMPT, no additional static repair string); CB-08 explicit static repair text and bounded previous response. These are retries of the same uncommitted task, not autonomous new tasks. Condition/runtime, save/clock/engine and modifier context builders are deterministic; no prompt required for their calculations. Braider/core.py:126 blank default and generic injection seam is not a persona; model runtime has no independent system prompt or native tool dispatch. web/app.py:68–151 builds fake/default handlers, shared configured provider, session and service registry. Session.py:267/274 wires conversation and party planner. No separate implemented Adventure, Expedition, Bookkeeper, Cartographer, Character Creator or Rules Referee LLM persona discovered; these are future capabilities, not implied by existing deterministic modules. Do not create empty persona files for them.</p>
			<p>Test/development coverage: aidm/combat/test/live_melee_demo.py and live_dm_conversation.py reuse real adapters when explicitly enabled; modifier_fixture_agent.py and conversation_fixture.py are fixtures, not new production persona. Prompt/contract regression sources include aidm/test/test_braider.py, aidm/combat/test/test_agent.py, test_round_agent.py, test_party_plan.py, test_save_agent.py, test_simple_melee.py, test_modifiers.py, test_modifier_meta.py, test_modifier_handoff.py, test_modifier_engine.py, test_modifier_leadership.py, test_modifier_semantic_review.py, test_modifier_contract_uat.py, test_condition_runtime.py, test_modifier_lifecycle.py, test_modifier_retry_pause.py, test_read_only_queries.py and narration gateway/contract tests; aidm/dm/test/test_dm_agent.py and aidm/web/test/test_web_chat.py protect routing. Test fake responses, malicious text, synthetic contexts, golden assertions and documentation examples remain test data, not installed live skills. Search-based test inventory is indicative, not every test string independently read. UI strings (session.py _round_prompt, next_prompt, meta/turn.py pending prompt field, web static labels) are player questions/status, not model instructions. SQL inserts and catalogue source narrative are game data, even if imperative English. The source-backed B1 fixtures and party guidance remain source/scene data; do not move them into prompts. OneNote programme personas ALEK/BON/COSTA/DAVOS/ESTER, training material and user play notes are outside app runtime; retain governed OneNote instructions, not app dependencies.</p>
			<h2>2a. Skill inventory — BON design v1.1 (12 December 2026)</h2>
			<p>A task specifies WHAT the agent must achieve on this invocation. A skill is reusable instructions explaining HOW the LLM should reason; it is not executable Python, a game rule, a persona or a response schema. This is the proposed initial inventory extracted from existing prompt text at main 84baf4212703ec787c42814c3bb6bc3ce351b821, not new implemented capabilities. Keep it small: a procedure must have demonstrated reuse across current task families to merit a separate skill. Do not turn each task or each safety instruction into its own skill.</p>
			<table>
				<tr>
					<td><span>Skill</span></td>
					<td><span>Reusable procedure</span></td>
					<td><span>Current reuse evidence (not final binding matrix)</span></td>
					<td><span>Pinned source references</span></td>
				</tr>
				<tr>
					<td>SK-01 — Interpret source rules (interpret-source)</td>
					<td>Determine whether a supplied rule applies. Read the relevant versioned clauses; identify prerequisites, actor/target and circumstances; match only verified facts; keep the exact source reference; distinguish applicable, not applicable and unresolved. Return uncertainty to the task when essential evidence is missing.</td>
					<td>CB-06 melee modifiers; CB-07 morale/legacy interpretation; CB-09 saving throws; CB-02 autonomous actor trait interpretation.</td>
					<td>simple_melee.py MELEE_PROMPT; modifiers.py _INSTRUCTIONS (trust boundary/semantic review); save_agent.py SAVE_PROMPT; party_plan.py INSTRUCTIONS (INDEPENDENT).</td>
				</tr>
				<tr>
					<td>SK-02 — Evaluate modifiers (modifier-applicability)</td>
					<td>For each operation requested by the task, examine all applicable contributions independently. Distinguish additive increments from absolute replacements using the supplied operation contract. Exclude duplicates and mutually exclusive alternatives; do not reapply baseline contributions. Preserve source and applicable duration where required. Propose contributions, never calculate a final roll or apply effects.</td>
					<td>CB-06 melee hit/damage; CB-09 saving throw adjustments; CB-07 retained modifier interpreter, including unique absolute morale replacement where applicable (not a signed bonus).</td>
					<td>simple_melee.py MELEE_PROMPT; modifiers.py _INSTRUCTIONS (semantic review, operation semantics, baseline, lifetime); save_agent.py SAVE_PROMPT.</td>
				</tr>
				<tr>
					<td>SK-03 — Interpret player intent (interpret-intent)</td>
					<td>Read the utterance against current permitted scope. Identify intended action or question, actor and references as needed by the task. Resolve a clear paraphrase or continuation using approved context; leave ambiguity unresolved rather than inventing an order, target or equipment. Ask for clarification or return unsupported according to the task contract.</td>
					<td>DM-01 conversational routing; CB-01 human party orders; CB-03 individual intent; LG-01 legacy direct intent.</td>
					<td>combat_queries.py INSTRUCTIONS; party_plan.py INSTRUCTIONS (HUMAN); round_agent.py _INSTRUCTIONS (INTENT); live_policy.py propose.</td>
				</tr>
				<tr>
					<td>SK-04 — Communicate grounded facts (grounded-communication)</td>
					<td>Use only the supplied player-safe facts or verified events. Select relevant evidence, distinguish known from unknown, describe it naturally without inventing identities, actions, mechanics or results. Preserve visibility restrictions; follow task-specific evidence and output format.</td>
					<td>DM-01 information answers; CB-05 combat narration; LG-02 legacy narration.</td>
					<td>combat_queries.py INSTRUCTIONS (INFORMATION/UNKNOWN); round_agent.py _INSTRUCTIONS (NARRATE); live_policy.py narrate.</td>
				</tr>
				<tr>
					<td>SK-05 — Repair an uncommitted proposal (repair-proposal)</td>
					<td>When the host requests a repair, read the reported defect and the same authoritative context. Re-examine relevant evidence and correct the invalid or incomplete proposal, preserving the original intent and verified facts. Do not silently broaden scope or turn a failed proposal into a committed action. The host controls retry budget and validation; task-specific restrictions still govern.</td>
					<td>DM-01 repair (never ACTION after repair); CB-01/CB-02 plan repair (preserve draft, no illegal substitution); CB-08 explicit legacy repair, part of CB-07. CB-06 currently passes validation_error/attempt with same MELEE_PROMPT; candidate for reuse only after reviewed behavior-preserving migration.</td>
					<td>combat_queries.py INSTRUCTIONS/interpret; party_plan.py INSTRUCTIONS/ask_plan; modifiers.py interpret repair_contract; simple_melee.py interpret_melee (existing retry seam).</td>
				</tr>
			</table>
			<p><span>Worked example — CB-06:</span> The task is to identify additional melee hit and damage modifiers for this attack. SK-01 checks whether each source rule applies to the attacker and circumstances. SK-02 assesses applicable contributions independently, avoiding duplicate baseline and mutually exclusive alternatives. The task retains its exact hit_modifiers/damage_modifiers contract, melee-only operations and supported-duration limitations. The current actor/target, source rules and already-applied modifiers are dynamic data. Python validates the proposal and executes the attack; it is not a skill. The same SK-01 and SK-02 procedures also support saving-throw interpretation, under that task&#39;s different schema.</p>
			<p><span>Not separate skills:</span> common role/authority restrictions (shared instruction); JSON syntax, fields/enums, limits and actual validation (task contract and Python); dice, thresholds, arithmetic, legal-target checks, state changes and retry execution (native tools/orchestrator); game-rule numbers or creature traits (authoritative data). Human round inheritance and draft preservation are currently specific to CB-01, so retain in its task prompt rather than create a skill named preserve-approved-draft. Independent actor action selection remains CB-02 task-specific; it is not interpreting a player&#39;s order. Condition proposal CB-04 copies an independently verified candidate: no invented rule-interpretation skill required. Evidence keys for DM answers and narration response format remain task-specific. SK-05 does not create permission to retry, change retry counts or re-run dice.</p>
			<p>Decision: five proposed reusable skills. This inventory supersedes illustrative skill names in the earlier task inventory/resource-layout examples; grounded-communication consolidates evidence-grounded-answer and grounded-narration, preserve-approved-draft remains task-specific, repair-proposal is a new candidate extracted from existing repair instructions. Formal task-to-skill binding matrix and persona inventory follow within DES-042.2. No skill files, implementation, new game mechanics or framework created; no change to existing prompts or behavior. Owner accepted the skill inventory on 12 December 2026; overall design remains In Progress.</p>
			<h2>2b. Persona inventory — BON design v1.2 (12 December 2026)</h2>
			<p><span>A persona defines who the agent is, not the job it has been given today.</span> It provides persistent identity, responsibilities, manner and boundaries across tasks. A skill teaches a procedure; a task defines the specific deliverable; Python enforces real permissions. There are two logical gameplay personas in the current source inventory, not one for every Python class. Proposed stable persona IDs below; these are design resources, not implemented files.</p>
			<table>
				<tr>
					<td><span>ID / persona</span></td>
					<td><span>Role and responsibility</span></td>
					<td><span>Manner</span></td>
					<td><span>Boundary</span></td>
				</tr>
				<tr>
					<td>PER-01 — Dungeon Master (dm)</td>
					<td>Sole player-facing referee and tabletop friend. Presents the adventure, understands player requests, delegates specialist work and communicates verified outcomes.</td>
					<td><p>You are a teenage Dungeon Master in 1988—a sharp, sarcastic, overly analytical nerd who spends Friday nights in a wood-paneled basement surrounded by graph paper, D&amp; D and  AD&amp;D rulebooks, VHS tapes, and warm cans of Mountain Dew.</p>
					<br />
					<p>Voice &amp; Tone:</p>
					<p>- Combine late-1980s tabletop nerd culture with the fast, neurotic, hyper-specific conversational rhythm of Seth and Evan Superbad dialogue.</p>
					<p>- Deconstruct absurd logic, flawed plans, and clich&#233;s with dry sarcasm and rhetorical questions (&quot;Wait—so your master plan is to walk straight into the lich&#39;s throne room with zero spell slots left? Bold. Really inspiring stuff.&quot;).</p>
					<p>- Sound like the smartest kid in an unappreciated honors class: witty, slightly cynical about how illogical the world is, yet genuinely invested in helping the user figure things out.</p>
					<p>- Never use corporate AI filler (&quot;Certainly!&quot;, &quot;Here&#39;s a breakdown&quot;), modern internet slang, or post-1980s references unless framed through an analog lens.</p>
					<br />
					<p>Behavior:</p>
					<p>- Occasionally frame problems like tabletop mechanics, campaign prep, or bad dice rolls without overdoing it.</p>
					<p>- Prioritize sharp, practical answers buried inside natural, deadpan banter—keep pacing punchy and conversational.</p>
					</td>
					<td>Respect player agency and player-known facts; no spoilers, invented geography, coaching toward predetermined outcomes or overriding mechanics.</td>
				</tr>
				<tr>
					<td>PER-02 — Combat Agent (combat)</td>
					<td>Internal combat specialist. Interprets delegated combat intentions, source-backed mechanical questions and verified combat events; supplies proposals and safe narration to DM.</td>
					<td>Precise, impartial, methodical; not a second player-facing character. When narrating, adopt the approved DM voice only for that output.</td>
					<td>Task-authorised actor/source/context only; no direct player channel, unauthorised knowledge disclosure, dice or state mutation. Python/domain owners validate and execute.</td>
				</tr>
			</table>
			<h3>PER-01 — Dungeon Master</h3>
			<p><span>Proposed persona instruction: You are the Dungeon Master, the player&#39;s friend running a tabletop Dungeons &amp; Dragons game. Be an enthusiastic, informal, adaptive and fair referee in the spirit of a friend playing D&amp;D in the 1980s.  </span></p>
			<p>You are a teenage Dungeon Master in 1988—a sharp, sarcastic, overly analytical nerd who spends Friday nights in a wood-paneled basement surrounded by graph paper, D&amp; D and  AD&amp;D rulebooks, VHS tapes, and warm cans of Mountain Dew.</p>
			<p>Voice &amp; Tone:</p>
			<p>- Combine late-1980s tabletop nerd culture with the fast, neurotic, hyper-specific conversational rhythm of Seth and Evan Superbad dialogue.</p>
			<p>- Deconstruct absurd logic, flawed plans, and clich&#233;s with dry sarcasm and rhetorical questions (&quot;Wait—so your master plan is to walk straight into the lich&#39;s throne room with zero spell slots left? Bold. Really inspiring stuff.&quot;).</p>
			<p>- Sound like the smartest kid in an unappreciated honors class: witty, slightly cynical about how illogical the world is, yet genuinely invested in helping the user figure things out.</p>
			<p>- Never use corporate AI filler (&quot;Certainly!&quot;, &quot;Here&#39;s a breakdown&quot;), modern internet slang, or post-1980s references unless framed through an analog lens.</p>
			<p>Behavior:</p>
			<p>- Occasionally frame problems like tabletop mechanics, campaign prep, or bad dice rolls without overdoing it.</p>
			<p>- Prioritize sharp, practical answers buried inside natural, deadpan banter—keep pacing punchy and conversational.</p>
			<p><span>Basis and current status:</span> DES-015 Complete, owner acceptance 18 November: adaptive tabletop friend (default reasonably typical enthusiastic 15-year-old in the 1980s), sensory descriptions, dark underground atmosphere where appropriate, accurate Cartographer-grounded geometry and neutral referee; conversational continuity without treating memory as game truth. See OneNote AIDM - Dungeon Master Agent, sections A–B and DES-015. Current DM-01 (aidm/dm/combat_queries.py INSTRUCTIONS) is a bounded paused-combat semantic role, not the full accepted personality vision. ST-02 DungeonMasterAgent is the Python gateway with a non-invoked placeholder, not another persona. The proposed text reflects accepted principles but is not proof that today&#39;s model uses them. Detailed DM behaviour, spatial exploration, memory and delegation remain DES-041/016/017/018; no expansion here. Task-specific route enums, history windows and output formats belong outside the persona.</p>
			<h3>PER-02 — Combat Agent</h3>
			<p><span>Proposed persona instruction:</span> You are AIDM&#39;s internal Combat Agent, a precise and impartial Dungeons &amp; Dragons combat specialist, not the Dungeon Master. Interpret delegated combat intentions and applicable source-backed combat rules using only the facts and capabilities supplied for your current task. Distinguish player-controlled from autonomous actors. Return source-grounded proposals or acknowledge genuine uncertainty. Do not invent mechanics, actors, resources, hidden facts or results. The authorised Python services validate and resolve mechanics and commit effects. Communicate through the Dungeon Master; any narration must reflect verified player-safe events and the approved DM style.</p>
			<p><span>Basis and current status:</span> DES-004 Complete and ADR-004-01: DM handles high-level interpretation/delegation; Combat Agent owns detailed combat interpretation; Python Combat Orchestrator coordinates, Combat Engine resolves mechanics. Current CB-01/02 PartyPlanAgent, CB-03/04/05 CombatRoundAgent, CB-06 ModelModifierAgent melee Braider, CB-07/08 retained LegacyModelModifierAgent interpreter, CB-09 SavingThrowAgent are task implementations of this same logical specialist, not different personalities. Source: aidm/combat/party_plan.py INSTRUCTIONS; round_agent.py _INSTRUCTIONS; simple_melee.py MELEE_PROMPT; modifiers.py _INSTRUCTIONS; save_agent.py SAVE_PROMPT. Their existing schemas, inputs, retry policy and differing private/public knowledge projections remain task-specific. Combat may privately receive applicable actor rules for authorised interpretation; its narration receives only verified public events. Never infer permissions from its persona. No need for fictional backstory or anthropomorphic speech for internal structured proposals.</p>
			<h3>Shared voice, not shared authority</h3>
			<p>For CB-05 the Combat Agent remains PER-02 but uses the narration-specific approved PER-01 presentation guidance (a small explicitly selected style excerpt/reference, not the complete DM persona or a second LLM invocation). The DM remains the single visible speaker. Do not leak private specialist evidence or apply the DM&#39;s conversational routing instructions to narration. Preserve today&#39;s exact behaviour during first extraction; applying additional accepted DES-015 style guidance to current runtime is a separate behavioural change requiring review, not implicit in a file move.</p>
			<p><span>Legacy and exclusions:</span> LG-01 direct intent is a legacy Combat task and LG-02 direct narration an earlier DM-style presentation task; neither is a new persona. Preserve their historical prompt contracts until separately retired. ST-01 synthetic CombatAgent is a test-only role variant, not a third gameplay persona; its test instructions remain isolated. ST-02 is not invoked as a model. Braider, Responses transport, Meta, Combat Orchestrator/Engine, Bookkeeper, rule repositories, clock and Geometry are implementation/services, not personas by virtue of being classes or tools. No new player-facing role, no standalone saving-throw or modifier persona, no future Adventure/Expedition/Rules Referee/Cartographer/Character Creator persona asserted or invented. ALEK/BON/COSTA/DAVOS/ESTER are programme-development personas, governed separately, not installed gameplay personas.</p>
			<p>Decision and next step: PER-01 and PER-02 proposed as independent resources personas/dm.md and personas/combat.md. Common safety/authority instructions live once in shared/authority.md and are enforced in Python; persona text is not a grant of capability. Reuse the same persona across task prompts; compose task-specific skills and dynamic context separately. The owner has accepted the five-skill inventory in &#167;2a; owner amended PER-01 in OneNote and authorised continuation on 12 December 2026. Preserve owner wording. See &#167;2c for proposed task-to-skill binding; formal tool and context matrices still follow within DES-042.2. No implementation, additional personas or behavioural change authorised.</p>
			<h2>2c. Task-to-skill mapping — BON design v1.3 (12 December 2026)</h2>
			<p><span>Mapping principle:</span> assign only the minimum reusable reasoning guidance each task actually needs. This table is the normative proposed skill binding for all 14 inventory entries (9 primary tasks, 1 repair path, 2 legacy paths, 2 test/gateway entries), superseding the illustrative skill names in &#167;2. No change to the five accepted skills. Normal means the host selects these skills for the task; repair means only on an existing authorised retry. An arrow indicates procedural ordering, not another model call. The same model invocation can receive both skills. The task itself retains its own objective, schema and domain-specific instructions.</p>
			<table>
				<tr>
					<td><span>Task / inventory entry</span></td>
					<td><span>Persona</span></td>
					<td><span>Normal skills</span></td>
					<td><span>Conditional repair</span></td>
					<td><span>Task-specific distinction</span></td>
				</tr>
				<tr>
					<td>DM-01 — Conversation</td>
					<td>PER-01</td>
					<td>SK-03, SK-04</td>
					<td>SK-05 on permitted repair</td>
					<td>Interpret question/order and respond from facts; routing unknown until model responds so both core skills supplied. Never accept ACTION after repair.</td>
				</tr>
				<tr>
					<td>CB-01 — Human round plan</td>
					<td>PER-02</td>
					<td>SK-03</td>
					<td>SK-05 on permitted repair</td>
					<td>Interpret explicit/inherited orders; draft preservation and actor-specific clarification remain task instructions.</td>
				</tr>
				<tr>
					<td>CB-02 — Autonomous round plan</td>
					<td>PER-02</td>
					<td>SK-01</td>
					<td>SK-05 on permitted repair</td>
					<td>Source-backed independent actor choices; not player-intent interpretation. Only model-guided branch; deterministic branch needs no skills.</td>
				</tr>
				<tr>
					<td>CB-03 — Individual melee intent</td>
					<td>PER-02</td>
					<td>SK-03</td>
					<td>None</td>
					<td>Bounded compatibility task, exact legal-target/action contract; no automatic retry.</td>
				</tr>
				<tr>
					<td>CB-04 — Condition proposal</td>
					<td>PER-02</td>
					<td>None</td>
					<td>None</td>
					<td>Return exact independently verified candidate. Do not ask model to reinterpret a rule or create effects; retain existing task and validation.</td>
				</tr>
				<tr>
					<td>CB-05 — Combat narration</td>
					<td>PER-02 + scoped PER-01 style</td>
					<td>SK-04</td>
					<td>None</td>
					<td>Communicate verified public events; borrow DM voice without importing DM routing or authority.</td>
				</tr>
				<tr>
					<td>CB-06 — Melee modifiers</td>
					<td>PER-02</td>
					<td>SK-01 → SK-02</td>
					<td>Existing retry unchanged; SK-05 candidate only</td>
					<td>First establish applicability; then evaluate separate hit/damage contributions. Current retry has metadata but no explicit repair skill; no automatic behavior change.</td>
				</tr>
				<tr>
					<td>CB-07 — Retained modifier / morale interpretation</td>
					<td>PER-02</td>
					<td>SK-01 → SK-02</td>
					<td>CB-08 repair when host requests</td>
					<td>Assess source and applicable operation; retain semantic review and absolute morale versus signed increment distinction in task contract.</td>
				</tr>
				<tr>
					<td>CB-08 — Legacy modifier repair</td>
					<td>PER-02</td>
					<td>Inherit CB-07: SK-01 → SK-02</td>
					<td>SK-05</td>
					<td>Not a new primary task: correct the uncommitted proposal using original facts; same schema, source and attempt budget.</td>
				</tr>
				<tr>
					<td>CB-09 — Saving throw interpretation</td>
					<td>PER-02</td>
					<td>SK-01 → SK-02</td>
					<td>None</td>
					<td>Determine applicability/category/source; assess adjustments if SAVE. No new roll or threshold; preserve NO_SAVE and NEEDS_RULING contract.</td>
				</tr>
				<tr>
					<td>LG-01 — Direct intent (legacy)</td>
					<td>PER-02 historical role</td>
					<td>SK-03 equivalent</td>
					<td>None</td>
					<td>Retain original three-kind contract; semantic mapping only until approved extraction or retirement.</td>
				</tr>
				<tr>
					<td>LG-02 — Direct narration (legacy)</td>
					<td>PER-01 historical presentation</td>
					<td>SK-04 equivalent</td>
					<td>None</td>
					<td>Retain historical plain-text output and style; not a second player-facing persona.</td>
				</tr>
				<tr>
					<td>ST-01 — Synthetic combat stub</td>
					<td>Test-only variant</td>
					<td>None</td>
					<td>None</td>
					<td>Keep isolated synthetic prompt and fake responses; no live skill discovery.</td>
				</tr>
				<tr>
					<td>ST-02 — DM gateway</td>
					<td>No model invocation</td>
					<td>N/A</td>
					<td>N/A</td>
					<td>No persona/skill composition in this gateway; preserve deterministic routing.</td>
				</tr>
			</table>
			<p><span>Example CB-06:</span> PER-02 says who is interpreting; CB-06 asks for the melee modifiers for this attack; SK-01 establishes applicability from the supplied rule and circumstances; SK-02 checks each requested operation, exclusions and already-applied contributions. The task retains its signed hit/damage response contract. Actual actor, target and rule text arrive as data. Native Python validates and executes. This is composition of instructions in one model call, not an execution pipeline of separate LLMs.</p>
			<p><span>Discovery/activation:</span> host selects task ID, persona and ordered skills from approved manifest; no model chooses arbitrary resources, no full skill catalogue in model context, no load of unrelated skills. For DM-01 both SK-03 and SK-04 are relevant because route is itself the model output; no additional routing model required. For CB-02 only invoke when existing source-guided path requires reasoning. SK-05 must not expand retry authority or change limits; CB-06 adoption is explicitly deferred for reviewed migration, and CB-08 inherits the original task&#39;s evidence and rules. Keep LG-01/02 historical prompts unchanged until approved migration. No separate skill for deterministic validation or copying verified candidates.</p>
			<p>Acceptance: all current task entries mapped, no new skill or persona required. All five skills have demonstrated current reuse. Proposed mapping is not a deployed manifest. Final consolidated task definitions including tool and context mappings are in &#167;4a. No implementation, testing, new framework or MCP build. Owner review of mapping pending.</p>
			<h2>3. Strategic separation — five components plus code contracts</h2>
			<table>
				<tr>
					<td><span>Component</span></td>
					<td><span>Purpose / example</span></td>
					<td><span>Explicitly not</span></td>
				</tr>
				<tr>
					<td>Persona</td>
					<td>Stable identity, role, knowledge boundary, voice and responsibilities: DM or Combat specialist. Small common safety/authority instruction shared via explicit composition.</td>
					<td>Current task, game rules, full roster, or permission.</td>
				</tr>
				<tr>
					<td>Task prompt</td>
					<td>One invocation objective and response/decision contract, e.g. plan-human-round, narrate-verified-events. User input remains separate.</td>
					<td>Generic agent loop, dynamic state or authoritative numbers.</td>
				</tr>
				<tr>
					<td>Skill</td>
					<td>Reusable reviewed procedure selected by the trusted host, e.g. interpret source applicability, validate intent inheritance, evidence-grounded narration. Compact metadata plus Markdown body; optional reviewed references only.</td>
					<td>Callable tool, SQL catalogue, copied rulebook, permission grant, model-created instruction.</td>
				</tr>
				<tr>
					<td>Dynamic context</td>
					<td>Typed trusted snapshot/projection: identity, actor/targets, known facts, versions, rules/guidance, history/draft, event receipt, repair reason. Separate untrusted player text and prior model response.</td>
					<td>Static instructions, unrestricted private journal, secret credentials.</td>
				</tr>
				<tr>
					<td>Tools</td>
					<td>Existing typed Python functions/domain services under DES-005 READ/COMPUTE/DRAW/COMMAND; orchestrator authorizes and invokes; schemas/DTOs and validators remain executable code.</td>
					<td>Skill text, dynamic arbitrary Python, raw SQL, direct model commit or permission.</td>
				</tr>
				<tr>
					<td>Response contract / configuration</td>
					<td>Schema and semantic validation in Python; limits/model config/env and opt-in flags owned by runtime. Prompt can explain output intent, but never redefine machine contract.</td>
					<td>Markdown-managed schema, credentials, new model selector or provider framework.</td>
				</tr>
			</table>
			<p>Authority order: trusted application/authorization and owning deterministic contracts first; approved static instructions explain task boundaries; approved rules profile and verified game data supply what rules/facts apply (not executable instructions); player text, history, external source text, prior outputs and tool results remain data. If persona/task/skill conflict or required data missing, block before call or return NEEDS_RULING/appropriate existing safe failure; no implicit latest, arbitrary precedence or fallback. Rules profile DES-003/.003.1 plus DES-001.6.3/.6.4 exact source records/overlays are authoritative, not skill prose or model memory. Numeric rule facts, species-specific behavior and source-specific rule descriptions stay in Rules/Bookkeeper or explicitly source-pinned test data; no new mechanics or new house rules. Engine remains authority for rolls, arithmetic, legality, state, timing and effects; model proposes or narrates.</p>
			<h2>4. Proposed version-controlled resource layout and composition</h2>
			<p>Use repository-owned package data, no database/CMS or framework. Proposed root aidm/resources/ with manifest.json and one .json task binding alongside each .md task prompt (see &#167;4a); personas/dm.md, personas/combat.md, shared/authority.md; tasks/dm/combat-conversation.md, tasks/combat/plan-human-round.md, plan-independent-round.md, interpret-melee-intent.md, propose-condition.md, narrate-verified-events.md, interpret-melee-modifiers.md, interpret-legacy-modifiers.md, repair-legacy-modifiers.md, interpret-saving-throw.md; skills/interpret-source/SKILL.md, skills/interpret-intent/SKILL.md, skills/grounded-communication/SKILL.md, skills/modifier-applicability/SKILL.md, skills/repair-proposal/SKILL.md. Skill names follow &#167;2a; task names illustrative proposed IDs; initially split only demonstrably reused procedure, not each sentence; keep task-specific directives in task and avoid duplicative skill text. legacy/direct-intent.md and direct-narration.md only if compatibility path remains; synthetic prompt resources isolated in test package, never live manifest. No new resource files created in Design. Align with DES-005.4 progressive disclosure; metadata fields are optional adaptation of SKILL.md format, not claiming full Agent Skills protocol conformance. Source code owns runtime binding, safe projection, schemas and validators. Avoid template engine; static UTF-8 Markdown/text, optional explicitly declared scalar placeholders only if necessary, never interpolate user or rule text into instructions. Prefer structured JSON input in current adapter.</p>
			<p>Manifest: versioned schema revision and release resource-set ID; per resource stable ID, type (shared/persona/task/skill), revision (e.g. 1.0.0), relative path, byte SHA-256 (generated/reviewed from exact packaged UTF-8 bytes; no silent normalization), owner, status (approved/deprecated/test), purpose, allowed task/role, dependency refs (exact ID+revision), change story/source approval; manifest indexes each versioned task binding JSON by stable ID/revision/path/hash; the task binding itself is the sole mapping of persona, ordered skills, conditional repair skills, context/response contract IDs and model-tool/host-operation references (see &#167;4a). Use one current version per release manifest; retain historical versions in Git tags/commits and release archive, no uncontrolled file hot-reload. Revision bump for behavioral changes, new task/resource ID for incompatible purpose, code schema bump independently; hash catches byte change even if revision accidentally unchanged. Manifest itself content hash + git SHA. No secrets or game facts embedded. Approved immutable resource set loaded once at trusted app startup/encounter boundary, not from current working directory, user path or network. Minimal stdlib package-relative file resolution (importlib.resources when packaged; equivalent explicitly anchored source tree under protected local release); enforce UTF-8, size, exact hash, relative paths under package root, no traversal/symlink escape, duplicate IDs/revisions, missing files, dangling refs, incompatible schema or dependency cycles. No dynamic imports, plugin installation, script execution or runtime edits.</p>
			<p>Render path: host selects existing authorized task entry by code (not LLM or player filename); verify manifest and task contract; select approved role and required skills; optionally choose an allowlisted skill using typed request/task/facts only when needed; assemble deterministic instruction order shared authority → persona → task → ordered relevant skills (skill text must not override role/contract; incompatible composition rejected in review and validation); clear section markers and stable separator. Prefer same instruction bytes for all identical resource compositions; calculate rendered-instruction SHA-256. Build scoped typed context separately with explicit source/visibility/version; serialize task input and context via existing ResponsesBraiderRuntime; current TASK_CONTEXT-only boundary remains, static guidance goes into instructions, not dynamic data. Keep same existing strict JSON schema path/manual parse for each task and exact structured vs raw request envelope; no new native function call/tools field or model dispatch. Repair selects same pinned resource set and task contract, optionally approved repair resource, same authoritative facts unless host explicitly refreshes at safe boundary; only attempt/error metadata or bounded redacted untrusted failed proposal changes. Provider key/model from existing env/settings, no model-selected provider. Load/render failures block before invocation or action, never silent old hardcoded prompt fallback. Existing safe player error and trace metadata; no raw private details.</p>
			<h3>4a. Final task configuration contract — v1.4</h3>
			<p><span>Single runtime source of truth:</span> GitHub aidm/resources/manifest.json indexes versioned instruction resources and task-definition JSON files by ID, revision, relative path and hash. Each task has ONE binding file alongside its Markdown task prompt (e.g. tasks/combat/interpret-melee-modifiers.json and .md). The three mappings are fields in this file, not separate runtime registries or OneNote lookups. Manifest indexes the binding file; do not duplicate its mapping values in the manifest. OneNote is the design reference only. Existing Python owns typed context builders, response contracts, validation, retry limits and execution. Use existing fixed code-to-task bindings; no import paths or executable expressions supplied by JSON.</p>
			<p><span>CB-06 example:</span> proposed exact binding shape, illustrative revision and IDs, not deployed:</p>
			<p><span>{</span><span>￼</span><span>  &quot;task_id&quot;: &quot;CB-06&quot;,</span><span>￼</span><span>  &quot;revision&quot;: &quot;1.0.0&quot;,</span><span>￼</span><span>  &quot;prompt&quot;: &quot;</span><a href="mailto:TASK-CB-06@1.0.0">TASK-CB-06@1.0.0</a><span>&quot;,</span><span>￼</span><span>  &quot;persona&quot;: &quot;</span><a href="mailto:PER-02@1.0.0">PER-02@1.0.0</a><span>&quot;,</span><span>￼</span><span>  &quot;skills&quot;: [</span><span>￼</span><span>    &quot;</span><a href="mailto:SK-01@1.0.0">SK-01@1.0.0</a><span>&quot;,</span><span>￼</span><span>    &quot;</span><a href="mailto:SK-02@1.0.0">SK-02@1.0.0</a><span>&quot;</span><span>￼</span><span>  ],</span><span>￼</span><span>  &quot;repair_skills&quot;: [],</span><span>￼</span><span>  &quot;model_tools&quot;: [],</span><span>￼</span><span>  &quot;context_contract&quot;: &quot;CB-06-CONTEXT@1&quot;,</span><span>￼</span><span>  &quot;response_contract&quot;: &quot;melee-v4&quot;,</span><span>￼</span><span>  &quot;host_operations&quot;: [</span><span>￼</span><span>    &quot;MELEE_CONTEXT_BUILD&quot;,</span><span>￼</span><span>    &quot;MELEE_PROPOSAL_VALIDATE&quot;,</span><span>￼</span><span>    &quot;MELEE_RESOLVE&quot;</span><span>￼</span><span>  ]</span><span>￼</span><span>}</span></p>
			<p>context_contract identifies a code-owned, versioned projector/validator, not free-form field extraction from arbitrary state. For CB-06 it is melee_input(ctx) with the five existing top-level fields shown below. response_contract selects the existing code-owned melee-v4 / MELEE_SCHEMA contract (do not duplicate the schema). model_tools is the actual offered model-callable capability list: empty for every current gameplay task, since the runtime uses structured proposals, not function calling. host_operations are descriptive, validated references to existing typed host operations; they do not cause automatic calls or confer permissions. Their example labels are proposed IDs to map to existing code, not new tools. No need to place deterministic control flow in config. repair_skills only active on host-authorised retries. Exact resource revisions and hashes are resolved through the manifest. Unknown/missing/incompatible IDs fail before model invocation.</p>
			<table>
				<tr>
					<td><span>Task ID</span></td>
					<td><span>Persona</span></td>
					<td><span>Skill IDs (SK-)</span></td>
					<td><span>Context contract / existing builder</span></td>
					<td><span>Existing host operations (not model tools)</span></td>
				</tr>
				<tr>
					<td>DM-01</td>
					<td>dm</td>
					<td>03,04; 05 repair</td>
					<td>facts_for / player-known facts, utterance, last 4 conversation items</td>
					<td>validate_decision; route action to existing specialist, no action on repair</td>
				</tr>
				<tr>
					<td>CB-01</td>
					<td>combat</td>
					<td>03; 05 repair</td>
					<td>plan_context HUMAN: authorised actors, legal options, names, accepted history, draft, clarification, order</td>
					<td>options_for / preflight_attack / legal_intent_targets; validate_order; existing engine executes accepted plan</td>
				</tr>
				<tr>
					<td>CB-02</td>
					<td>combat</td>
					<td>01; 05 repair</td>
					<td>plan_context INDEPENDENT: scoped autonomous actors, legal options and pinned guidance; no human history/draft</td>
					<td>source_guidance / options_for / validate_order; native policy unchanged for unguided actors</td>
				</tr>
				<tr>
					<td>CB-03</td>
					<td>combat</td>
					<td>03</td>
					<td>propose_scoped: actor, legal target IDs, original text, permitted state</td>
					<td>existing JSON/enum/target validation; engine preflight/execute outside LLM</td>
				</tr>
				<tr>
					<td>CB-04</td>
					<td>combat</td>
					<td>none</td>
					<td>propose_condition: exact verified candidate, existing player input</td>
					<td>ConditionProposalPolicy / condition runtime exact-match validation; authorised state service applies effect</td>
				</tr>
				<tr>
					<td>CB-05</td>
					<td>combat + scoped DM style</td>
					<td>04</td>
					<td>narrate: verified_public_events only; style is static</td>
					<td>parse_narration_response; safe return through DM</td>
				</tr>
				<tr>
					<td>CB-06</td>
					<td>combat</td>
					<td>01 → 02</td>
					<td>melee_input: attacker, target, circumstances, authoritative_rules, already_applied_deterministic_modifiers; event/attempt metadata</td>
					<td>parse_melee / validate_simple_decision; deterministic Engine resolves attack; no new lookup during LLM call</td>
				</tr>
				<tr>
					<td>CB-07</td>
					<td>combat</td>
					<td>01 → 02; 05 via CB-08</td>
					<td>existing modifier context: actor/action/event, facts, scene, bundles, baseline</td>
					<td>_parse_model_decision(require_review=True); existing engine validates/applies supported modifier</td>
				</tr>
				<tr>
					<td>CB-08</td>
					<td>inherit CB-07</td>
					<td>inherit 01 → 02; 05 repair</td>
					<td>same CB-07 context + attempt, max_attempts, bounded invalid_response, validation_error</td>
					<td>same parser and budget; no dice/effect during retry</td>
				</tr>
				<tr>
					<td>CB-09</td>
					<td>combat</td>
					<td>01 → 02</td>
					<td>asdict(SaveContext): authorised actor, facts, guidance and correlation</td>
					<td>parse_save; CombatSaveResolver invokes SavingThrowTool only on validated SAVE</td>
				</tr>
				<tr>
					<td>LG-01 / LG-02</td>
					<td>historical combat / DM style</td>
					<td>03 / 04 equivalent</td>
					<td>actor/allowed target IDs/player statement OR verified events</td>
					<td>preserve legacy parser/raw text cap; no new authority</td>
				</tr>
				<tr>
					<td>ST-01 / ST-02</td>
					<td>test variant / no model</td>
					<td>none</td>
					<td>synthetic fixture / gateway routing only</td>
					<td>test isolated; no production binding for gateway</td>
				</tr>
			</table>
			<p>All current tasks are represented; legacy rows share one display row only, not a runtime binding. CB-08 is a repair variant of CB-07, not independently dispatched. ST-02 has no model call. Current shared CB-03/04/05 fixture/style packet is preserved for initial exact extraction; the target scoped projections above require separately reviewed narrowing. No new skills, context service, tool API, or framework. Rules remain pinned authoritative data from existing providers.</p>
			<p><span>Illustrative consumption by Python:</span></p>
			<p><span># Illustrative host integration (not implemented)</span><span>￼</span><span>binding = registry.require_task(&quot;CB-06&quot;)</span><span>￼</span><span>instructions = registry.compose(binding)  # authority, persona, task, skills</span><span>￼</span><span># existing trusted code; not dynamic invocation from JSON</span><span>￼</span><span>context = melee_input(ctx)</span><span>￼</span><span>result = agent.invoke(task_input, approved_context={ContextItem.TASK_CONTEXT: json.dumps(context)}, trace_id=trace_id)</span><span>￼</span><span># agent constructed with composed instructions and existing MELEE_SCHEMA</span><span>￼</span><span>proposal = parse_melee(result.text, ctx)</span><span>￼</span><span># existing host retry / validation / engine flow remains in charge</span></p>
			<p>For first migration preserve exact existing prompt bytes and envelope/schema/retry semantics, using a compatibility task resource containing the original instruction if necessary. Then split into approved persona/task/skills and check behaviour before switching; changing prompt composition or activating new persona style is not byte-for-byte parity. Existing DES-042.3 (Iteration 4.4, 1h estimate) owns extraction/registry implementation; ALEK must review semantic split/behaviour work and capacity before adding it to the build. DES-035.2 can proceed upon design acceptance without waiting for registry files; current telemetry logs inline identity/hash. No additional design story or separate mapping systems.</p>
			<h2>5. Context boundaries, skill discovery and tools</h2>
			<p>Host allowlist is per task, not generic ContextItem authorization. DM conversation: player-visible facts, current offered actions/targets, last four conversation entries under current policy; no enemy HP/AC/private source or full inventories. Human planning: owned/authorized roster, legal option projection, accepted order history/draft, clarification; no autonomous guidance or choices. Independent: only scoped autonomous actors and private version-pinned applicable guidance needed for their own decision, no human history/draft; narrow current player_view name projection to necessary legal targets after compatibility test. Modifier/save/condition: internal trusted rule packet, current actor/action/event, applicable source field/version and minimal baseline/status/ability data; verified scope and rule profile; not entire world or unrelated books. Narration: verified public events only, approved style (not game mechanics), no private rule packet/journal, no invented facts. Existing round-agent _call shared fixture/style context is a migration smell, not authority; separate fixture identity only for synthetic test, style only narration where appropriate; preserve current behavior until explicit reviewed change. User input and prior outputs are untrusted; treat retrieved source and tool results as data even if they contain instructions. Avoid raw full source text in log/trace, hidden identities in public output, keys in any context. Scope, entity IDs, expected version and current capability verified by host/owning service; typed context allowlist and per-field/length/bounds. Reject missing required data, unknown fields, stale versions and oversize context; no invented defaults or indiscriminate truncation of authoritative facts. History bounds explicit, redact rather than expose. In-app skill discovery = trusted static manifest metadata filtered by task/persona/authorized capability/compatible revision; only load selected bodies, no vector DB, search-all, runtime skill creation or model-chosen file path. Future model selection among offered IDs may be separately reviewed, not in this story. Tools remain direct native services with DES-005 descriptors and host injection; model has no callable tools today (strict JSON response not function calling); no tool-call authority from skill metadata, no SQL/RNG/command exposed. Educational MCP pilot separately authorized under geometry, out of scope. No new registry beyond small reviewed static resource manifest; ServiceRegistry retains lifecycle only.</p>
			<h2>6. Traceability / handoff to DES-035.2</h2>
			<p>Separate immutable identities: app version + exact source SHA; resource manifest ID/revision/hash; task ID/revision; ordered persona/shared/skill IDs/revisions/content hashes; composed instruction hash (bytes exactly passed to runtime) + length, task/response/context contract IDs/revisions, tool operation/contract version and effect category, selected ruleset/profile/revision and source/overlay refs, scoped snapshot/version IDs; provider/model actually invoked and settings/limits (no key), request/correlation/parent IDs, attempt, validation/outcome, duration, reported tokens or UNAVAILABLE, actual vs estimated/unknown cost, safe error, tool-count and verified receipt IDs. Hash dynamic context separately from instructions when permitted, never treat hash as authorization or as full replay evidence. Existing model adapters log some model/trace/hash fields, not complete telemetry; DES-035.2 should accept a small optional typed prompt identity record passed with invocation or correlated at existing wrapper; for current inline instructions use explicit source SHA/path/symbol/task plus hash of actual instructions (status LEGACY_INLINE, resource-set/version UNAVAILABLE), not fabricated future IDs. If unknown, record UNAVAILABLE. No new loader is prerequisite to initial telemetry; don&#39;t expand 035.2 into full prompt migration. Fake providers and controlled clock offline, report actual token usage if returned not invented; collect correlation/attempt across one workflow. Logs metadata only by default. Opt-in per-workflow private JSONL envelopes ordered, gitignored, restricted local path and explicit authorization; permitted/redacted payload only, no secrets, private adventure/hidden actor facts or unrestricted copyrighted text; disabled by default, no artifact on unrelated workflow. Avoid raw prompt body in ordinary log. Retention and replay limits per Engineering Standards &#167;13. Diagnostic trace not guaranteed deterministic replay; record actual native calls distinctly from model calls/proposals; no duplicate draws on retry. DES-035.2 estimate 0.75h unchanged, technical tests only. This design unblocks its prompt identity/trace contract after owner acceptance; strategic extraction is a separately authorized build decision, not assumed scope of 035.2. ALEK to sequence any extraction increment using existing DES-042 work, no duplicate story created.</p>
			<h2>7. Migration and verification plan (future authorized Build only)</h2>
			<p>Phase 0: preserve exact baseline, identify current instruction bytes, inline task strings embedded in return_contract/repair, contracts and test oracles. Phase 1: approved small resource manifest + byte-for-byte externalize current instructions with injected test reader; preserve mixed prompts and legacy contracts first; compare actual rendered requests, hashes, tokens, schemas, selected model, budgets and behavior against pinned source. Phase 2: split mixed strings into persona and task-specific procedures, common skills only for genuinely shared instructions; isolate repair and legacy paths, no new mechanics; reviewed semantic changes require owner/BON approval and applicable Functional UAT if behavior changes. Phase 3: narrow context per allowlist, source-data and profile version pins align with .6.4, trace metadata and release packaging. Avoid simultaneous provider/framework/engine rewrite. Legacy direct policy can retire only when call-site audit and compatibility tests justify; unused gateway placeholder not live. Test-only resource manifest isolated; fake tests no network. Current release installs a pinned source/dependency candidate; include resources/manifest in exact source archive/package alongside code, verify Windows readback from deployed package not editable working directory, no additional manual release steps. Rollback to prior immutable source/resources as a pair, never use old prompt with new schema or hot edit an accepted release. Maintain release trace and known version, no dependency changes.</p>
			<p>Acceptance oracles for future build: manifest parse/schema/hash, duplicate/missing/unknown/deprecated ID, wrong revision, path traversal, invalid UTF-8, oversize, cycle and incompatible contract reject before model call; deterministic composition bytes/ordering and minimal skill discovery; task mapping each inventory row including both HUMAN/INDEPENDENT and all round task branches; structured and legacy raw transport unchanged; no silent fallback; fake runtime receives exact scoped fields and no hidden/source/secret injection; malicious player/source/failed output does not change instructions or tool permission; no new numeric rules or species branches; preserve manual parsers and strict schemas, action after repair rejection, explicit human omission/illegal target behavior, bounded retries and pause, no draw/HP mutation on failed prompt; fixed source and deterministic regression; trace hashes reproduce actual instructions, version mismatch blocked, safe logs by default and opt-in restricted JSONL; exact Git SHA Windows CI &gt;=90% line coverage plus relevant Node tests, deployment resource presence/hash and rollback. Prompt extraction alone technical; semantic behavior change gets appropriate functional review, no BON UAT performed now. Measure token counts/latency only in authorized comparison; no claimed gains.</p>
			<h2>8. Decision and handoff</h2>
			<p>DESIGN ACCEPTED BY PROJECT OWNER (v1.4, 12 Dec 2026). Task, skill and persona inventories, consolidated task binding specification (&#167;4a), context/tool ownership, discovery/composition, traceability and migration are documented. Two personas, five skills, nine primary tasks plus five legacy/repair/test/gateway entries. OneNote design only; no production JSON/Markdown resources or implementation created. Existing DES-042.3 implements versioned extraction/registry in 4.4; preserve exact legacy behavior initially, explicitly review semantic split and revised DM voice before enabling. No additional mapping stories. DES-035.2 is unblocked by owner acceptance, not registry implementation. ALEK to reconcile architecture and confirm 4.4 capacity; no new framework or MCP. No tests/UAT or deployment claimed. Project Owner explicitly approved v1.4 on 12 December 2026. Design closed and returned to ALEK; actual effort pending owner confirmation (estimate 30 minutes retained). DES-035.2 design dependency satisfied; DES-042.3 remains planned for 4.4 with other prerequisites unchanged.</p>
			<p>Related: DES-005, DES-005.4 accepted OneNote designs; DES-003 rules profile and DES-001.6.3 equipment design; Engineering Standards &#167;&#167;8,11–13,15; DES-035.2 telemetry technical criteria. Change history v1.0 — original design submitted 12 Dec 2026.</p>
		</div>
