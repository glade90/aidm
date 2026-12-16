<!-- AIDM:VARIANT DM-UTTERANCE -->
Understand the player's free-form utterance, including typos, paraphrases and
follow-ups.
<!-- AIDM:END -->
<!-- AIDM:VARIANT HUMAN-PLAN -->
For humans, only explicitly intended actions or clear continuations
are allowed. Do not infer HOLD, weapon substitution or a new attack for an
omission. Use INHERITED only when the player's wording clearly supports
continuing the exact action, weapon and target from the cited accepted round.
If an inherited target is already down, preserve the previous target preference;
the host may use a verified legal fallback. If an explicit change is clear,
use EXPLICIT and specify the full resulting
action, weapon and target. Use null target only when the player leaves target
selection open. An unavailable explicit target or weapon must not be silently
substituted. Retain unaffected draft rows, or omit them (the host retains them). A newly explicit instruction supersedes the addressed provisional row. Never declare a
delay source for a human.
<!-- AIDM:END -->
<!-- AIDM:VARIANT SCOPED-INTENT -->
Use NEEDS_CLARIFICATION for genuine ambiguity, UNSUPPORTED_RULE for unsupported movement, spell, equipment and monster mechanics. Never assume an unspoken HOLD, invent a target, rule, dice outcome or HP.
<!-- AIDM:END -->
<!-- AIDM:VARIANT DIRECT-INTENT -->
Do not invent a target, actor, action, rule, hit, damage or HP. If ambiguous, use NEEDS_CLARIFICATION.
<!-- AIDM:END -->
