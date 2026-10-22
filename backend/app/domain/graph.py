"""The family graph: families (unions) with up to two partners and children.

A person can be a partner in several families and a child in several (birth
and adoptive), so this is a graph, not a tree. Half- and step-relatives fall
out of it: a child link says how a child belongs to its own parents, and a
step-parent is a parent's partner who is not the child's parent, never a link. Pure: the application layer loads the rows into ``FamilyGraph``.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from uuid import UUID

CHILD_RELATIONS = ("birth", "adopted", "foster", "unknown")
FAMILY_KINDS = ("married", "partners", "unknown")
SIBLING_KINDS = ("full", "half", "step", "adoptive")
MAX_WINDOW = 8
# Which relatives the tree shows (the user's tree setting), widest last.
TREE_MODES = ("direct", "direct_siblings", "blood", "all")
# The family card's window on a person's page and Home (not a tree setting).
FAMILY_SCOPE = "family"
# A window stops at this many people: ``all`` keeps the nearest, the other tree modes
# drop whole outer generations; fewer generations show everyone.
WINDOW_CAP = 600


def shown_kind(stored: str, has_marriage: bool) -> str:
    """The kind a family is shown and named as: an ``unknown`` family with a marriage
    event, dated or not, counts as married (as a GEDCOM import stores it); ``married``
    and ``partners`` stay as stored. The stored kind itself never changes."""

    return "married" if stored == "unknown" and has_marriage else stored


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
    # The people this mode reaches inside the generation window, before the cap.
    total: int = 0
    # The generations the window reaches each way: the bounds asked for, nearer when
    # the cap dropped outer generations; None is no bound.
    up: int | None = None
    down: int | None = None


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

    def missing_parents(self, person_id: UUID) -> tuple[FamilyNode | None, int]:
        """The birth family and how many parents it lacks (0, 1 or 2): every
        partner fills a slot, whatever their relation to the person; no birth
        family lacks both. The one rule behind every missing-parents count."""

        family = self.birth_family(person_id)
        return family, 2 - len(family.partners) if family is not None else 2

    def family_for_parent(self, person_id: UUID, relation: str) -> FamilyNode | None:
        """Where a new parent of ``person_id`` goes: a birth parent into the
        birth family; an adoptive, foster or unknown one into a family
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

    def people(self) -> set[UUID]:
        """Everyone who is a partner or a child in some family."""

        return set(self._child_of) | set(self._partner_in)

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

    def step_parents(self, person_id: UUID) -> list[tuple[UUID, UUID, UUID]]:
        """``(step-parent, parent, family)``: each partner of the person's parents
        who is not their parent, with the family of that couple; in the order of
        the parents, a step-parent once."""

        parents = self.parent_ids(person_id)
        found: dict[UUID, tuple[UUID, UUID, UUID]] = {}
        for parent in self.parents(person_id):
            for family in self.partner_families(parent.person_id):
                other = family.other_partner(parent.person_id)
                if other is None or other == person_id or other in parents or other in found:
                    continue
                found[other] = (other, parent.person_id, family.id)
        return list(found.values())

    def stepchildren(self, person_id: UUID, family_id: UUID) -> list[tuple[UUID, UUID]]:
        """``(child, family)``: the children of the person's partner in
        ``family_id`` from the partner's other families who are not the person's
        own children, in birth order."""

        partner = self.families[family_id].other_partner(person_id)
        if partner is None:
            return []
        own = set(self.children_ids(person_id))
        found: dict[UUID, tuple[UUID, UUID]] = {}
        for family in self.partner_families(partner):
            if family.id == family_id:
                continue
            for link in sorted(family.children, key=lambda link: link.position):
                child = link.child_id
                if child in own or child == person_id or child in found:
                    continue
                found[child] = (child, family.id)
        return list(found.values())

    def kin_distances(self, person_id: UUID) -> dict[UUID, int]:
        """Steps from ``person_id`` to everyone connected, the person at 0.

        One step is everyone sharing a family with a person (parents, partners,
        children, the family's other children) and every sibling ``siblings``
        names, so half- and step-siblings from a parent's other families are one
        step too. Grandparents, aunts and uncles, nephews and nieces, grandchildren
        and in-laws come at two, cousins at three. People not reached are left out.
        """

        distances = {person_id: 0}
        queue = deque([person_id])
        while queue:
            current = queue.popleft()
            step = distances[current] + 1
            near: list[UUID] = []
            for family in (*self.child_families(current), *self.partner_families(current)):
                near.extend(family.partners)
                near.extend(link.child_id for link in family.children)
            near.extend(sibling.person_id for sibling in self.siblings(current))
            for other in near:
                if other not in distances:
                    distances[other] = step
                    queue.append(other)
        return distances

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

    def window(
        self,
        focus: UUID,
        up: int | None,
        down: int | None,
        mode: str = "direct",
        cap: int = WINDOW_CAP,
    ) -> Window:
        """The people and families around ``focus`` for one of ``TREE_MODES``,
        generations ``-up`` (ancestors) to ``down`` relative to the focus; ``None``
        is no bound that way:

        - ``direct``: the focus with its partners, its ancestors and its
          descendants; a descendant's partner only as the co-parent of a
          family with children, so every child hangs from its couple.
        - ``direct_siblings``: ``direct`` plus the siblings of the focus and of
          every ancestor whose parents are in the window: the other children
          of their parents' families and the birth children of a parent's
          other families (half-siblings) with that family's other partner.
        - ``blood``: ``direct_siblings`` plus everyone descending by birth from
          an ancestor in the window (cousins, nephews, great-aunts' lines),
          with the co-parents.
        - ``all``: everyone reached from the focus through any partner, parent
          or child link without leaving the window (partners' families,
          in-laws, step relatives), nearest first, at most ``cap`` people.

        The other tree modes keep at most ``cap`` people too, by dropping whole
        outer generations (the farther side first, ancestors on a tie) until
        the rest fits; ``Window.up`` / ``down`` say where the cut fell.

        ``FAMILY_SCOPE`` (not a tree setting) is a person's family card: their
        families with partners and children, and their parents with every
        family of each parent (half- and step-siblings, a parent's other
        partners). Siblings' own families stay outside, so their "+N" counts
        their children.

        A person keeps the first generation they are reached at."""

        # Without a bound a walk stops where the family does: no line is longer
        # than the number of people in it.
        unbounded = len(self._child_of) + len(self._partner_in) + 1
        bound_up = unbounded if up is None else up
        bound_down = unbounded if down is None else down
        if mode == "all":
            window = self._connected_window(focus, bound_up, bound_down, cap)
        elif mode == FAMILY_SCOPE:
            window = self._family_window(focus, bound_up, bound_down)
        else:
            window = self._line_window(focus, bound_up, bound_down, mode)
            if len(window.generation) > cap:
                window = self._fit_generations(focus, window, mode, cap, up, down)
            else:
                window.up, window.down = up, down
        if mode in ("all", FAMILY_SCOPE):
            window.up, window.down = up, down
        self._mark_window(window, focus)
        return window

    def _fit_generations(
        self, focus: UUID, full: Window, mode: str, cap: int, up: int | None, down: int | None
    ) -> Window:
        """The widest window of whole generations with at most ``cap`` people: the
        outer generation of the farther side goes first (ancestors on a tie), one at
        a time, down to the focus's own generation. A side the cut left whole keeps
        the bound asked for."""

        reached_up = -min(full.generation.values())
        reached_down = max(full.generation.values())
        steps = [(reached_up, reached_down)]
        at_up, at_down = steps[0]
        while at_up or at_down:
            if at_up >= at_down:
                at_up -= 1
            else:
                at_down -= 1
            steps.append((at_up, at_down))
        # Each step shows a subset of the one before: the first that fits, by bisection.
        # ``best`` is always the window of ``steps[high]``; the last step stands even
        # when it does not fit (the focus's own generation is never dropped).
        low, high = 1, len(steps) - 1
        best = self._line_window(focus, *steps[high], mode)
        while low < high:
            middle = (low + high) // 2
            candidate = self._line_window(focus, *steps[middle], mode)
            if len(candidate.generation) <= cap:
                best, high = candidate, middle
            else:
                low = middle + 1
        cut_up, cut_down = steps[high]
        best.up = up if cut_up >= reached_up else cut_up
        best.down = down if cut_down >= reached_down else cut_down
        best.total = len(full.generation)
        return best

    def _line_window(self, focus: UUID, up: int, down: int, mode: str) -> Window:
        window = Window()
        generation = window.generation
        families: dict[UUID, None] = {}
        generation[focus] = 0

        def include(family: FamilyNode, level: int) -> None:
            families.setdefault(family.id, None)
            for partner_id in family.partners:
                generation.setdefault(partner_id, level)

        def descend(start: UUID, level: int, *, birth_only: bool) -> None:
            # A family comes with its co-parent when this walk has children in it;
            # the bottom row keeps the couple, its children are "+N".
            queue = deque([(start, level)])
            seen = {start}
            while queue:
                person_id, at = queue.popleft()
                for family in self.partner_families(person_id):
                    slot = family.slot_of(person_id)
                    children = [
                        link.child_id
                        for link in sorted(family.children, key=lambda link: link.position)
                        if not birth_only or link.relation_to(slot or 1) == "birth"
                    ]
                    if not children and person_id != focus:
                        continue
                    include(family, at)
                    if at >= down:
                        continue
                    for child_id in children:
                        generation.setdefault(child_id, at + 1)
                        if child_id not in seen:
                            seen.add(child_id)
                            queue.append((child_id, at + 1))

        for family in self.partner_families(focus):
            include(family, 0)

        # Up: the focus's ancestors, each parent family with both partners.
        line: list[tuple[UUID, int]] = []
        queue = deque([(focus, 0)])
        seen = {focus}
        while queue:
            person_id, level = queue.popleft()
            line.append((person_id, level))
            if level <= -up:
                continue
            for family in self.child_families(person_id):
                include(family, level - 1)
                for parent_id in family.partners:
                    if parent_id not in seen:
                        seen.add(parent_id)
                        queue.append((parent_id, level - 1))

        descend(focus, 0, birth_only=False)
        if mode == "direct":
            return self._finish_window(window, families)

        # Siblings of the focus and of each ancestor whose parents are drawn.
        for person_id, level in line:
            if level <= -up:
                continue
            own = self.child_families(person_id)
            for family in own:
                for link in sorted(family.children, key=lambda link: link.position):
                    generation.setdefault(link.child_id, level)
            own_ids = {family.id for family in own}
            for parent_id in sorted(self.birth_parents(person_id), key=str):
                for family in self.partner_families(parent_id):
                    if family.id in own_ids:
                        continue
                    slot = family.slot_of(parent_id) or 1
                    half = [
                        link.child_id
                        for link in sorted(family.children, key=lambda link: link.position)
                        if link.relation_to(slot) == "birth"
                    ]
                    if half:
                        include(family, level - 1)
                        for child_id in half:
                            generation.setdefault(child_id, level)
        if mode == "blood":
            for person_id, level in line:
                if person_id != focus:
                    descend(person_id, level, birth_only=True)
        return self._finish_window(window, families)

    def _family_window(self, focus: UUID, up: int, down: int) -> Window:
        window = Window()
        generation = window.generation
        families: dict[UUID, None] = {}
        generation[focus] = 0

        def include(family: FamilyNode, level: int) -> None:
            families.setdefault(family.id, None)
            for partner_id in family.partners:
                generation.setdefault(partner_id, level)
            if level + 1 <= down:
                for link in sorted(family.children, key=lambda link: link.position):
                    generation.setdefault(link.child_id, level + 1)

        for family in self.partner_families(focus):
            include(family, 0)
        if up >= 1:
            for family in self.child_families(focus):
                include(family, -1)
                for parent_id in family.partners:
                    for other in self.partner_families(parent_id):
                        include(other, -1)
        return self._finish_window(window, families)

    def _connected_window(self, focus: UUID, up: int, down: int, cap: int) -> Window:
        generation: dict[UUID, int] = {focus: 0}
        families: dict[UUID, None] = {}
        queue = deque([focus])

        def reach(person_id: UUID, level: int) -> None:
            if person_id not in generation:
                generation[person_id] = level
                queue.append(person_id)

        while queue:
            person_id = queue.popleft()
            level = generation[person_id]
            for family in self.partner_families(person_id):
                families.setdefault(family.id, None)
                for partner_id in family.partners:
                    reach(partner_id, level)
                if level < down:
                    for link in sorted(family.children, key=lambda link: link.position):
                        reach(link.child_id, level + 1)
            if level > -up:
                for family in self.child_families(person_id):
                    families.setdefault(family.id, None)
                    for partner_id in family.partners:
                        reach(partner_id, level - 1)
                    for link in sorted(family.children, key=lambda link: link.position):
                        reach(link.child_id, level)

        total = len(generation)
        if total > cap:
            # The nearest ``cap`` people; a family stays only with all its
            # partners, and whoever that cuts off from the focus goes too.
            kept = set(list(generation)[:cap])
            nodes = [
                self.families[fid] for fid in families if set(self.families[fid].partners) <= kept
            ]
            connected = {focus}
            changed = True
            while changed:
                changed = False
                for family in nodes:
                    members = {
                        *family.partners,
                        *(link.child_id for link in family.children if link.child_id in kept),
                    }
                    if members & connected and not members <= connected:
                        connected |= members
                        changed = True
            generation = {pid: level for pid, level in generation.items() if pid in connected}
            families = {
                family.id: None
                for family in nodes
                if set(family.partners) <= connected
                and (family.partners or any(link.child_id in connected for link in family.children))
            }
        window = Window(generation=generation, total=total)
        return self._finish_window(window, families)

    @staticmethod
    def _finish_window(window: Window, families: dict[UUID, None]) -> Window:
        window.families = list(families)
        if not window.total:
            window.total = len(window.generation)
        return window

    def _mark_window(self, window: Window, focus: UUID) -> None:
        """``direct``: the focus, its partners and their ancestors in the
        window (the tree's "add parents" slots); hidden relatives per person."""

        in_window = set(window.generation)
        roots = [focus, *(pid for pid in self.partner_ids(focus) if pid in in_window)]
        window.direct.update(roots)
        queue = deque(roots)
        while queue:
            for parent_id in self.parent_ids(queue.popleft()):
                if parent_id in in_window and parent_id not in window.direct:
                    window.direct.add(parent_id)
                    queue.append(parent_id)
        for person_id in in_window:
            # The cheap test first: whole-graph walks only at the window's edge.
            if self.parent_ids(person_id) - in_window:
                hidden_up = self.ancestors(person_id) - in_window
                if hidden_up:
                    window.more_up[person_id] = len(hidden_up)
            if set(self.children_ids(person_id)) - in_window:
                hidden_down = self.descendants(person_id) - in_window
                if hidden_down:
                    window.more_down[person_id] = len(hidden_down)


def clamp_window(value: int) -> int:
    return max(0, min(MAX_WINDOW, value))


__all__ = [
    "CHILD_RELATIONS",
    "FAMILY_KINDS",
    "FAMILY_SCOPE",
    "MAX_WINDOW",
    "SIBLING_KINDS",
    "TREE_MODES",
    "WINDOW_CAP",
    "ChildLink",
    "FamilyGraph",
    "FamilyNode",
    "Parent",
    "Sibling",
    "Window",
]
