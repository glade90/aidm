# DES-041.5 — DB-owned character sex and deterministic event pronouns

Functional Build, Iteration 4.6. Owner's 13 December clarification and Airtable
DES-041.5 are authoritative; no LLM/narrative/voice/skill work in this story.

## Implementation

* Existing `characters.Character.Sex NVARCHAR(20) NULL` is read via the
  existing fixed parameterised read-only catalogue allowlist. Resolve the
  authored character natural key and exact active version once at the reviewed
  party bootstrap. No query during a fight or event projection.
* A typed optional CharacterSex and versioned sex_source_ref are attached to
  the immutable Combatant. Recognised Female and Male map generically to
  she/her and he/his; NULL, missing or other values retain existing neutral
  actor-name wording. Invalid/ambiguous data fails closed. No inference from
  name or species. No character-specific runtime branches.
* The committed attack event carries a display-only context (including
  subject and possessive forms) captured at resolution. The public event
  projection uses it for deterministic text, including simultaneous and
  missile attacks. Original public_message and existing LLM input projections
  remain unchanged; no new LLM calls or changes to mechanics, rolls, targets,
  event identity, cue or emoji mappings. Unknown/nonparty identities remain
  neutral; no verified observable opponent-sex source is implemented here.
* DES-041.4 owns event-time weapon labels in deterministic list text and can
  reuse the frozen possessive form. This story does not add weapon labels to
  melee or modify the existing missile weapon identifier.

## Local readback and acceptance

Actual PEQUOD data is not available to GitHub CI. Do not claim a live readback
from repository seeds (Sho's insert specifies Female). From the exact
candidate checkout on PEQUOD, normal non-elevated integrated authentication:

    python scripts/verify_character_sex.py

The script reads the active character rows and verifies the five approved B1
fixtures' Combatant identity mapping, no changes to SQL or live sessions.
It returns BLOCKED if Alho or Sho-Rembo are missing or not Female, with the
observed character/version/value. Review the exact actual schema/rows first;
any necessary narrow data correction is a separate owner-approved, backed-up,
version-preserving SQL procedure, with isolated proof and live readback.
No speculative UPDATE or seed rewrite is included. Do not change historical
character versions or FK pins merely to satisfy a test.

BON independent functional UAT: verify real readback, hit/miss text for both
characters (she/her where applicable), generic other/unknown neutral cases,
no unexpected creature pronouns or private facts; compare actual cue/roll
and event identity against journal. MISS remains 💨. Check deterministic
list and journal, distinct from LLM narrative. Verify no new provider
requests or mechanics changes. Re-run affected regression if main changes.
No release/merge until independent acceptance and ALEK review.
