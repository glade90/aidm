# AIDM-DES-001.7.14 — Generic monster hit chart

DAVOS, 29 November 2026. Developer implementation, not source approval.

## Contract
- `Rules.MonsterHitRoll`: 224 records per ruleset/version, band numbers 1–14 and printed labels, AC -6..9; owner image dated 29 November, exact printing/page still to be independently established.
- `aidm.hit_chart_repository.load_monster_hit_chart(reader, record_date=...)` resolves only an explicit approved active version via the existing exact-statement SQL reader. One SELECT, bounded 225-row fetch; old catalogue query bounds unchanged. Validates schema, key coverage, labels, unique rows, source metadata, status and version. The immutable snapshot is injected at Meta/test bootstrap, not queried per attack.
- `create_chat_app(hit_chart_reader=reader, hit_chart_version=version)` refuses missing/unapproved/incomplete chart; does not fall back on error. Existing no-reader synthetic test launcher uses a separately labelled TEST_ONLY full chart, not approval. B1 admission requires an approved snapshot and all its other gates; a reviewed fixture carries the same snapshot into Combat. Combat obtains attacker HD solely from encounter actor and effective AC from its existing rules provider; journal records the band, version, approval mode and required roll. Character lookup and modifiers unchanged.
- Normalization uses inclusive integer upper bounds 1,2,3,4,5,6,7,8,9,11,13,15,17 and 17+ open-ended. Positive HP pips advance above that whole-HD boundary; negative HP pips do not turn into whole dice. Proper fractions up to 1 supported; reject missing, malformed, HP-only/ranges and invalid AC. Legacy owner.HD1 alias is the existing synthetic fixture token, not a species. BON independently verify notation interpretation.

## PEQUOD deployment and independent verification
The migration is `Database/tables/migrations/MonsterHitRoll_Mentzer_Basic_v1_0_0.sql`. On PEQUOD, from a clean checkout, an authorized DnD DBA runs it with sqlcmd -S PEQUOD -E -d DnD -b. It seeds SourceChecked/Active=0; no automatic approval. Verify 224 rows, 14 bands, 16 AC columns, then BON compare every stored value against the original image, establish printing/page and record approval evidence. Only owner-authorized DBA may subsequently promote the exact version as a separate audited action. Do not update any other version.
The new table needs SELECT-only object permission for the existing PEQUOD\\AIDM_Reader SQL user; DBA review `GRANT SELECT ON OBJECT::[Rules].[MonsterHitRoll] TO [PEQUOD\\AIDM_Reader];` if that exact principal exists. Do not grant schema-wide access, write permission or a privileged role. BON verify process identity and effective permissions, including no INSERT/UPDATE/DELETE/ALTER/CONTROL. Use Windows Integrated Authentication under the dedicated account and approved local ODBC configuration from DES-037.1. No secrets in source or logs.
A trusted local bootstrap supplies `SqlServerReader(connection_factory)` and the independently approved record date. Example in dedicated reader process:
```python
from aidm.catalogue import SqlServerReader
from aidm.hit_chart_repository import load_monster_hit_chart
# connection_factory is supplied by the host's protected integrated-auth adapter
chart = load_monster_hit_chart(SqlServerReader(connection_factory), record_date="2026-11-29")
assert chart.approved and len(chart.rolls) == 224
```
Before activation, this call MUST fail for inactive/SourceChecked rows. After approval, repeat under the same read-only account. Record exact SHA and returned version; no SQL calls from Combat or browser. For B1, pass the approved chart to review_first_five and its prepared fixtures to the same application. No B1 activation is authorized by this story.

## Test
`python -m pytest aidm/test/test_monster_hit_chart.py -q` and canonical full regression. Independent literal oracle, SQL seed comparison, all 224 cells, HD boundaries, invalid data, read-only query contract, deterministic engine journal and app bootstrap. CI uses mocked reference rows; live PEQUOD deployment, approval and BON verification remain separate.

## BON U03 remediation — 29 November 2026
BON identified the printed chart as Mentzer Basic Dungeon Masters Rulebook, first printing May 1983, reference p49/inside back cover; p22 explains HP pips and p24 explains asterisks as special-ability/XP notation. Independent review of the owner primary source found all 224 values and labels match the existing seed. Exact live deployment and approval remain outstanding. No change to the existing SQL seed or its metadata is made in this parser patch; source provenance reconciliation is a separately audited deployment/approval step.

The normalization function now accepts a contiguous trailing asterisk suffix on a valid numeric HD expression (including pips or proper fractions). Only the temporary lookup string is normalized. Original HD, special-attack text and capability checks are preserved, and unresolved special mechanics remain blocked. Invalid embedded or standalone stars and malformed base expressions fail closed. Developer tests cover BON's four rejected expressions, additional valid and invalid forms, actual deterministic attacks, source-to-encounter preservation and the independent special-attack gate. This does not alter the chart, modifier logic, character rules or source approval flags.
