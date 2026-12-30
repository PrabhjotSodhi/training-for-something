"""VO2 max against the HUNT study's age and sex groups (metrics spec)."""

from statistics import NormalDist
from typing import Literal

from pydantic import BaseModel

from tfs.scores.readiness import coefficients

_GROUPS = coefficients()["vo2_reference"]
Sex = Literal["female", "male"]
Word = Literal["Low", "Below average", "Above average", "High"]


class ReferenceGroup(BaseModel):
    """Where a VO2 max sits among measured people of one sex and age group.

    `cuts` are the values between the four words. `percentile` stays from 5 to 95.
    """

    sex: Sex
    word: Word
    percentile: int
    cuts: tuple[float, float, float]


class ForAge(BaseModel):
    """The age group, and one comparison for each reference sex, both when none is saved."""

    ages: str
    groups: list[ReferenceGroup]


def _group(value: float, sex: Sex, middle: float, spread: float) -> ReferenceGroup:
    people = NormalDist(middle, spread)
    share = people.cdf(value) * 100
    words: tuple[Word, ...] = ("Low", "Below average", "Above average", "High")
    return ReferenceGroup(
        sex=sex,
        word=words[(share >= 20) + (share >= 50) + (share >= 80)],
        percentile=round(min(max(share, 5), 95)),
        cuts=(round(people.inv_cdf(0.2), 1), middle, round(people.inv_cdf(0.8), 1)),
    )


def for_age(value: float, age: int, sex: Sex | None) -> ForAge | None:
    """Compare a VO2 max with people of the same age, or None for an age the study did not cover."""
    decade = min(age // 10 * 10, 70)
    if decade < 20:
        return None
    sexes: tuple[Sex, ...] = (sex,) if sex else ("female", "male")
    return ForAge(
        ages="70 and over" if decade == 70 else f"{decade} to {decade + 9}",
        groups=[_group(value, each, *_GROUPS[each][str(decade)]) for each in sexes],
    )
