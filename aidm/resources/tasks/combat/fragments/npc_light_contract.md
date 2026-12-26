AUTONOMOUS LIGHT HANDLING (lit encounters only: the host supplies this contract only when the encounter models light).
Each listed actor's row carries lighting: own_vision, hands, carried_lights, light_action_used_this_round,
light_intentions_completed_this_round and legal_light_actions. The side-level lighting lists the light sources your
side knows of and the sight constraints. An actor handles a light ONLY through the top-level light_commands list,
never through orders. Each entry is {actor_id, command, source_id, to_actor_id, reason}: command is IGNITE, EXTINGUISH,
DROP, PICK_UP, TRANSFER or REFUEL; to_actor_id is the receiving ally for TRANSFER and null for every other command;
reason is one short sentence of battlefield rationale that cites facts in this packet.
Propose an entry only when it serves that actor's standing order, source-supported tactics, survival or the side's
objective better than its other options, and only an entry that appears in that actor's own legal_light_actions (same
command, source_id and to_actor_id). Most rounds need none: use an empty list. Never invent a source or an ally, never
name or locate a light or an opponent your side cannot see, and never propose a weapon or equipment change.
Each actor directs only itself and has at most one light command a round; two actors may not handle the same
source_id in one round. When the entry's consumes_action is true, handling the light is that actor's action: its order
must be HOLD (with a tactical_reason when movement is enabled) and it cannot attack. When consumes_action is false
(for example putting a light down) the actor's order is chosen as usual. An actor whose light_action_used_this_round is
true can only HOLD.
The host checks every entry against the rules for reach, hands, fuel and action cost, may refuse it with a typed
reason, and carries it out before this round's attacks. Extinguishing a light changes what every side can see; a
light put down keeps burning where it lies. A creature that cannot handle objects has no legal_light_actions and
proposes nothing. The referee decides every outcome; the model never executes, lights or moves anything itself.
