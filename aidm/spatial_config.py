"""AIDM-DES-018.7.4 — mandatory spatial data of the private review file.

Playable combat always uses movement and spatial melee eligibility. This module is the one place that decides
whether a review file carries the spatial data that needs, and says exactly what is missing when it does not.

Pure and read-only: no SQL, no file writes, no approvals. It checks shape, identity, receipts and coordinates;
the movement builder still checks every value against the approved database rows and the geometry rules.
Diagnostics name a stable code and a field path made of known names only, never a value from the private file.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
import re

from aidm.b1_fixtures import read_candidates
from aidm.catalogue import NotPlayable
from aidm.combat.fixtures import canonical_three_vs_three

PROFILE = "v1.3"
_RECEIPT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")
_CHECK = "python -m aidm.movement_review_draft --check --review <file>"
_MIGRATE = "python -m aidm.movement_review_draft --migrate --review <file> --output <new draft>"

# Stable code -> what the operator does next. The release controller prints the same text for a blocked candidate.
REMEDIES = {
    "SPATIAL_REFERENCE_MISSING": f"The file has no reference movement review. Draft it with: {_MIGRATE}",
    "SPATIAL_REVIEWS_MISSING": f"The file is a legacy stationary review. Draft the five movement reviews with: {_MIGRATE}",
    "SPATIAL_SOURCE_MISSING": f"This battle has no movement review. Draft the missing one with: {_MIGRATE}",
    "SPATIAL_SOURCE_UNEXPECTED": "Remove the entry that is not one of S12, S15, S16, S20, S25.",
    "SPATIAL_REVIEW_INVALID": "The entry is not a complete review object. Restore it from the approved file, or draft it again.",
    "SPATIAL_SOURCE_MISMATCH": "source_id must equal the entry's own key.",
    "SPATIAL_PROFILE_UNSUPPORTED": f"Set and approve profile_revision {PROFILE}.",
    "SPATIAL_APPROVAL_MISSING": "BON or the owner must review this item and record the actual approval receipt.",
    "SPATIAL_APPROVAL_DUPLICATE": "Each battle needs its own scene approval receipt.",
    "SPATIAL_POSITION_MISSING": "Give this combatant one reviewed starting position.",
    "SPATIAL_POSITION_UNEXPECTED": "Remove positions for combatants that are not in this battle's roster.",
    "SPATIAL_POSITION_INVALID": "xyz must be three finite numbers in feet inside the scene bounds.",
    "SPATIAL_BOUNDS_INVALID": "lower and upper must each be three finite numbers, with lower below upper.",
    "SPATIAL_REVIEW_REJECTED": "The review does not match the approved database rows or the geometry rules. Check record "
                               "dates, hit points, equipment, dimensions, spacing and bounds for this battle.",
}


@dataclass(frozen=True, slots=True)
class SpatialIssue:
    code: str
    where: str
    reason: str = ""        # a static CatalogueError text or a typed geometry code; never private data

    def __post_init__(self):
        if self.code not in REMEDIES:
            raise ValueError("Unknown spatial diagnostic")

    @property
    def remedy(self) -> str:
        return REMEDIES[self.code]

    def __str__(self) -> str:
        return f"{self.code} {self.where}"

    def lines(self) -> tuple[str, ...]:
        return (str(self), *((f"  reason: {self.reason}",) if self.reason else ()), f"  fix: {self.remedy}")


class SpatialDataRequired(NotPlayable):
    """Spatial data is missing or invalid, so no playable battle exists. Never a reason to play without movement."""

    def __init__(self, issues):
        self.issues = tuple(issues)
        if not self.issues:
            raise ValueError("A spatial diagnostic is required")
        super().__init__("; ".join(str(i) for i in self.issues))


def _receipt_ok(value) -> bool:
    return isinstance(value, str) and _RECEIPT.fullmatch(value) is not None


def _triple(value) -> bool:
    try:
        return (isinstance(value, (list, tuple)) and len(value) == 3
                and all(type(v) in (int, float) and isfinite(v) for v in value))
    except OverflowError:       # an integer too large for a coordinate
        return False


def _review_issues(where, review, *, source_id, rosters, party):
    if not isinstance(review, dict):
        return [SpatialIssue("SPATIAL_REVIEW_INVALID", where)]
    issues = []
    named = review.get("source_id")
    known = named if isinstance(named, str) and named in rosters else None
    if known is None or (source_id is not None and known != source_id):
        issues.append(SpatialIssue("SPATIAL_SOURCE_MISMATCH", where + ".source_id"))
    if source_id is not None and review.get("profile_revision") != PROFILE:
        issues.append(SpatialIssue("SPATIAL_PROFILE_UNSUPPORTED", where + ".profile_revision"))
    for name in ("scene_review_ref", "party_review_ref"):
        if not _receipt_ok(review.get(name)):
            issues.append(SpatialIssue("SPATIAL_APPROVAL_MISSING", f"{where}.{name}"))
    actors = review.get("actors")
    if not isinstance(actors, dict) or set(actors) != set(party) or any(not isinstance(a, dict) for a in actors.values()):
        issues.append(SpatialIssue("SPATIAL_REVIEW_INVALID", where + ".actors"))
    else:
        issues += [SpatialIssue("SPATIAL_APPROVAL_MISSING", f"{where}.actors.{a}.mock_encumbrance_ref")
                   for a in party if not _receipt_ok(actors[a].get("mock_encumbrance_ref"))]
    missile = review.get("missile")
    if missile is not None and not (isinstance(missile, dict)
                                    and _receipt_ok(missile.get("ordinary_character_shot_review_ref"))):
        issues.append(SpatialIssue("SPATIAL_APPROVAL_MISSING", where + ".missile.ordinary_character_shot_review_ref"))
    lower, upper = review.get("lower"), review.get("upper")
    bounded = _triple(lower) and _triple(upper) and all(a < b for a, b in zip(lower, upper))
    if not bounded:
        issues.append(SpatialIssue("SPATIAL_BOUNDS_INVALID", where + ".lower/upper"))
    positions = review.get("positions")
    if not isinstance(positions, dict):
        return issues + [SpatialIssue("SPATIAL_REVIEW_INVALID", where + ".positions")]
    roster = (*party, *rosters.get(source_id or known, ()))
    if (source_id or known) is not None and set(positions) - set(roster):
        issues.append(SpatialIssue("SPATIAL_POSITION_UNEXPECTED", where + ".positions"))
    for actor in roster:
        at = f"{where}.positions.{actor}"
        if actor not in positions:
            issues.append(SpatialIssue("SPATIAL_POSITION_MISSING", at))
            continue
        xyz = positions[actor].get("xyz") if isinstance(positions[actor], dict) else None
        if not _triple(xyz) or (bounded and not all(a <= v <= b for a, v, b in zip(lower, xyz, upper))):
            issues.append(SpatialIssue("SPATIAL_POSITION_INVALID", at))
    return issues


def spatial_issues(config) -> tuple[SpatialIssue, ...]:
    """Everything the review file still needs before any battle can be played; empty when it is complete."""
    if not isinstance(config, dict):
        return (SpatialIssue("SPATIAL_REVIEW_INVALID", "review-file"),)
    rosters = {c.source_id: tuple(a["actor_id"] for a in c.roster()) for c in read_candidates()}
    party = tuple(a.encounter_actor_id for a in canonical_three_vs_three().encounter.party.members)
    issues = []
    if "movement_reviews" not in config:
        issues.append(SpatialIssue("SPATIAL_REVIEWS_MISSING", "movement_reviews"))
    elif not isinstance(config["movement_reviews"], dict):
        issues.append(SpatialIssue("SPATIAL_REVIEW_INVALID", "movement_reviews"))
    else:
        reviews = config["movement_reviews"]
        if set(reviews) - set(rosters):
            issues.append(SpatialIssue("SPATIAL_SOURCE_UNEXPECTED", "movement_reviews"))
        seen = set()
        for ident in rosters:
            where = "movement_reviews." + ident
            if ident not in reviews:
                issues.append(SpatialIssue("SPATIAL_SOURCE_MISSING", where))
                continue
            issues += _review_issues(where, reviews[ident], source_id=ident, rosters=rosters, party=party)
            ref = reviews[ident].get("scene_review_ref") if isinstance(reviews[ident], dict) else None
            if _receipt_ok(ref):
                if ref in seen:
                    issues.append(SpatialIssue("SPATIAL_APPROVAL_DUPLICATE", where + ".scene_review_ref"))
                seen.add(ref)
    if "movement_review" not in config:
        issues.append(SpatialIssue("SPATIAL_REFERENCE_MISSING", "movement_review"))
    else:
        # The reference keeps the profile revision it was approved with; the movement builder decides whether it is
        # still supported.
        issues += _review_issues("movement_review", config["movement_review"], source_id=None,
                                 rosters=rosters, party=party)
    if "movement_review_ralt" in config:        # DES-001.3.2: optional, but complete once it is present
        issues += _review_issues("movement_review_ralt", config["movement_review_ralt"], source_id="S25",
                                 rosters=rosters, party=(*party, "ralt"))
    return tuple(issues)


def require_spatial_config(config) -> None:
    issues = spatial_issues(config)
    if issues:
        raise SpatialDataRequired(issues)


def classify(config) -> str:
    """LEGACY_STATIONARY, LEGACY_REFERENCE_ONLY, INCOMPLETE or COMPLETE."""
    if isinstance(config, dict) and "movement_reviews" not in config:
        return "LEGACY_REFERENCE_ONLY" if "movement_review" in config else "LEGACY_STATIONARY"
    return "INCOMPLETE" if spatial_issues(config) else "COMPLETE"
