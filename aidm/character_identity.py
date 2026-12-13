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
