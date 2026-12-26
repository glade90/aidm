# DES-001.7.12.1 — Five-fixture live bootstrap

The launcher reads only approved active monster and chart versions and the versioned scenario/case definitions. It never promotes a source, changes a DB row or grants a permission. Run under the actual dedicated integrated-auth PEQUOD\\AIDM_Reader account, from an owner-protected checkout with the project's dependencies and ODBC driver. Keep the private report and review JSON outside Git and accessible only to authorized users. Use existing protected reader staging procedures; do not grant reader access to personal checkout/secrets indiscriminately.

1. Run `python -m aidm.b1_live inspect --report B1_Readiness.json` under that reader. It emits a concise matrix and writes a private exact version/scene/guidance report. Exit 0 means inspection ran, not READY.
2. BON reviews that report, source facts and actual scenario rows for all five. If rows missing, owner DBA may deploy the existing review-only draft seed (not approval) after review. Owner/BON must explicitly approve version/roster/ordinary non-lair test interpretation/weapon/scene/party data and reconcile source differences, then persist matching readiness and case definitions via audited SQL. Do not mark UAT results Pass through readiness flags.
3. Complete the private review JSON using the shape below. All five reviews require exact source text and receipts matching the persisted scenario. Every weapon must be approved explicitly, not inferred from the species. Alho plate mail has been approved for S12/S25; confirm shield, weapon/damage mode and remaining loadout, plus application to the other three fixtures. The owner-approved HR-002 flail correction uses 1d8 only with HR-WEAPON-FLAIL-001 explicitly selected. Do not apply any other 5e properties. The broader versioned weapon definition story DES-001.6.1 remains separate. Party AC is derived from reviewed equipment, then compared to explicit reviewed expected AC. Canonical synthetic party ability values/HP are not changed.
4. `python -m aidm.b1_live check --review B1_Reviewed.json` must report `SOURCE REVIEWS READY 5/5`, then `SPATIAL READY 6/6`, and exit 0. Since [DES-018.7.4](MANDATORY_MOVEMENT_DES_018_7_4.md) the file must also hold the movement reviews (`movement_reviews` and `movement_review`, not shown below); without them it prints `BLOCKED SPATIAL_...` with the fix. There is no partial or stationary mode.
5. Configure the approved live LLM securely in the protected process environment, then `python -m aidm.b1_live serve --review B1_Reviewed.json`. Local URL http://127.0.0.1:8000/chat. No live source query during gameplay. The default synthetic browser launcher remains unchanged.

6. **Lighting (DES-018.2.3).** After the battles are prepared, `check` and `serve` also read the reviewed lighting reference through the same read-only reader and attach a reviewed light state (a lit lantern for the party, a torch for foes that cannot see in the dark) to every battle that has positions. Read the `LIGHTING ...` lines in the output: `LIGHTING ACTIVE (...)` names each battle and who carries the light; `LIGHTING NOT ACTIVE: ...` means the reviewed lighting migration has not been separately authorised and run, and the battles play exactly as they did before. The launcher never runs or requests that migration. See docs/ILLUMINATION_018_2_3.md (sections 1 and 8).

Private JSON structure (placeholders, **not approval**, not usable as-is):
```json
{
  "chart_version": "2026-11-29",
  "party": {
    "review_ref": null,
    "house_rule_overlays": [],
    "actors": {
      "alho": {"equipment": [{"item_ref":"plate","label":"Plate mail"}], "expected_ac":null, "weapon_damage_sides":null, "role":null, "guidance":null},
      "evro": {"equipment": [], "expected_ac":null, "weapon_damage_sides":null, "role":null, "guidance":null},
      "sho-rembo": {"equipment": [], "expected_ac":null, "weapon_damage_sides":null, "role":null, "guidance":null}
    }
  },
  "reviews": {
    "S12": {
      "revision": null, "record_date": null, "source_review_ref": null,
      "owner_scene_ref": null, "mechanics_ref": null, "melee_review_ref": null,
      "source_text": {"attack_pattern":null,"damage_pattern":null,"save_as":null,"guidance":null},
      "scene": null, "facts": {}, "weapons": {}
    }
  }
}
```
Equipment order: weapon first, then plate and any approved shield. Each weapons mapping is keyed by exact source actor ID with item_ref/label. A party guidance bundle must explicitly document applicable additional modifiers (or reviewed absence thereof). Copy exact source_text from the private inspected approved version after BON has independently reviewed it, not from a mock. Other review keys S15/S16/S20/S25 have the same shape. Scene facts and all receipts must match persisted SQL SceneFactsJson. Ordinary roles only in this slice; no exceptional lair, unsupported saves/effects or unreviewed weapon properties. The launcher checks exact source version/text, numeric facts, roster, equipment, scene, chart and normalized cases before making entries selectable.

Developer offline tests prove the loader and actual browser/engine fixed-dice rounds; they cannot certify PEQUOD or the live model. All five real readiness assessments plus at least two complete owner live battles and independent BON UAT remain required.

## Owner-side data audit (no dedicated reader setup needed for inspection)
The owner may instead run the all-five read-only SQL inventory at `Database/tables/queries/Inspect_B1_First_Five_Readiness.sql` using existing integrated owner credentials. It expands BON's earlier two-entry inspection to all five, four species, chart and both scenario/registry schemas. It does not promote any row or replace the actual dedicated-reader launcher check. Keep the resulting private report outside Git. Use sqlcmd -I -b -y 0 -w 65535 to preserve the source text; report exit status and actual output file, not merely exit0.
