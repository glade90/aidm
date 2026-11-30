# AIDM-DES-001.7.14 — Generic monster hit chart

Independent BON UAT: 6/6 passed on 61a697259bd6d5c0e6b701b23782e40985a1a76b.
PEQUOD source version 2026-11-29, MentzerBECMI, 224 rows Approved/Active.
Source: Mentzer Basic Dungeon Masters Rulebook, first printing May 1983, p49 (inside back cover); p22 HP pips, p24 star notation.

## Contract
The immutable MonsterHitChart maps 14 printed HD bands and AC -6..9 to required d20 rolls. Combat uses encounter HD and effective defender AC, never species or LLM. The existing character, modifier, saving-throw and condition paths remain unchanged. Trailing printed asterisks are removed only in the lookup string; original encounter metadata and special-feature gates remain intact. Existing owner.HD1..4 tokens are explicit test notation aliases; unknown tokens fail closed.

The trusted bootstrap calls load_monster_hit_chart(reader, record_date=...) through the exact approved-only SELECT, bounded to 225 returned rows. Explicit chart version is mandatory; incomplete or corrupt source fails closed. Inject the chart through CombatSessionService(hit_chart=chart) or create_chat_app(hit_chart_reader=reader, hit_chart_version=version). The existing no-reader synthetic harness uses a separately labelled TEST_ONLY chart. No SQL inside Combat or browser. No selector, B1, reader infrastructure or unrelated weapon changes are included.

## Seed and deployment
Database/tables/migrations/MonsterHitRoll_Mentzer_Basic_v1_0_0.sql matches every one of the 224 BON-approved values and labels. The exact reconciled SourceReference is taken from BON's historical 24_Approve_DES_001_7_14_Chart.sql. A complete matching approved active version is a no-op, as is a complete matching SourceChecked inactive version. Missing version is inserted inactive only; partial, mismatching or inconsistent existing versions abort. No UPDATE/DELETE or automatic approval. The provenance describes historical source approval, not activation in a fresh database. Fresh databases need a separate authorized activation using the reconciled reference; the historical approval script was specifically for the old provenance.
Run as authorized DBA with sqlcmd -S PEQUOD -E -d DnD -I -b. Existing reader permissions remain unchanged. Do not run writes as the dedicated reader.

## Integration review
Scoped integration from current main b4bb6485f270ed784df85aa0b6952030f3e3a95a (accepted saving throws). Preserve DAVOS and PR #33. Reuse BON's six registered UAT results; targeted review only: verify the revised seed no-op against the approved 224-row version (before/after exact equality, status unchanged), and run a representative versioned chart attack through the accepted main session/condition/saving-throw composition. Offline CI does not execute SQL Server or constitute new independent UAT. No B1 activation.
