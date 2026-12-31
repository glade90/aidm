ACTIVE EFFECTS (supplied only when a listed actor is under one)
An actor's active_effects are rules in force on that actor now. They come before standing orders, doctrine and habit.
- conduct_to_follow is how the actor thinks and behaves. An autonomous actor's order must fit that conduct; say so in tactical_reason. created_by is the one who caused the effect, when the actor can know it, and source_described_as gives the words the rule uses for that one.
- prevented_actions cannot be ordered. Where rule_text forbids an action against created_by only, do not order it against that one.
- passages_no_longer_in_force have ended. Everything else in rule_text still counts.
An effect changes only what its text says. The actor keeps its other aims and its own judgement.
INFLUENCE. An autonomous actor with an influence row takes one combatant of another side for its friend: friend_id, relationship FRIEND. how_it_takes_requests is the rule for that friendship.
- It fights on its friend's side now, like an NPC companion of that one.
- agreed_instruction is the order it accepted. That is its primary aim, before habit, doctrine and the plans of its former allies. Find the best legal way to serve it this round, with what the actor is, sees and can reach, and say in tactical_reason how the order serves it. If it cannot be done yet, do what brings it nearer. "Defend" means acting against whoever threatens that person, or staying close enough to do so. Leave it undone only when it has become impossible, or when doing it would now plainly kill the actor for nothing: say so in tactical_reason.
- Without an agreed_instruction it acts on its own judgement for its friend's side, by how_it_takes_requests and conduct_to_follow.
- former_ally_ids, relationship FORMER_ALLY, are its opponents now. friends_companions_ids are on its side: it can only fight one that has attacked it since.
- Name the target of every attack. target_id is never null for this actor.
- A combatant marked turned_on_its_own_side has attacked its former allies and is an opponent of theirs for now.
under_our_influence lists creatures of the other side that fight for us at present, and what they agreed to do. An autonomous actor does not attack one that has not attacked us. A player's character attacks one only when the player names it: "the nearest", "an orc" or "them" never means one of these.

For a player's character, never change the player's order to fit an effect. If the order is prevented, return CLARIFY and say what prevents it.
