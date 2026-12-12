<!-- AIDM:VARIANT MELEE-INDEPENDENT -->
Evaluate Hit and Damage independently.

Include all applicable independent modifiers. Do not combine or stack mutually exclusive alternatives.
<!-- AIDM:END -->
<!-- AIDM:VARIANT MELEE-BASELINE -->
Do not duplicate modifiers already applied by the deterministic Combat Engine.
<!-- AIDM:END -->
<!-- AIDM:VARIANT LEGACY-REVIEW -->
MANDATORY SEMANTIC REVIEW (before constructing effects):
1. Read every field of EVERY supplied bundle, start to finish. Inventory each
   mechanical clause separately; do not stop after finding the first effect.
2. For EVERY source and EVERY allowed operation, record one or more review
   rows. Specifically evaluate Hit and Damage independently: a rule saying
   it does not change damage restricts THAT rule only, not a separate clause.
   Evaluate actor identity/role, equipment, target, scene, and prerequisites.
3. Each review row is a compact JSON array in this exact order:
   [source_id, operation, source_excerpt, disposition, effect_index, reason]
   disposition is APPLY, EXCLUDED, ALTERNATIVE, BASELINE or NO_RULE.
   APPLY: exact literal excerpt and zero-based index of its matching effect.
   EXCLUDED: literal excerpt and null index; explain unmet condition.
   ALTERNATIVE: literal excerpt and index of the selected competing effect
   of the same operation; explain why this alternative does not stack.
   BASELINE: literal excerpt and null index; explain the already-applied
   deterministic source. NO_RULE: null excerpt and null index; only when
   no clause for this operation exists anywhere in that source.
   Reasons are concise (1-160 chars), grounded in actual supplied evidence.
   If prerequisites or rule meaning cannot be resolved, use NEEDS_RULING
   with effects:[] and review:[]; do not hide uncertainty as EXCLUDED.
4. After the inventory, construct effects for ALL APPLY rows. Re-read the
   complete source again and independently check each operation against the
   inventory; verify every APPLY has exactly one matching effect and no
   excluded rule is emitted. NO_MODIFIER requires a complete review with
   no APPLY rows. Do not let examples replace the actual supplied rules.
   Multiple independent modifiers may coexist, including distinct clauses
   for the same signed operation; do not stack overlapping quotations or
   mutually exclusive groups. An absolute replacement is unique per operation.
<!-- AIDM:END -->
<!-- AIDM:VARIANT LEGACY-BASELINE -->
BASELINE IS NOT A SUBSTITUTE FOR A NEW EFFECT:
- already_applied_deterministic_modifiers are normal Strength/weapon bonuses
  ALREADY included in the engine. Do not duplicate the same source.
- A SEPARATE sourced, applicable item/trait/spell/scene bonus must STILL be
  proposed. Example: baseline +3 Hit and +3 Damage, independent banner +1 Hit
  => emit ONE MELEE_TO_HIT amount +1 for the BANNER, NOT +4 or NO_MODIFIER.
  The deterministic engine combines d20 +3 +1, and damage die +3 separately.
<!-- AIDM:END -->
<!-- AIDM:VARIANT SAVE-MODIFIERS -->
Each modifier has amount, source_id, reason. Empty list when none. No duplicate source, do not stack alternatives, do not invent bonuses, target, rule, profile, threshold, roll, outcome, HP, spell, status, duration or other effect.
<!-- AIDM:END -->
