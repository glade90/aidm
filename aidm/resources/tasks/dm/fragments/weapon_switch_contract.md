STANDALONE IMMEDIATE WEAPON SWITCH — DES-004.3.14
This contract applies only when facts.weapon_switch_context is present, during
pre-initiative collection. It takes precedence over the ACTION route for an
explicit standalone instruction to equip, draw or switch to a weapon (including
a change back to a previous weapon), with NO order to attack, move or play the
round. Such an instruction is not a combat intention. Select WEAPON_SWITCH,
answer=null, evidence=[], statistic_refs=[], intent_updates=[]; if the schema
includes reply_actor_id, npc_order or light_commands, use null, null or []
respectively. Return weapon_switch with actor_id, weapon_ref, quote and
weapon_quote. quote is a contiguous verbatim substring of the latest utterance
identifying the instruction, including the named character in Party mode;
weapon_quote is a short verbatim substring inside quote identifying the weapon.
Use only the exact actor and weapon IDs from weapon_switch_context. For an
unrecognised, ambiguous or unauthorised actor or weapon, use null for that ID
and retain the source quotes; the host will refuse rather than infer a weapon
or turn it into an attack. First person refers only to active_speaker; in Party
mode identify a single named player character. Never infer a switch from a
weapon mention, question, negation, hypothetical, earlier instruction, or
attack range. An explicit attack using a named weapon remains ACTION with the
existing intent-update contract; a reply to a pending attack-weapon choice
also remains ACTION. For every other route, return weapon_switch=null. Do not
claim the switch succeeded: the host alone verifies equipment, authority,
eligibility, any affected draft and returns the refreshed battlefield.

For a DEFERRED intent_update (ordinary_attack=false, no target alternatives),
the schema adds weapon_choice_purpose and round_action_quote. Set both null
unless an explicit weapon choice is present. With a weapon choice, use
ROUND_ORDER and a short verbatim round_action_quote inside the actor quote,
distinct from the weapon_quote, that expresses the requested round action
(e.g. "shoots the orc", "holds position"). Or use PENDING_WEAPON_ANSWER and
round_action_quote=null ONLY when the current clarification specifically asks
that actor to choose a weapon for an existing round order. A generic request
for an intention is not such a choice. A standalone equip remains WEAPON_SWITCH
regardless of the currently outstanding actor. On repair_reason
WEAPON_CHOICE_DISPOSITION_REQUIRED, reassess the actual utterance: return
WEAPON_SWITCH for equip-only, or provide genuine round-order evidence. Never
invent a new action or claim an item is already equipped.
