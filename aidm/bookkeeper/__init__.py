"""AIDM-DES-018.2.3 — the Bookkeeper: session-level authority for light state, whatever the game mode.

Modules (each owns one concern):
  modes       What each game mode (exploration, encounter, combat) permits, consumes and costs, as data
  service     The Bookkeeper: one ledger, one clock reading, atomic validated transitions, typed receipts
  light_tools Typed, schema-checked light tools for a model or a referee (query, ignite, extinguish, drop, pick up,
              hand over, refuel); Python validates and executes, the model only interprets
  exploration The trusted stand-in for the future expedition orchestrator (passes a verified exploration turn)
"""
