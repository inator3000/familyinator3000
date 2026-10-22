"""A person's own relatives (the Relatives rows) named in Ukrainian.

Each row is one link of the person's record (a parent, a partner, a child, a sibling, a
step-parent or a stepchild), so its term is built from that link and named by
``kinship_uk.name_uk``: the same words the tree's cards and path use in Ukrainian.
A partner reads as in the English row, without "ex-" (the family's dates beside it say
it); a step-parent's and a stepchild's link carry it, as the kin engine's words do
(колишня дружина батька, син колишньої дружини): those rows have no dates of their own.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.domain.kinship import (
    ADOPTED,
    LEGAL_MARK,
    KinPartnerTerm,
    LineTerm,
    PartnerKinTerm,
    PartnerTerm,
    StepTerm,
)
from app.domain.kinship_uk import name_uk


def parent(sex: str | None, relation: str) -> str:
    """батько, мати, усиновлювач, прийомна мати …"""

    return name_uk(LineTerm(1, 0, False, LEGAL_MARK.get(relation, 0), sex))


def child(sex: str | None, relation: str) -> str:
    """син, донька, дитина, усиновлений син, прийомна донька …"""

    return name_uk(LineTerm(0, 1, False, LEGAL_MARK.get(relation, 0), sex))


def partner(sex: str | None, kind: str) -> str:
    """чоловік, дружина for a marriage, else партнер, партнерка."""

    return name_uk(PartnerTerm(married=kind == "married", ended=False, sex=sex))


def sibling(sex: str | None, kind: str, through: Sequence[str | None]) -> str:
    """брат, єдинокровна сестра (``through``: the shared parents' sexes), названий брат,
    зведена сестра."""

    if kind == "step":
        return name_uk(StepTerm("step_sibling", sex))
    if kind == "half":
        apex = through[0] if len(through) == 1 else None
        return name_uk(LineTerm(1, 1, True, 0, sex, apex))
    return name_uk(LineTerm(1, 1, False, ADOPTED if kind == "adoptive" else 0, sex))


def step_parent(sex: str | None) -> str:
    return name_uk(StepTerm("step_parent", sex))


def step_parent_link(sex: str | None, parent_sex: str | None, kind: str, ended: bool) -> str:
    """How a step-parent is linked: дружина батька, колишній партнер матері."""

    return name_uk(
        KinPartnerTerm(
            relative=LineTerm(1, 0, False, 0, parent_sex),
            partner=PartnerTerm(married=kind == "married", ended=ended, sex=sex),
        )
    )


def stepchild(sex: str | None) -> str:
    return name_uk(StepTerm("step_child", sex))


def stepchild_link(sex: str | None, partner_sex: str | None, kind: str, ended: bool) -> str:
    """How a stepchild is linked: син дружини, донька колишнього партнера."""

    return name_uk(
        PartnerKinTerm(
            partner=PartnerTerm(married=kind == "married", ended=ended, sex=partner_sex),
            line=LineTerm(0, 1, False, 0, sex),
        )
    )


__all__ = [
    "child",
    "parent",
    "partner",
    "sibling",
    "step_parent",
    "step_parent_link",
    "stepchild",
    "stepchild_link",
]
