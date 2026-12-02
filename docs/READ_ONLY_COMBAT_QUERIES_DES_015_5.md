# DES-015.5 Read-only conversational queries during combat

DM classifies bounded status, party HP, visible opponent count/list and own
known selected weapon questions before forwarding any combat action. Existing
browser ACTION envelope and pending-decision labels are unchanged. QUERY is
an internal DM-to-combat operation kind, not a public endpoint or client-
supplied intent. Unknown interrogatives and compound questions fail closed
without submitting an action. This is a narrow deterministic information
router, not a general natural-language combat parser or new LLM.

CombatSessionService validates session/encounter and existing pending actor,
token and version before calling the scoped read projection. No next_decision,
engine.submit, dice, action ledger, clock, HP, condition mutation or narration.
Party HP is visible; opponent HP, AC, gear, hidden actors and traits remain
private. Zero HP alone means down/out of the fight, not confirmed death.
The current engine's selected weapon reference (explicit wielded weapon, or
legacy first-equipped fallback) is exposed only for party members if the rule
provider, shield legality and selected damage die agree. Unknown facts remain
unknown. No inventory/weapon switching added.
Return the same pending prompt via the existing typed gateway; VIEW_LOG and
normal actions remain unchanged. DES-004.3 owns future party-declaration
prompt changes; no competing UI logic.

Developer regression and independent BON live UAT required. Live model
mode uses this same deterministic route, not a new inference call.
