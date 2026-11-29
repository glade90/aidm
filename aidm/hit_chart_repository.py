"""DES-001.7.14 read-only bootstrap repository; never imported by Combat."""
from aidm.catalogue import CatalogueError, RowReader, MONSTER_HIT_CHART_SQL, _HIT_CHART_COLS
from aidm.combat.hit_chart import BAND_LABELS, RULESET, HitChartError, MonsterHitChart, version_date


def load_monster_hit_chart(query: RowReader, *, record_date: str) -> MonsterHitChart:
    """Load exactly the explicit approved version; no latest/default fallback."""
    if not callable(query) or not isinstance(record_date, str):
        raise CatalogueError("Missing chart reader or version")
    try:
        version = version_date(record_date)
    except HitChartError as exc:
        raise CatalogueError(str(exc)) from None
    rows = query(MONSTER_HIT_CHART_SQL, (RULESET, version))
    if not isinstance(rows, list) or len(rows) != 224:
        raise CatalogueError("Approved monster hit chart missing or incomplete")
    values = {}
    source = None
    try:
        for row in rows:
            if not isinstance(row, dict) or set(row) != set(_HIT_CHART_COLS):
                raise HitChartError("Incompatible chart row schema")
            if (version_date(row["RecordDate"]) != version or row["RulesetCode"] != RULESET
                    or type(row["Active"]) not in (int, bool) or row["Active"] != 1
                    or row["SourceStatus"] != "Approved"):
                raise HitChartError("Wrong chart version, ruleset or approval")
            band, ac, roll = (row[k] for k in ("HitDiceBand", "DefenderAC", "RequiredRoll"))
            if (type(band) is not int or not 1 <= band <= 14
                    or row["HitDiceBandLabel"] != BAND_LABELS[band-1]
                    or type(ac) is not int or not -6 <= ac <= 9
                    or type(roll) is not int or not 2 <= roll <= 20
                    or (band, ac) in values):
                raise HitChartError("Duplicate or malformed chart lookup")
            ref = row["SourceReference"]
            if not isinstance(ref, str) or not ref.strip() or (source is not None and source != ref):
                raise HitChartError("Inconsistent chart source reference")
            source = ref
            values[(band, ac)] = roll
        return MonsterHitChart(version, source, values, True)
    except HitChartError as exc:
        raise CatalogueError(str(exc)) from None
