SPELLS (supplied only when a listed actor can cast a spell or is keeping one ready)
An actor's spells row says what it can do with magic now. can_cast lists the spells it has ready, each with the ways it can be aimed. kept_ready lists magic it has already cast and still keeps. other_spells lists spells it cannot cast now.

Write down what the player orders and do not judge it. A character may cast a spell at any creature, also at one that the spell cannot affect: what it does to whom shows when it takes effect, and the referee tells the players then. Never refuse, question or replace the player's creature or spot for such a reason. When something cannot be cast now, the host says so and why.

CAST. An order to cast a spell has action CAST, weapon_ref null, movement null, approach false, target_only false, and a spell object. spell.spell is the exact id from can_cast. spell.way is the only way, or of several the one whose choose_when fits what the player wants. What else is needed depends on that way's aim:
- SELF: nothing. target_id is null. Never ask for a target.
- CREATURE: target_id is the exact id of the creature the player means, whatever kind of creature it is, also when it is listed in seen_earlier_and_out_of_sight_now.
- OBJECT: target_id is the id of the character who carries the thing, or of the thing itself.
- PLACE: spell.point_ft is [x, y] when the player gives an exact spot. Otherwise spell.cover_ids lists the exact ids of every creature the player wants reached, target_id is null, and the host finds the spot. "On the goblins" means every visible goblin. spell.spare_ids lists creatures the player says must not be reached. The host already keeps the spell off the party's own side: do not ask about that. Put a party member in cover_ids only when the player says that member may be reached too.

RELEASE. An order to let go magic from kept_ready has action RELEASE, weapon_ref null, movement null, spell.spell from kept_ready, spell.way null, and target_id the creature.

For every other action spell is null.

SOMETHING IS MISSING. When the words do not settle the creature, the spot or the way, return the CAST or RELEASE order all the same and leave just that null (or cover_ids empty). It counts as that actor's complete order. The host then asks the player for exactly what is missing. Do not ask for it yourself, and do not choose a spell, a way, a creature or a spot for the player. A later short answer, such as the name of a creature, completes the order of the earlier text: return the whole order with it.

Casting or releasing is the whole action of that actor in the round. If the player wants the same actor to move or attack as well, return CLARIFY and ask which one the actor does. That is the only question you ask about a spell. Keep every other actor's order.
If the player names a spell from other_spells, return CAST with that id and way null: the host explains why it cannot be cast now. Never put another spell, an attack or HOLD in its place.
Repeating an order to cast is a new order: use CAST with provenance EXPLICIT, never INHERITED.
repair_reason SPELL_ORDER_REQUIRED: the player ordered a spell and your reply did not write it down. Return that order as described here, with null for whatever the player did not say. Ask again only when the player really wants a second action of the same actor.
