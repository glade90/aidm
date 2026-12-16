"""Immutable optional character identity facts, independent of rules and SQL."""
from dataclasses import dataclass
from enum import Enum


class CharacterSex(str, Enum):
    FEMALE = "Female"
    MALE = "Male"
    OTHER = "Other"


@dataclass(frozen=True, slots=True)
class CharacterIdentity:
    name: str
    record_date: str
    sex: CharacterSex | None

    @property
    def source_ref(self) -> str:
        return f"characters.Character:{self.name}:{self.record_date}"


def pronouns(sex: CharacterSex | None) -> tuple[str, str] | None:
    """Only recognised source values, never infer from a name or species."""
    if sex is CharacterSex.FEMALE:
        return "she", "her"
    if sex is CharacterSex.MALE:
        return "he", "his"
    return None


def public_identity(actor):
    """One source-backed player-facing projection; unknown uses the name."""
    forms=pronouns(actor.sex) if actor.sex_source_ref else None
    return {"name":actor.display_name,"subject_pronoun":forms[0] if forms else None,
            "possessive_pronoun":forms[1] if forms else None,"use_name_only":forms is None}
