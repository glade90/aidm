"""AIDM-DES-018.2.3 — illumination and visibility.

Modules (each owns one concern; none duplicates another's rules):
  reference   SQL-owned lighting and vision reference data (read-only readback, or the migration seed for tests)
  ledger      Bookkeeper light-source ledger: instances, holders, burn budget on the GameClock, fuel, hands, actions
  geometry    Deterministic illumination coverage and per-observer visibility (pure functions)
  runtime     Per-encounter composition used by the combat engine (ledger + clock + spatial provider)
"""
