"""The family graph: families (unions) with up to two partners and children.

A person can be a partner in several families and a child in several (birth
and adoptive), so this is a graph, not a tree. Half- and step-relatives fall
out of it. Pure: the application layer loads the rows into ``FamilyGraph``.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from uuid import UUID

CHILD_RELATIONS = ("birth", "adopted", "step", "foster", "unknown")
FAMILY_KINDS = ("married", "partners", "unknown")
SIBLING_KINDS = ("full", "half", "step", "adoptive")
MAX_WINDOW = 8


@dataclass(frozen=True)
class ChildLink:
    child_id: UUID
    position: int = 0
    relation1: str = "birth"
    relation2: str = "birth"

    def relation_to(self, slot: int) -> str:
        return self.relation1 if slot == 1 else self.relation2


@dataclass(frozen=True)
class FamilyNode:
    id: UUID
    partner1_id: UUID | None = None
    partner2_id: UUID | None = None
    children: tuple[ChildLink, ...] = ()
    order: int = 0

    @property
    def partners(self) -> tuple[UUID, ...]:
        return tuple(pid for pid in (self.partner1_id, self.partner2_id) if pid is not None)

    def slot_of(self, person_id: UUID) -> int | None:
        if self.partner1_id == person_id:
            return 1
        if self.partner2_id == person_id:
            return 2
        return None

    def other_partner(self, person_id: UUID) -> UUID | None:
        slot = self.slot_of(person_id)
        if slot == 1:
            return self.partner2_id
        if slot == 2:
            return self.partner1_id
        return None

    def link(self, child_id: UUID) -> ChildLink | None:
        return next((link for link in self.children if link.child_id == child_id), None)

    @property
    def empty(self) -> bool:
        return not self.partners and not self.children


@dataclass(frozen=True)
class Parent:
    person_id: UUID
    family_id: UUID
    relation: str


@dataclass(frozen=True)
class Sibling:
    person_id: UUID
    kind: str
    family_id: UUID
    # The shared birth parent of a half-sibling; the parent's partner of a
    # step-sibling.
    through: tuple[UUID, ...] = ()


@dataclass
class Window:
    generation: dict[UUID, int] = field(default_factory=dict)
    families: list[UUID] = field(default_factory=list)
    direct: set[UUID] = field(default_factory=set)
    more_up: dict[UUID, int] = field(default_factory=dict)
    more_down: dict[UUID, int] = field(default_factory=dict)


class FamilyGraph:
    def __init__(self, families: Iterable[FamilyNode]) -> None:
        self.families: dict[UUID, FamilyNode] = {}
        self._child_of: dict[UUID, list[UUID]] = {}
        self._partner_in: dict[UUID, list[UUID]] = {}
        for family in sorted(families, key=lambda family: family.order):
            self._add(family)

    def _add(self, family: FamilyNode) -> None:
        self.families[family.id] = family
        for link in family.children:
            self._child_of.setdefault(link.child_id, []).append(family.id)
        for partner_id in family.partners:
            self._partner_in.setdefault(partner_id, []).append(family.id)

    def with_family(self, family: FamilyNode) -> FamilyGraph:
        """The graph with ``family`` added or replaced."""

        nodes = [node for node in self.families.values() if node.id != family.id]
        old = self.families.get(family.id)
        return FamilyGraph([*nodes, replace(family, order=old.order if old else family.order)])

    # -- lookups -------------------------------------------------------------

    def child_families(self, person_id: UUID) -> list[FamilyNode]:
        return [self.families[fid] for fid in self._child_of.get(person_id, [])]

    def partner_families(self, person_id: UUID) -> list[FamilyNode]:
        return [self.families[fid] for fid in self._partner_in.get(person_id, [])]

    def parents(self, person_id: UUID) -> list[Parent]:
        found = []
        for family in self.child_families(person_id):
            link = family.link(person_id)
            assert link is not None
            for slot, partner_id in ((1, family.partner1_id), (2, family.partner2_id)):
                if partner_id is not None:
                    found.append(Parent(partner_id, family.id, link.relation_to(slot)))
        return found

    def birth_parents(self, person_id: UUID) -> set[UUID]:
        return {
            parent.person_id for parent in self.parents(person_id) if parent.relation == "birth"
        }

    def parent_ids(self, person_id: UUID) -> set[UUID]:
        return {parent.person_id for parent in self.parents(person_id)}

    def children_ids(self, person_id: UUID) -> list[UUID]:
        seen: dict[UUID, None] = {}
        for family in self.partner_families(person_id):
            for link in sorted(family.children, key=lambda link: link.position):
                seen.setdefault(link.child_id, None)
        return list(seen)

    def partner_ids(self, person_id: UUID) -> list[UUID]:
        seen: dict[UUID, None] = {}
        for family in self.partner_families(person_id):
            other = family.other_partner(person_id)
            if other is not None:
                seen.setdefault(other, None)
        return list(seen)

    def birth_family(self, person_id: UUID) -> FamilyNode | None:
        """The first family the person is a birth child of."""

        for family in self.child_families(person_id):
            link = family.link(person_id)
            if link is not None and "birth" in (link.relation1, link.relation2):
                return family
        return None

    def family_for_parent(self, person_id: UUID, relation: str) -> FamilyNode | None:
        """Where a new parent of ``person_id`` goes: a birth parent into the
        birth family; an adoptive, step, foster or unknown one into a family
        the person is that kind of child of, with a free slot. ``None``: a
        new family."""

        if relation == "birth":
            return self.birth_family(person_id)
        for family in self.child_families(person_id):
            link = family.link(person_id)
            if (
                link is not None
                and link.relation1 == link.relation2 == relation
                and len(family.partners) < 2
            ):
                return family
        return None

    def ancestors(self, person_id: UUID) -> set[UUID]:
        return self._walk(person_id, self.parent_ids)

    def descendants(self, person_id: UUID) -> set[UUID]:
        return self._walk(person_id, lambda pid: set(self.children_ids(pid)))

    def descendant_generations(self, person_id: UUID, generations: int) -> list[tuple[UUID, int]]:
        """``(descendant, g)`` for every descendant reached ``g`` generations
        down, 1 ≤ g ≤ ``generations``, nearer generations first. Someone
        reached along paths of several lengths (a cousin marriage) is listed
        once per length; the bound keeps a loop in the data finite and the
        person never counts as their own descendant."""

        found: list[tuple[UUID, int]] = []
        level: dict[UUID, None] = {person_id: None}
        for depth in range(1, generations + 1):
            level = {
                child: None
                for parent in level
                for child in self.children_ids(parent)
                if child != person_id
            }
            if not level:
                break
            found.extend((child, depth) for child in level)
        return found

    @staticmethod
    def _walk(start: UUID, step) -> set[UUID]:
        seen: set[UUID] = set()
        queue = deque([start])
        while queue:
            for nxt in step(queue.popleft()):
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        return seen

    def is_own_ancestor(self, person_id: UUID) -> bool:
        return person_id in self.ancestors(person_id)

    def problem(self, family_id: UUID, person_id: UUID) -> str | None:
        """The rule ``person_id``'s place in the family breaks, if any:
        ``child_is_partner``, ``cycle`` (someone becomes their own ancestor,
        whatever the relation types) or ``birth_parents`` (more than two)."""

        family = self.families[family_id]
        link = family.link(person_id)
        if link is not None and person_id in family.partners:
            return "child_is_partner"
        if self.is_own_ancestor(person_id):
            return "cycle"
        affected = [person_id] if link is not None else []
        slot = family.slot_of(person_id)
        if slot is not None:
            affected += [
                child.child_id for child in family.children if child.relation_to(slot) == "birth"
            ]
        if any(len(self.birth_parents(child)) > 2 for child in affected):
            return "birth_parents"
        return None

    # -- relatives -----------------------------------------------------------

    def siblings(self, person_id: UUID) -> list[Sibling]:
        """``full``: the same two birth parents (or the same family, all birth
        links); ``half``: exactly one shared birth parent; ``adoptive``: the
        same family through a non-birth link; ``step``: a child of a parent's
        partner with no shared parent."""

        found: dict[UUID, Sibling] = {}
        own_birth = self.birth_parents(person_id)
        own_parents = self.parent_ids(person_id)

        for family in self.child_families(person_id):
            own_link = family.link(person_id)
            assert own_link is not None
            for link in sorted(family.children, key=lambda link: link.position):
                other = link.child_id
                if other == person_id or other in found:
                    continue
                relations = (own_link.relation1, own_link.relation2, link.relation1, link.relation2)
                shared = own_birth & self.birth_parents(other)
                if all(relation == "birth" for relation in relations) or len(shared) == 2:
                    found[other] = Sibling(other, "full", family.id)
                elif len(shared) == 1:
                    found[other] = Sibling(other, "half", family.id, tuple(shared))
                else:
                    found[other] = Sibling(other, "adoptive", family.id)

        for parent_id in sorted(own_parents, key=str):
            for family in self.partner_families(parent_id):
                for link in family.children:
                    other = link.child_id
                    if other == person_id or other in found:
                        continue
                    shared = own_birth & self.birth_parents(other)
                    if len(shared) == 2:
                        found[other] = Sibling(other, "full", family.id)
                    elif len(shared) == 1:
                        found[other] = Sibling(other, "half", family.id, tuple(shared))
                    else:
                        found[other] = Sibling(other, "adoptive", family.id)
            # Children of the parent's partners from their other families.
            for partner_id in self.partner_ids(parent_id):
                if partner_id in own_parents:
                    continue
                for family in self.partner_families(partner_id):
                    if family.slot_of(parent_id) is not None:
                        continue
                    for link in family.children:
                        other = link.child_id
                        if other == person_id or other in found:
                            continue
                        if not own_parents & self.parent_ids(other):
                            found[other] = Sibling(other, "step", family.id, (partner_id,))
        return list(found.values())

    # -- whole graph -----------------------------------------------------------

    def generations(self) -> int:
        """The number of generations in the longest parent-to-child line."""

        depth: dict[UUID, int] = {}

        def line(person_id: UUID) -> int:
            # Iterative: deep pedigrees would overflow the recursion limit.
            stack = [(person_id, False)]
            while stack:
                current, expanded = stack.pop()
                if current in depth:
                    continue
                parents = self.parent_ids(current)
                if expanded or not parents:
                    depth[current] = 1 + max((depth.get(p, 0) for p in parents), default=0)
                    continue
                stack.append((current, True))
                stack.extend((p, False) for p in parents if p not in depth)
            return depth[person_id]

        people = set(self._child_of) | set(self._partner_in)
        return max((line(person_id) for person_id in people), default=0)

    def window(self, focus: UUID, up: int, down: int) -> Window:
        """The people and families around ``focus``: ancestors of the focus
        and of its partners to ``up`` with their other families' children,
        the focus's siblings and partners, descendants to ``down`` with their
        partners and those partners' other families. Generations are
        relative to the focus, negative for ancestors."""

        window = Window()
        generation = window.generation
        families: dict[UUID, None] = {}
        generation[focus] = 0

        def place(person_id: UUID, level: int) -> None:
            generation.setdefault(person_id, level)

        def include(family: FamilyNode, partner_level: int, *, children: bool) -> None:
            families.setdefault(family.id, None)
            for partner_id in family.partners:
                place(partner_id, partner_level)
            if children and partner_level + 1 <= down:
                for link in sorted(family.children, key=lambda link: link.position):
                    place(link.child_id, partner_level + 1)

        roots = [focus, *self.partner_ids(focus)]
        window.direct.update(roots)
        for family in self.partner_families(focus):
            include(family, 0, children=True)

        # Up: ancestors of the focus and its partners, with every family of
        # each ancestor (a parent's second marriage brings its half-siblings).
        queue = deque((root, 0) for root in roots)
        seen = set(roots)
        while queue:
            person_id, level = queue.popleft()
            if level <= -up:
                continue
            for family in self.child_families(person_id):
                families.setdefault(family.id, None)
                for partner_id in family.partners:
                    place(partner_id, level - 1)
                    window.direct.add(partner_id)
                    for other in self.partner_families(partner_id):
                        include(other, level - 1, children=True)
                    if partner_id not in seen:
                        seen.add(partner_id)
                        queue.append((partner_id, level - 1))
                if person_id == focus:
                    for link in family.children:
                        place(link.child_id, 0)

        # Down: descendants with their partners and the partners' other families.
        queue = deque([(focus, 0)])
        seen = {focus}
        while queue:
            person_id, level = queue.popleft()
            for family in self.partner_families(person_id):
                # The bottom row keeps its partners; its children are "+N".
                include(family, level, children=level < down)
                if level >= down:
                    continue
                other = family.other_partner(person_id)
                if other is not None:
                    for other_family in self.partner_families(other):
                        include(other_family, level, children=True)
                for link in family.children:
                    if link.child_id not in seen:
                        seen.add(link.child_id)
                        queue.append((link.child_id, level + 1))

        window.families = list(families)
        in_window = set(generation)
        for person_id in in_window:
            hidden_up = self.ancestors(person_id) - in_window
            if hidden_up and self.parent_ids(person_id) - in_window:
                window.more_up[person_id] = len(hidden_up)
            hidden_down = self.descendants(person_id) - in_window
            if hidden_down and set(self.children_ids(person_id)) - in_window:
                window.more_down[person_id] = len(hidden_down)
        return window


def clamp_window(value: int) -> int:
    return max(0, min(MAX_WINDOW, value))


__all__ = [
    "CHILD_RELATIONS",
    "FAMILY_KINDS",
    "MAX_WINDOW",
    "SIBLING_KINDS",
    "ChildLink",
    "FamilyGraph",
    "FamilyNode",
    "Parent",
    "Sibling",
    "Window",
]
