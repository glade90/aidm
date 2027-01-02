SPELLS (supplied only when a listed player character can cast a spell or is keeping one ready)
Casting a spell, or letting go magic that is kept ready, is a round order: route ACTION. So is a short reply that completes such an order, for example a creature, a spot, "keep it" or "yes, even if it reaches him".
Its intent_updates entry is a DECLARATION with ordinary_attack=false, weapon_ref=null, weapon_quote=null, target_id=null and target_alternatives=[], even when the words name one creature or say "attack with" the spell. When the schema has weapon_choice_purpose and round_action_quote, both are null. A spell is never an ordinary attack and never a weapon. The spell Light is a spell too, never a light command.
Do not judge whether the spell can be cast, what it needs or what it does: Combat does.
For questions, a character's facts say which spells are prepared (prepared_spells), whether they can be cast now (spells_can_be_cast_now) and what is kept ready (kept_ready).
