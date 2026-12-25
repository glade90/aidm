"""AIDM-DES-018.2.3 — illumination and visibility.

Modules (each owns one concern; none duplicates another's rules):
  reference   SQL-owned lighting and vision reference data (read-only readback, or the migration seed for tests)
  ledger      Light-source ledger: instances, holders, burn budget on the GameClock, fuel, hands (game-mode agnostic)
  geometry    Deterministic illumination coverage and per-observer visibility (pure functions)
  runtime     Expedition-level composition (ledger + vision facts + ambient + cached visibility model), owned by the
              Bookkeeper in aidm.bookkeeper; the combat engine only reads it
"""
