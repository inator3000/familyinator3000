"""Settings → Research suggestions: which groups of research suggestions the archive makes."""

from __future__ import annotations

from enum import StrEnum

from inator_backend_kit import StrictRequestModel, StrictResponseModel
from pydantic import Field


class SuggestionGroup(StrEnum):
    """One switch, one group of the tree legend's chips ("No parents" and "One parent
    missing" are both `parents`), in the legend's order."""

    PARENTS = "parents"
    BIRTH = "birth"
    DEATH = "death"
    SOURCES = "sources"
    CONFLICTS = "conflicts"
    DUPLICATES = "duplicates"
    PHOTO = "photo"
    NAMES = "names"
    SEX = "sex"


SUGGESTION_GROUP_RULE = (
    "The suggestion kinds each group makes: parents (parents), birth (birth), death (death), "
    "sources (source, events_source, names_source), conflicts (conflict), duplicates "
    "(duplicate), photo (photo), names (patronymic, surname), sex (sex). A group turned off "
    "makes none of them for anyone in the archive: the person page's and the tree panel's "
    "lists, the tree cards' counts and 'add parents' slots, and the Dashboard's research "
    "counters"
)


class ResearchSettingsOut(StrictResponseModel):
    off: list[SuggestionGroup] = Field(
        description="The groups turned off for the whole archive, in the legend's order; "
        "every other group is on (all are on in a new archive). " + SUGGESTION_GROUP_RULE
    )


class ResearchSettingIn(StrictRequestModel):
    group: SuggestionGroup
    on: bool = Field(description="false turns the group off for every member of the archive")
