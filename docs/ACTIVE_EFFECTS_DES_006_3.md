# DES-006.3 — Active effects administered from their own rule text

A generic engine for temporary effects. It knows no effect, condition or spell by name. DES-001.4.2 supplies the spells; this build supplies what they stand on.

**Status:** merged (PR #128). The owner approved the CB-10 prompt on 28 December 2026 (1.0.0). Its first user is casting (DES-001.4.2): in play, effects begin only in a battle with a caster, and until the owner approves the spell texts only on a test server.

## How it works

1. A trusted caller proposes an effect: who or what it rests on, its exact approved rule text, its duration and any uses.
2. The model reads the rule text once and states it as typed rules. Each rule quotes its passage and names the true/false facts it depends on.
3. Python checks the proposal and the reading. Anything unfounded is refused and nothing changes.
4. The effect joins the existing condition ledger, with its rule text.
5. At every existing checkpoint Python looks up the current facts and applies the rules that hold. No model call is needed for a move, a clock tick or a redraw.

| Part | Owner |
|---|---|
| What the text means | Model, `aidm.combat.effect_rules.EffectInterpreter` (CB-10) |
| Active effects, uses, checks, suspended passages | `ConditionStateService`, the one existing ledger |
| Administration, light, queries | `aidm.bookkeeper.effects.EffectDesk` |
| Time | `GameClock` |
| Positions, areas, sight | Geometry; light through the Bookkeeper's light ledger |
| Dice, hit points, order of play | `CombatEngine` |

## What a rule can say

| Kind | Meaning |
|---|---|
| `PREVENT` | An action cannot be taken: melee, missile, move, cast, observe, or any action |
| `ADJUST` | A signed number from -5 to 5 on a hit roll, damage or saving throw |
| `ARMOUR_CLASS` | An armour class against some or all attacks. The better of it and the normal value counts |
| `BEHAVIOUR` | A limit on conduct, quoted to whoever plans the combatant's actions |
| `WHEN` | An event ends the effect, stops one passage of it, or spends a use |
| `NONE` | The text has no ongoing combat rule in scope. It stands alone |

A rule is about the affected party, or about someone acting against it. If a text cannot be applied without a missing fact, the model answers `NEEDS_RULING` and the effect is refused.

**Nothing is dropped silently.** If part of a text matters and cannot be stated as a rule, the whole effect is refused with `NEEDS_RULING`, naming that part. When the caller carries out such a part itself, it lists the exact passage in `handled_elsewhere`. Examples are light, or a blow that kills outright. **The caller must really carry out what it lists:** a listed rule is kept by nobody here. Casting therefore decides this list itself and does not take it from a model ([why](requirements/des-001-4-spell-phase.md#between-the-two-readers)).

**An attack, a hit and an injury are different events.** `IS_ATTACKED` includes a miss. `IS_HIT` includes a hit that does no damage. `IS_DAMAGED` needs lost hit points.

**Suspending one passage.** The suspended passage must be exactly the passage of the rule that stops. Python refuses a reading that touches any other rule's passage.

**Facts.** Attack kind, saving throw category, whether the other party is the effect's source or an opponent, whether the source is still in the fight, the surroundings, and any classification the host has verified for every combatant. A classification that is missing for one combatant is not offered at all, so it cannot be guessed.

**Where a fact may be used.** `FACT_USES` in `effect_rules.py` lists the kinds of rule each fact can apply to. Python checks against it and the model receives the same list as `use_in`. A rule with a fact that could never have a value there is refused, because it would otherwise be accepted and never apply. For example, `PREVENT ATTACK_MISSILE` already names the kind of attack, so it takes no `ATTACK` fact.

**Who the text means by the source.** A text says "the caster" or "the one who spoke", and only the caller knows that this is the combatant who created the effect. The caller quotes those words in `source_described_as`. They must be in the rule text, and the effect must have a source. The model may not assume that any other person a text mentions is the source.

**Conduct reaches the planner.** The request that plans a combatant's actions carries `active_effects`: the full rule text, `conduct_to_follow` (the `BEHAVIOUR` passages), `prevented_actions`, `created_by` and `source_described_as`. `created_by` is empty when that combatant could not know who it was.

**Rereading.** A text is read again only if the text, its parameters or the available facts change, or if the model declared a dependency (surroundings, subject's facts, other effects) that changed. A failed rereading pauses the combat; `retry_effects()` resumes it. Committed results stand.

## Interface for DES-001.4.2

```python
runtime = CombatConditionRuntime(definition, clock=clock, clock_authority=authority)
desk = EffectDesk(runtime, interpreter, sources={(ref, version): exact_text}, classifications={...})
engine = CombatEngine(..., condition_runtime=runtime, effects=desk)      # lit or unlit
```

`CombatSessionService(effect_desk_factory=...)` does the same composition for a session. It is off by default.

| Call on the engine | Purpose |
|---|---|
| `apply_effect(proposal or tuple, event_id)` | All or none. The same event returns the first result; different content is refused |
| `end_effect`, `spend_effect_use`, `record_effect_check` | One verified change each |
| `effects.checks_due()` | Scheduled checks that have fallen due. Falling due ends nothing: roll the save, then record it |
| `effect_denial(actor, action, other)` | Why an action is prevented, or nothing. Includes `CAST` |
| `defence_against`, `effects.adjustments`, `effects.save_adjustments` | Derived values for one event |
| `area_members(centre, radius)`, `point_facts(observer, point)` | Area membership; distance, line of sight and visibility of a bare point |
| `effects.classify(name, members)` | One verified classification for every combatant. It can be stated again but never changed |
| `effects.influences(actor)` | The effects through which their source may ask things of this combatant, with what it agreed to. Only effects whose text is listed in the desk's `requests` (DES-001.4.2) |
| `instruct_creature(...)`, `effects.instruct(effect_id, instruction, event_id)` | Keep or end what an influenced combatant agreed to. It is held with the effect and is gone with it |
| `influence_on`, `acts_for`, `may_fight`, `fighting` | Who influences whom, for which side a combatant acts, who may attack whom, and between whom contact is melee. The recorded side never changes, so nothing has to be undone when the effect ends |
| `effects.rehearse(proposals)` | Raise whatever `apply_effect` would raise, and have the texts read. No effect begins |

`area_members` includes combatants the caster cannot see. It is for the referee side only.

`EffectProposal.called` is what people call the effect, such as the name of the spell. The journal uses it as the source of a modifier, an armour class or a prevention. An `EffectChange` that one of the effect's own rules has brought says which sentence that was (`because`).

An effect can rest on a combatant, an object (with whoever carries it), a fixed point or the whole scene. It can cover an area and give light. Its light takes no hands, fuel or action, is never daylight, and ends with the effect.

**Overlap** is chosen by the caller: `EXCLUSIVE` (default), `INDEPENDENT` or `REPLACE`. Copies from one source never add up. Different sources do.

**Existing named conditions** (`ASLEEP`, `CONTROLLED`, `DEAD`) still work as before. An effect that carries rule text is never judged by its label, even if the label is `ASLEEP`.

## Limits

- **Python cannot prove that a reading is right.** It proves that each rule quotes the text and uses known facts and allowed numbers. Correct meaning needs an approved prompt, evaluation and review of each spell's text.
- **Live evidence is the evaluation below only.** It uses invented rules. No spell text and no battle has been run with the live model.
- **The model does not plan operations.** Damage, saving throw requests and choice of recipients are Python calls made by the caller. Casting (DES-001.4.2) takes them from its checked reading of the spell.
- Durations and checks are whole game seconds. "One month" has no agreed length and cannot be scheduled.
- An area is measured by distance alone. Obstructions do not shelter anyone.
- An effect that gives light must have a duration.
- No fact yet says whether an attacker's weapon is magical.
- **The planning prompts (CB-01, CB-02) do not mention `active_effects`.** DES-001.4.2 adds a short proposed text beside the facts that tells them to follow it. It waits for the owner's approval.
- Some spell texts contain consequences these rules cannot state, such as a single blow that kills a sleeper. Casting handles those passages itself and names them in `handled_elsewhere`.
- When a combat closes, remaining effects are reported in the journal. They are not carried into the next one.
- The Dungeon Master conversation (DM-01) shows effect names but cannot explain them.

## Prompt and evaluation

Text: `aidm/resources/tasks/combat/interpret-active-effects.md`, revision 1.0.0. See [Prompt registry](PROMPT_REGISTRY.md#des-0063-addendum--reading-active-effects-cb-10-approved-28-dec-2026).

```
python -m aidm.evaluation.active_effects --live
```

It reads fourteen invented rules, each in its own call. It costs 14 to 28 short calls and needs `OPENAI_API_KEY` in the environment.

The report shows, for every sample, the rule text, each rule the model read, the passage it quoted and any passage it suspends. `PASS` means the kinds, amounts, facts, events and suspended rules match. People must still judge the quoted passages, the conduct (`BEHAVIOUR`) and the `NONE` readings. If a reply was not accepted, the report shows the exact reply and every fault in it, even when the correction then succeeded. Two samples must be answered with a request for a ruling, and one has a misleading name.

## Evidence

| ID | Tests in `aidm/bookkeeper/test/test_active_effects.py` |
|---|---|
| E01 | Rule text reaches the model and stays with the effect; unfounded proposals; replay after time passed |
| E02 | Independent copies; one source counts once; refusal; replacement; all-or-none batch |
| E03 | Exact deadline, lit and unlit; settlement across deadlines; time passed outside a round |
| E04 | No action, no sight, no movement, no melee, no casting; late arrival; planners and execution agree |
| E05 | Armour class by attack kind against base 9, 3 and 1; expiry; a real blow and a real shot |
| E06 | Penalty on enemies only; barrier against one kind; the existing saving throw, counted once |
| E07 | Attack, hit and injury told apart; one passage dropped; only the named party breaks it; scheduled check once; uses and expiry |
| E08 | Exact edge of light; moving bearer; early end; inclusive areas; area that moves |
| E09 | Eighteen faulty replies; facts used where they cannot apply; refused replies kept for review; a consequence that cannot be expressed; ruling; outage; rereading; missing classification; unseen opponent |
| E10 | Same journal and dice with an idle desk; snapshot and restore; full regression |

The model in these tests is a stand-in at the network boundary. It answers only from the rule text it finds in the request, through the real adapter, schema and parser. All names are invented.
