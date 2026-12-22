"""Step links in a file, worked into the shape the archive keeps (see ``derive_step_links``)."""

from __future__ import annotations

from collections import defaultdict

from app.application.imports.plans import ChildPlan, FamilyPlan
from app.domain.gedcom import mapping


def derive_step_links(plans: list[FamilyPlan], report: mapping.Report) -> list[FamilyPlan]:
    """The archive keeps no step links: a child belongs to its own parents, and a
    step-parent is a partner of one of them. Each child link with ``step`` (PEDI
    STEP, ``_FREL`` / ``_MREL Step``) becomes that shape, the way the 0011
    migration reshaped the stored ones:

    - ``step`` to an empty slot is ``birth``;
    - one partner P a line parent, the other step: if the child is already
      P's child in another family the link is left out (``step_link_merged``),
      else it moves into a new family of P alone, P's partner stays P's
      partner (``step_link_split``);
    - step to every partner: left out when each of them is the child's parent
      elsewhere or a partner of one of the child's parents (the marriage says
      it), else their links become ``foster`` (``step_link_foster``).

    Evidence on a link left out moves to the child's link to the same parent,
    else to the child. Returns the plans with the new families after their
    source, without a FAM record this leaves empty (one partner, no children,
    nothing of its own)."""

    rows: dict[str, list[tuple[FamilyPlan, ChildPlan]]] = defaultdict(list)
    partners_of: dict[str, set[str]] = defaultdict(set)
    for plan in plans:
        if plan.partner1 and plan.partner2:
            partners_of[plan.partner1].add(plan.partner2)
            partners_of[plan.partner2].add(plan.partner1)
        for child in plan.children:
            rows[child.xref].append((plan, child))
            for slot in (1, 2):
                if plan.partner(slot) is None and child.relation_to(slot) == "step":
                    setattr(child, f"relation{slot}", "birth")

    def line_links(child: str, parent: str) -> list[ChildPlan]:
        return [
            link
            for plan, link in rows[child]
            for slot in (1, 2)
            if plan.partner(slot) == parent and link.relation_to(slot) != "step"
        ]

    def line_parents(child: str) -> set[str]:
        return {
            plan.partner(slot)  # type: ignore[misc]
            for plan, link in rows[child]
            for slot in (1, 2)
            if plan.partner(slot) is not None and link.relation_to(slot) != "step"
        }

    touched: set[int] = set()

    def leave_out(plan: FamilyPlan, link: ChildPlan, parents: list[str]) -> None:
        plan.children.remove(link)
        touched.add(id(plan))
        rows[link.xref] = [(p, c) for p, c in rows[link.xref] if c is not link]
        if not link.citations:
            return
        kept = next((found for parent in parents for found in line_links(link.xref, parent)), None)
        if kept is not None:
            kept.extra_citations += link.citations
        else:
            plan.person_citations.append((link.xref, link.citations))

    split: dict[tuple[int, str], FamilyPlan] = {}
    after: dict[int, list[FamilyPlan]] = defaultdict(list)
    for plan in list(plans):
        for link in list(plan.children):
            occupied = [slot for slot in (1, 2) if plan.partner(slot) is not None]
            steps = [slot for slot in occupied if link.relation_to(slot) == "step"]
            if not steps:
                continue
            where = f"{link.xref} in {plan.family.xref}"
            lines = [slot for slot in occupied if slot not in steps]
            if lines:
                slot = lines[0]
                parent = plan.partner(slot)
                assert parent is not None
                elsewhere = [
                    found
                    for other, found in rows[link.xref]
                    if other is not plan
                    for other_slot in (1, 2)
                    if other.partner(other_slot) == parent
                    and found.relation_to(other_slot) != "step"
                ]
                if elsewhere:
                    leave_out(plan, link, [parent])
                    report.warn("step_link_merged", where)
                    continue
                single = split.get((id(plan), parent))
                if single is None:
                    single = FamilyPlan(
                        family=mapping.FamilyRec(),
                        partner1=parent if slot == 1 else None,
                        partner2=parent if slot == 2 else None,
                        children=[],
                        split_from=plan.family.xref,
                    )
                    split[(id(plan), parent)] = single
                    after[id(plan)].append(single)
                moved = ChildPlan(
                    link.xref,
                    link.relation_to(slot) if slot == 1 else "birth",
                    link.relation_to(slot) if slot == 2 else "birth",
                    link.link,
                    link.extra_citations,
                    link.extra_lines,
                )
                plan.children.remove(link)
                touched.add(id(plan))
                single.children.append(moved)
                rows[link.xref] = [
                    (single, moved) if found is link else (other, found)
                    for other, found in rows[link.xref]
                ]
                report.warn("step_link_split", where)
                continue
            parents = line_parents(link.xref)
            step_parents = [plan.partner(slot) for slot in steps]
            if all(
                step_parent in parents or partners_of[step_parent] & parents  # type: ignore[index]
                for step_parent in step_parents
            ):
                leave_out(plan, link, step_parents)  # type: ignore[arg-type]
                report.warn("step_link_merged", where)
            else:
                for slot in steps:
                    setattr(link, f"relation{slot}", "foster")
                report.warn("step_link_foster", where)
    found = [item for plan in plans for item in (plan, *after[id(plan)])]
    # A FAM record left with one partner, no children and nothing of its own (the lone
    # step-parent of Add parent → Step) is not written, as 0011 deletes such families.
    empty = [
        plan
        for plan in found
        if id(plan) in touched
        and not plan.children
        and not plan.merged
        and (plan.partner1 is None or plan.partner2 is None)
        and not (plan.family.events or plan.family.note or plan.family.citations)
        and not (plan.family.media or plan.family.ext)
    ]
    gone = {id(plan) for plan in empty}
    kept = [plan for plan in found if id(plan) not in gone]
    for plan in empty:
        if kept:
            kept[0].person_citations += plan.person_citations
    return kept
