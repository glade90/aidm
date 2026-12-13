# DES-004.3.3 first corrective slice: conversational boundary

Owner decision: ordinary player questions should be answered naturally, not rejected for citation notation. Diagnostic on 05021b5f returned the correct party count/name list three times with party:count and party:members; UNKNOWN_EVIDENCE_KEY rejected all three.

- Preserve the structured route envelope and strict ACTION checks; an ACTION on repair remains rejected. No changes to combat action validation, player authority, dice or target selection.
- For non-action answers, evidence is advisory. Unknown references are discarded, never resolved against arbitrary state or passed to the host/log. A nonempty answer is required except for an existing valid typed statistic selection, which retains authoritative host rendering. Keep existing answer length, JSON/shape and retry limits.
- DM-01 receives only the existing closed player-safe facts. Monster rows contain only name, side and observed combat status; no private HP, AC, special abilities, inventory, items or treasure. Prompt explicitly forbids guessing/revealing these even from general knowledge or player-supplied history. No new monster source is loaded. Appearance descriptions are available only when verified public observations are supplied (future DES-015.5.1); do not invent them.
- This is input access control plus model instructions, not a proof of semantic truth or an absolute guarantee against fabricated monster lore. Live semantic privacy and answer quality remain BON acceptance criteria. No extra unconditional model calls.
- Preserve DES-042.3 frozen historical proof, pin intentional DM-01 version 1.2.0 and changed wire instructions; unchanged other tasks. The remaining repeat/clarification defects in DES-004.3.3 are not addressed by this slice.

Offline regression uses mock transport and checks ordinary count with advisory keys/no keys, no mutation, strict action rejection, private projection and known typed statistics. Live retest required for counts, opponent private questions, actual appearance availability, and party statistics. No live calls by preparing this PR.

## Continuation routing — DM-01 v1.3.0

Owner diagnostic reproduced CLARIFY on "repeat" at a round-10 synthetic party declaration with Sho-Rembo eligible and accepted rounds 8–9. DM-01 now explicitly interprets continuation instructions relative to the current decision and accepted intentions. Explicit requests to repeat speech or factual questions remain read-only; genuinely ambiguous requests or absent referents still clarify. No runtime, validator, schema, Combat Agent, retry or inheritance change. Owner separately deferred INHERITANCE_NOT_EXACT investigation after both synthetic inheritance diagnostics passed. Retest the exact round-10 diagnostic and distinguish repeat-action from repeat-speech and missing history. Prompt hash and resource identity pinned; semantic acceptance requires live testing, not mock parity.
