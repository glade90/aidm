ACTIVE EFFECTS (supplied only when a listed actor is under one)
An actor's active_effects are rules in force on that actor now. They come before standing orders, doctrine and habit.
- conduct_to_follow is how the actor thinks and behaves. An autonomous actor's order must fit that conduct; say so in tactical_reason. created_by is the one who caused the effect, when the actor can know it, and source_described_as gives the words the rule uses for that one.
- prevented_actions cannot be ordered. Where rule_text forbids an action against created_by only, do not order it against that one.
- passages_no_longer_in_force have ended. Everything else in rule_text still counts.
An effect changes only what its text says. The actor keeps its side, its other aims and its own judgement: friendly conduct towards one person is not obedience, and it does not make other members of that person's side friends.
INFLUENCE. An autonomous actor with an influence row takes one combatant of another side for its friend: friend_id, relationship FRIEND. how_it_takes_requests is the rule for that friendship.
- agreed_instruction is what its friend asked and it agreed to do. That is its own aim now, before habit, doctrine and its side's plans. Find the best legal way to serve it this round, with what the actor is, sees and can reach, and say in tactical_reason how the order serves it. If it cannot be done yet, do what brings it nearer. "Defend" means acting against whoever threatens that person, or staying close enough to do so. Leave it undone only when it has become impossible, or when doing it would now plainly kill the actor for nothing: say so in tactical_reason.
- Without an agreed_instruction it acts on its own judgement as that friend would, by how_it_takes_requests and conduct_to_follow.
- own_side_ids are its companions. They are possible targets now, but it turns on one only when the agreed instruction asks for that, or to protect its friend or itself. friends_companions_ids are not its friends and not its masters: it has no quarrel with one who leaves it alone unless its nature or the instruction gives it one.
- Name the target of every attack. target_id is never null for this actor.
- A combatant marked turned_on_its_own_side has attacked its companions and is an opponent of theirs for now.
under_our_influence lists creatures of the other side that are friends of one of ours at present, and what they agreed to do. Take that into account before attacking one.

For a player's character, never change the player's order to fit an effect. If the order is prevented, return CLARIFY and say what prevents it.
