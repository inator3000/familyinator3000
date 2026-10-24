"""Kinship: what one person is to another, the coefficient of relationship and
the chain the name describes. Pure: works on ``FamilyGraph`` plus each person's
sex and each family's kind and ending.

Names read "X is H's {name}", in lower case, from the closest relationship. The
search finds a ``Term`` (which relationship, with the sexes and the line it needs);
a namer turns it into words: ``name_en`` here, ``kinship_uk.name_uk`` in Ukrainian.
The relationships:

1. blood and legal relatives through the nearest common ancestor in the parent
   graph (``birth`` / ``unknown`` links are blood, ``adopted`` / ``foster`` legal);
2. partners;
3. step relatives, one hop, from the partnerships: a parent's partner who is no
   parent, a partner's child who is not one's own, and their children;
4. in-laws, exactly one partner hop at either end;
5. anyone else connected: "relative by marriage".

The closest is the shortest chain; on a tie blood, then step, then in-law, then
by marriage, and fewer ``half``. The coefficient is 2φ on the birth graph,
whatever the name says.
"""

from __future__ import annotations

import heapq
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import pairwise
from uuid import UUID

from app.domain.graph import FamilyGraph

# Child links make a line of descent; the legal ones carry a mark.
LINE_RELATIONS = ("birth", "unknown", "adopted", "foster")
BIRTH_RELATIONS = ("birth", "unknown")
ADOPTED, FOSTER = 1, 2
LEGAL_MARK = {"adopted": ADOPTED, "foster": FOSTER}
BY_MARRIAGE = "relative by marriage"

# (male, female, any other sex)
WORDS: dict[str, tuple[str, str, str]] = {
    "parent": ("father", "mother", "parent"),
    "child": ("son", "daughter", "child"),
    "sibling": ("brother", "sister", "sibling"),
    "grandparent": ("grandfather", "grandmother", "grandparent"),
    "grandchild": ("grandson", "granddaughter", "grandchild"),
    "pibling": ("uncle", "aunt", "aunt or uncle"),
    "nibling": ("nephew", "niece", "niece or nephew"),
    "spouse": ("husband", "wife", "spouse"),
    "partner": ("partner", "partner", "partner"),
    "parent_in_law": ("father-in-law", "mother-in-law", "parent-in-law"),
    "child_in_law": ("son-in-law", "daughter-in-law", "child-in-law"),
    "sibling_in_law": ("brother-in-law", "sister-in-law", "sibling-in-law"),
    "step_parent": ("stepfather", "stepmother", "step-parent"),
    "step_child": ("stepson", "stepdaughter", "stepchild"),
    "step_sibling": ("stepbrother", "stepsister", "stepsibling"),
}
COUSIN_DEGREES = {1: "first", 2: "second", 3: "third"}
REMOVED = {1: "once", 2: "twice"}

# Tie order between relationships of the same length (rule 6).
BLOOD, PARTNER, STEP, IN_LAW, MARRIAGE = range(5)


# -- terms ------------------------------------------------------------------------
# What a relationship is, before any words: the namers read only these.


@dataclass(frozen=True)
class LineTerm:
    """A blood or legal relative: ``b`` generations below the common ancestor, H
    ``a``. ``apex_sex`` is the common ancestor's sex on a ``half`` line."""

    a: int
    b: int
    half: bool
    kinds: int
    sex: str | None
    apex_sex: str | None = None


@dataclass(frozen=True)
class PartnerTerm:
    married: bool
    ended: bool
    sex: str | None


@dataclass(frozen=True)
class StepTerm:
    role: str  # step_parent, step_child or step_sibling
    sex: str | None


@dataclass(frozen=True)
class PartnerKinTerm:
    """A blood or legal relative of H's partner: ``line`` from the partner."""

    partner: PartnerTerm
    line: LineTerm


@dataclass(frozen=True)
class KinPartnerTerm:
    """The partner of one of H's blood or legal relatives (``relative``)."""

    relative: LineTerm
    partner: PartnerTerm


@dataclass(frozen=True)
class ByMarriageTerm:
    sex: str | None


Term = LineTerm | PartnerTerm | StepTerm | PartnerKinTerm | KinPartnerTerm | ByMarriageTerm
Namer = Callable[[Term], str]


@dataclass(frozen=True)
class Kinship:
    name: str
    # 2φ; None when it cannot be computed (a loop in the parent records).
    coefficient: Fraction | None = Fraction(0)

    @property
    def blood(self) -> bool:
        return bool(self.coefficient)


@dataclass(frozen=True)
class PathLink:
    from_id: UUID
    to_id: UUID
    kind: str  # what ``to_id`` is of ``from_id``: parent, child or partner
    family_id: UUID


@dataclass(frozen=True)
class KinPath:
    kinship: Kinship | None
    people: list[UUID] = field(default_factory=list)
    links: list[PathLink] = field(default_factory=list)
    # The other partner at each turn from a parent down to another child: the
    # parents both children share besides the one the chain runs through.
    turn_partners: list[UUID] = field(default_factory=list)


# -- words -----------------------------------------------------------------------


def ordinal(number: int) -> str:
    if 11 <= number % 100 <= 13:
        return f"{number}th"
    return f"{number}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(number % 10, 'th') }"


def greats(count: int) -> str:
    """Up to two are spelled out, from three on an ordinal."""

    if count <= 0:
        return ""
    if count <= 2:
        return "great-" * count
    return f"{ordinal(count)} great-"


def word(role: str, sex: str | None) -> str:
    male, female, other = WORDS[role]
    return male if sex == "male" else female if sex == "female" else other


def with_half(name: str) -> str:
    first = name.split(" ", 1)[0]
    if "-" in first or first[0].isdigit() or first in COUSIN_DEGREES.values():
        return f"half {name}"
    return f"half-{name}"


def line_name(a: int, b: int, sex: str | None) -> str:
    """X is ``b`` generations below the common ancestor, H ``a``."""

    if b == 0:
        if a == 1:
            return word("parent", sex)
        return greats(a - 2) + word("grandparent", sex)
    if a == 0:
        if b == 1:
            return word("child", sex)
        return greats(b - 2) + word("grandchild", sex)
    if a == 1 and b == 1:
        return word("sibling", sex)
    if b == 1:
        return greats(a - 2) + word("pibling", sex)
    if a == 1:
        return greats(b - 2) + word("nibling", sex)
    degree = min(a, b) - 1
    removed = abs(a - b)
    name = f"{COUSIN_DEGREES.get(degree) or ordinal(degree)} cousin"
    if removed:
        name += f" {REMOVED.get(removed) or f'{removed} times'} removed"
    return name


@dataclass(frozen=True)
class _LineName:
    """A blood or legal relationship: the name and the suffix that follows any
    possessive built on it ("first cousin's husband (adoptive)")."""

    core: str
    suffix: str = ""

    @property
    def text(self) -> str:
        return self.core + self.suffix


def _legal_word(kinds: int) -> str:
    return "adoptive" if kinds & ADOPTED else "foster"


def describe_line(a: int, b: int, half: bool, kinds: int, sex: str | None) -> _LineName:
    if kinds and a + b == 1:
        legal = _legal_word(kinds)
        if b == 0:
            return _LineName(f"{legal} {word('parent', sex)}")
        return _LineName(f"{'adopted' if kinds & ADOPTED else 'foster'} {word('child', sex)}")
    if kinds and a == 1 and b == 1:
        return _LineName(f"{_legal_word(kinds)} {word('sibling', sex)}")
    core = line_name(a, b, sex)
    if half and a >= 1 and b >= 1:
        core = with_half(core)
    return _LineName(core, f" ({_legal_word(kinds)})" if kinds else "")


def _partner_word(term: PartnerTerm) -> str:
    name = word("spouse" if term.married else "partner", term.sex)
    return f"ex-{name}" if term.ended else name


def _describe(term: LineTerm) -> _LineName:
    return describe_line(term.a, term.b, term.half, term.kinds, term.sex)


def name_en(term: Term) -> str:
    """The English name: "great-uncle", "wife's first cousin"."""

    if isinstance(term, LineTerm):
        return _describe(term).text
    if isinstance(term, PartnerTerm):
        return _partner_word(term)
    if isinstance(term, StepTerm):
        return word(term.role, term.sex)
    if isinstance(term, PartnerKinTerm):
        line = term.line
        if not term.partner.ended and not line.kinds and (line.a, line.b) == (1, 0):
            return word("parent_in_law", line.sex)
        if not term.partner.ended and not line.kinds and (line.a, line.b) == (1, 1):
            return _sibling_in_law(line.half, line.sex)
        return f"{_partner_word(term.partner)}'s {_describe(line).text}"
    if isinstance(term, KinPartnerTerm):
        line = term.relative
        sex = term.partner.sex
        plain = not term.partner.ended and not line.kinds
        if plain and (line.a, line.b) == (0, 1):
            return word("child_in_law", sex)
        if plain and (line.a, line.b) == (1, 1):
            return _sibling_in_law(line.half, sex)
        if plain and line.b == 1 and line.a >= 2:
            core = greats(line.a - 2) + word("pibling", sex)
            return f"{with_half(core) if line.half else core} by marriage"
        relative = _describe(line)
        return f"{relative.core}'s {_partner_word(term.partner)}{relative.suffix}"
    return BY_MARRIAGE


def _sibling_in_law(half: bool, sex: str | None) -> str:
    name = word("sibling_in_law", sex)
    return f"half-{name}" if half else name


# -- the search ------------------------------------------------------------------

UP, DOWN = 0, 1
Chain = tuple[tuple[UUID, UUID | None, str | None], ...]
# (length, legal, half, a): the order rule 1 and rule 6 pick a line by.
Key = tuple[int, int, int, int]
State = tuple[UUID, int]


@dataclass(frozen=True)
class _Reach:
    key: Key
    kinds: int
    pred: State | None
    family_id: UUID | None
    # The child of this person on the start's side (an UP state's line).
    below: UUID | None


@dataclass(frozen=True)
class _Line:
    """The best blood or legal line from the start to one person."""

    a: int
    b: int
    half: bool
    kinds: int
    state: State

    @property
    def length(self) -> int:
        return self.a + self.b


@dataclass(frozen=True)
class _Candidate:
    length: int
    rank: int
    half: bool
    term: Term
    # Builds the chain on demand: (person, family joining it to the previous one,
    # what it is of the previous one), the start first.
    chain: Callable[[], Chain]

    @property
    def order(self) -> tuple[int, int, int]:
        return (self.length, self.rank, int(self.half))


class _Search:
    """Rule 1 from one start: the nearest common ancestor of the start and each
    person, over parent links that make a line."""

    def __init__(self, engine: KinshipEngine, start: UUID) -> None:
        self.engine = engine
        self.start = start
        self.reach: dict[State, _Reach] = {}
        self.lines: dict[UUID, _Line] = {}
        self._run()

    def _run(self) -> None:
        engine = self.engine
        start_state = (self.start, UP)
        reach = self.reach
        reach[start_state] = _Reach((0, 0, 0, 0), 0, None, None, None)
        heap: list[tuple[Key, int, State]] = [((0, 0, 0, 0), 0, start_state)]
        settled: set[State] = set()
        counter = 0

        def offer(state: State, key: Key, kinds: int, pred: State, family_id, below) -> None:
            nonlocal counter
            known = reach.get(state)
            if known is not None and known.key <= key:
                return
            reach[state] = _Reach(key, kinds, pred, family_id, below)
            counter += 1
            heapq.heappush(heap, (key, counter, state))

        while heap:
            key, _, state = heapq.heappop(heap)
            if state in settled:
                continue
            settled.add(state)
            here = reach[state]
            person_id, phase = state
            length, _legal, half, a = key
            if phase == UP:
                for parent_id, family_id, relation in engine.line_parents(person_id):
                    kinds = here.kinds | LEGAL_MARK.get(relation, 0)
                    offer(
                        (parent_id, UP),
                        (length + 1, int(bool(kinds)), 0, a + 1),
                        kinds,
                        state,
                        family_id,
                        person_id,
                    )
            for child_id, family_id, relation in engine.line_children(person_id):
                if phase == UP:
                    if child_id == here.below:
                        continue
                    turn_half = a >= 1 and engine.half(here.below, child_id, person_id)
                    child_half = int(turn_half)
                else:
                    child_half = half
                kinds = here.kinds | LEGAL_MARK.get(relation, 0)
                offer(
                    (child_id, DOWN),
                    (length + 1, int(bool(kinds)), child_half, a),
                    kinds,
                    state,
                    family_id,
                    None,
                )

        for (person_id, phase), found in reach.items():
            if person_id == self.start:
                continue
            length, _legal, half, a = found.key
            line = _Line(a, length - a, bool(half), found.kinds, (person_id, phase))
            known = self.lines.get(person_id)
            if known is None or reach[known.state].key > found.key:
                self.lines[person_id] = line

    def term(self, person_id: UUID, sex: str | None) -> LineTerm:
        line = self.lines[person_id]
        apex_sex = None
        if line.half:
            # Back down the line to its top: the common ancestor, where it turned.
            state = line.state
            while state[1] == DOWN:
                pred = self.reach[state].pred
                assert pred is not None
                state = pred
            apex_sex = self.engine.sex.get(state[0])
        return LineTerm(line.a, line.b, line.half, line.kinds, sex, apex_sex)

    def chain(self, person_id: UUID) -> Chain:
        line = self.lines[person_id]
        steps = []
        state: State | None = line.state
        while state is not None:
            found = self.reach[state]
            steps.append((state, found.family_id))
            state = found.pred
        steps.reverse()
        return ((self.start, None, None),) + tuple(
            (person, family_id, "parent" if phase == UP else "child")
            for (person, phase), family_id in steps[1:]
        )


class KinshipEngine:
    def __init__(
        self,
        graph: FamilyGraph,
        sex: Mapping[UUID, str],
        family_kinds: Mapping[UUID, str],
        ended: Iterable[UUID] = (),
    ) -> None:
        self.graph = graph
        self.sex = sex
        self.family_kinds = family_kinds
        self.ended = set(ended)
        self._line_parents: dict[UUID, list[tuple[UUID, UUID, str]]] = {}
        self._line_children: dict[UUID, list[tuple[UUID, UUID, str]]] = {}
        self._birth: _BirthGraph | None = None

    # -- graph views ---------------------------------------------------------------

    def line_parents(self, person_id: UUID) -> list[tuple[UUID, UUID, str]]:
        found = self._line_parents.get(person_id)
        if found is None:
            found = [
                (parent.person_id, parent.family_id, parent.relation)
                for parent in self.graph.parents(person_id)
                if parent.relation in LINE_RELATIONS
            ]
            self._line_parents[person_id] = found
        return found

    def line_children(self, person_id: UUID) -> list[tuple[UUID, UUID, str]]:
        found = self._line_children.get(person_id)
        if found is None:
            found = []
            for family in self.graph.partner_families(person_id):
                slot = family.slot_of(person_id) or 1
                for link in sorted(family.children, key=lambda link: link.position):
                    relation = link.relation_to(slot)
                    if relation in LINE_RELATIONS:
                        found.append((link.child_id, family.id, relation))
            self._line_children[person_id] = found
        return found

    def half(self, one: UUID | None, other: UUID, ancestor: UUID) -> bool:
        """Whether two children of ``ancestor`` share only that one parent."""

        if one is None:
            return False
        shared = {p for p, _, _ in self.line_parents(one)} & {
            p for p, _, _ in self.line_parents(other)
        }
        if len(shared) >= 2:
            return False
        # Children of one family whose other parent is not recorded are full siblings.
        for family in self.graph.partner_families(ancestor):
            if len(family.partners) < 2:
                children = {link.child_id for link in family.children}
                if one in children and other in children:
                    return False
        return True

    def _partner_term(self, family_id: UUID, person_id: UUID) -> PartnerTerm:
        kind = self.family_kinds.get(family_id, "unknown")
        return PartnerTerm(kind == "married", family_id in self.ended, self.sex.get(person_id))

    def _partners(self, person_id: UUID) -> list[tuple[UUID, UUID]]:
        """(partner, family): an ongoing family before an ended one, later first."""

        found: dict[UUID, UUID] = {}
        families = sorted(
            self.graph.partner_families(person_id),
            key=lambda family: (family.id in self.ended, -family.order),
        )
        for family in families:
            other = family.other_partner(person_id)
            if other is not None and other not in found:
                found[other] = family.id
        return list(found.items())

    # -- coefficient --------------------------------------------------------------

    def coefficient(self, home: UUID, other: UUID) -> Fraction | None:
        if self._birth is None:
            self._birth = _BirthGraph(self.graph)
        return self._birth.coefficient(home, other)

    # -- relationships --------------------------------------------------------------

    def _candidates(self, start: UUID) -> dict[UUID, _Candidate]:
        best: dict[UUID, _Candidate] = {}

        def offer(person_id: UUID, candidate: _Candidate) -> None:
            if person_id == start:
                return
            known = best.get(person_id)
            if known is None or candidate.order < known.order:
                best[person_id] = candidate

        # 1. Blood and legal relatives.
        search = _Search(self, start)
        for person_id, line in search.lines.items():
            offer(
                person_id,
                _Candidate(
                    line.length,
                    BLOOD,
                    line.half,
                    search.term(person_id, self.sex.get(person_id)),
                    lambda person_id=person_id: search.chain(person_id),
                ),
            )

        # 2. Partners.
        partners = self._partners(start)
        for partner_id, family_id in partners:
            offer(
                partner_id,
                _Candidate(
                    1,
                    PARTNER,
                    False,
                    self._partner_term(family_id, partner_id),
                    lambda partner_id=partner_id, family_id=family_id: (
                        (start, None, None),
                        (partner_id, family_id, "partner"),
                    ),
                ),
            )

        # 3. Step relatives.
        for person_id, candidate in self._step(start).items():
            offer(person_id, candidate)

        # 4. In-laws: the partner's blood relatives ...
        for partner_id, family_id in partners:
            partner = self._partner_term(family_id, partner_id)
            their = _Search(self, partner_id)
            through = ((start, None, None), (partner_id, family_id, "partner"))
            for person_id, line in their.lines.items():
                if person_id == start:
                    continue
                offer(
                    person_id,
                    _Candidate(
                        line.length + 1,
                        IN_LAW,
                        line.half,
                        PartnerKinTerm(partner, their.term(person_id, self.sex.get(person_id))),
                        lambda person_id=person_id, their=their, through=through: (
                            through + their.chain(person_id)[1:]
                        ),
                    ),
                )
        # ... and the partners of the start's own blood relatives.
        for relative_id, line in search.lines.items():
            relative_partners = self._partners(relative_id)
            if not relative_partners:
                continue
            relative = search.term(relative_id, self.sex.get(relative_id))
            for person_id, family_id in relative_partners:
                if person_id == start:
                    continue
                offer(
                    person_id,
                    _Candidate(
                        line.length + 1,
                        IN_LAW,
                        line.half,
                        KinPartnerTerm(relative, self._partner_term(family_id, person_id)),
                        lambda relative_id=relative_id, person_id=person_id, family_id=family_id: (
                            search.chain(relative_id) + ((person_id, family_id, "partner"),)
                        ),
                    ),
                )

        # 5. Anyone else connected.
        steps = self._connected(start)

        def chain_to(person_id: UUID) -> Chain:
            found = []
            current: UUID | None = person_id
            while current is not None:
                previous, family_id, kind, _length = steps[current]
                found.append((current, family_id, kind))
                current = previous
            return tuple(reversed(found))

        for person_id, (_previous, _family, _kind, length) in steps.items():
            if person_id not in best:
                offer(
                    person_id,
                    _Candidate(
                        length,
                        MARRIAGE,
                        False,
                        ByMarriageTerm(self.sex.get(person_id)),
                        lambda person_id=person_id: chain_to(person_id),
                    ),
                )
        return best

    def _step(self, start: UUID) -> dict[UUID, _Candidate]:
        graph = self.graph
        found: dict[UUID, _Candidate] = {}

        def offer(person_id: UUID, role: str, chain) -> None:
            if person_id == start:
                return
            steps = tuple(chain)
            candidate = _Candidate(
                len(steps) - 1, STEP, False, StepTerm(role, self.sex.get(person_id)), lambda: steps
            )
            known = found.get(person_id)
            if known is None or candidate.order < known.order:
                found[person_id] = candidate

        origin = (start, None, None)
        parent_ids = graph.parent_ids(start)
        # Step-parents: a parent's partner who is no parent.
        step_parents: list[tuple[UUID, list]] = []
        for parent in graph.parents(start):
            for partner_id, family_id in self._partners(parent.person_id):
                if partner_id in parent_ids or partner_id == start:
                    continue
                step_parents.append(
                    (
                        partner_id,
                        [
                            origin,
                            (parent.person_id, parent.family_id, "parent"),
                            (partner_id, family_id, "partner"),
                        ],
                    )
                )
        for person_id, chain in step_parents:
            offer(person_id, "step_parent", chain)

        # Stepchildren: a partner's child who is not the start's.
        own_children = set(graph.children_ids(start))
        for partner_id, family_id in self._partners(start):
            for child_id, child_family, _relation in self.line_children(partner_id):
                if child_id in own_children:
                    continue
                offer(
                    child_id,
                    "step_child",
                    [origin, (partner_id, family_id, "partner"), (child_id, child_family, "child")],
                )

        # Stepsiblings: a step-parent's child who shares no parent with the start.
        own_parents = graph.parent_ids(start)
        for step_parent, chain in step_parents:
            for child_id, child_family, _relation in self.line_children(step_parent):
                if child_id == start or graph.parent_ids(child_id) & own_parents:
                    continue
                offer(child_id, "step_sibling", [*chain, (child_id, child_family, "child")])
        return found

    def _connected(
        self, start: UUID
    ) -> dict[UUID, tuple[UUID | None, UUID | None, str | None, int]]:
        """Everyone reached over parent, child and partner links, the start
        included: (the previous person, the family joining them, what this one
        is of the previous, the length). The shortest chain; on a tie the first
        found (parents, then children, then partners, in the records' order)."""

        graph = self.graph
        steps: dict[UUID, tuple[UUID | None, UUID | None, str | None, int]] = {
            start: (None, None, None, 0)
        }
        queue = deque([start])
        while queue:
            current = queue.popleft()
            near: list[tuple[UUID, UUID, str]] = [
                (parent.person_id, parent.family_id, "parent") for parent in graph.parents(current)
            ]
            for family in graph.partner_families(current):
                near.extend(
                    (link.child_id, family.id, "child")
                    for link in sorted(family.children, key=lambda link: link.position)
                )
            near.extend((pid, fid, "partner") for pid, fid in self._partners(current))
            length = steps[current][3] + 1
            for other, family_id, kind in near:
                if other not in steps:
                    steps[other] = (current, family_id, kind, length)
                    queue.append(other)
        return steps

    def relations(
        self, home: UUID, others: Iterable[UUID], namer: Namer = name_en
    ) -> dict[UUID, Kinship | None]:
        candidates = self._candidates(home)
        found: dict[UUID, Kinship | None] = {}
        for other in others:
            candidate = candidates.get(other)
            found[other] = (
                None
                if candidate is None
                else Kinship(namer(candidate.term), self.coefficient(home, other))
            )
        return found

    def relation(self, home: UUID, other: UUID, namer: Namer = name_en) -> Kinship | None:
        return self.relations(home, [other], namer)[other]

    def closeness(self, home: UUID) -> dict[UUID, tuple[int, int]]:
        """``(group, distance)`` for everyone connected to ``home``, nearest first.

        Group 0: ``home`` at 0, the relatives the names read as blood or legal
        lines (half-siblings too) by the line's length, and ``home``'s own
        partners at 1. Group 1: everyone else connected, whom the names read
        through a marriage (step relatives, in-laws, relatives by marriage), by
        ``FamilyGraph.kin_distances``. People not reached are left out.
        """

        found = {home: (0, 0)}
        candidates = self._candidates(home)
        for person_id, candidate in candidates.items():
            if candidate.rank in (BLOOD, PARTNER):
                found[person_id] = (0, candidate.length)
        for person_id, steps in self.graph.kin_distances(home).items():
            found.setdefault(person_id, (1, steps))
        return found

    def path(self, start: UUID, end: UUID, namer: Namer = name_en) -> KinPath:
        if start == end:
            return KinPath(None, [start], [])
        candidate = self._candidates(start).get(end)
        if candidate is None:
            return KinPath(None)
        chain = candidate.chain()
        people = [person for person, _, _ in chain]
        links = [
            PathLink(previous[0], person, kind, family_id)
            for previous, (person, family_id, kind) in pairwise(chain)
            if family_id is not None and kind is not None
        ]
        return KinPath(
            Kinship(namer(candidate.term), self.coefficient(start, end)),
            people,
            links,
            self._turn_partners(people, links),
        )

    def _turn_partners(self, people: list[UUID], links: list[PathLink]) -> list[UUID]:
        """At each ``x → p → y`` turn (a parent, then another child of it), the line
        parents ``x`` and ``y`` share besides ``p``: full siblings below a couple give
        the other partner, half siblings nothing."""

        on_chain = set(people)
        found: list[UUID] = []
        for up, down in pairwise(links):
            if up.kind != "parent" or down.kind != "child":
                continue
            other_side = {parent for parent, _, _ in self.line_parents(down.to_id)}
            for parent, _, _ in self.line_parents(up.from_id):
                if parent in other_side and parent not in on_chain and parent not in found:
                    found.append(parent)
        return found


class _BirthGraph:
    """φ on the birth parent graph (``birth`` / ``unknown`` links), exact. People
    on a loop of parent records, and everyone descending from one, have none.

    People are numbered in Kahn's order, so a parent always comes before its
    child, and φ is kept as an integer scaled by ``2**shift``: every φ here is a
    dyadic fraction whose denominator divides ``2**(depth(x) + depth(y) + 1)``,
    so the halvings are exact."""

    def __init__(self, graph: FamilyGraph) -> None:
        people = graph.people()
        birth: dict[UUID, list[UUID]] = {}
        children: dict[UUID, list[UUID]] = {}
        for person_id in people:
            seen: dict[UUID, None] = {}
            for parent in graph.parents(person_id):
                if parent.relation in BIRTH_RELATIONS:
                    seen.setdefault(parent.person_id, None)
            birth[person_id] = list(seen)
            for parent_id in seen:
                children.setdefault(parent_id, []).append(person_id)
        self.people = people
        # Kahn's order: whoever it never reaches sits on or below a loop.
        waiting = {pid: len(birth[pid]) for pid in people}
        queue = deque(sorted((pid for pid, count in waiting.items() if not count), key=str))
        self.index: dict[UUID, int] = {}
        self.parents: list[tuple[int, ...]] = []
        # Founders above each person, as bits: sharing one is sharing an ancestor.
        self.founders: list[int] = []
        depth: list[int] = []
        while queue:
            person_id = queue.popleft()
            parents = tuple(self.index[p] for p in birth[person_id])
            self.index[person_id] = len(self.parents)
            self.parents.append(parents)
            if parents:
                mask = 0
                for p in parents:
                    mask |= self.founders[p]
                self.founders.append(mask)
                depth.append(1 + max(depth[p] for p in parents))
            else:
                self.founders.append(1 << len(self.founders))
                depth.append(0)
            for child_id in children.get(person_id, ()):
                waiting[child_id] -= 1
                if not waiting[child_id]:
                    queue.append(child_id)
        self.shift = 2 * max(depth, default=0) + 2
        self.one = 1 << self.shift
        self.size = len(self.parents)
        self._pairs: dict[int, int] = {}
        self._rows: dict[int, tuple[set[int], dict[int, int]]] = {}

    def coefficient(self, one: UUID, other: UUID) -> Fraction | None:
        if any(pid in self.people and pid not in self.index for pid in (one, other)):
            return None  # on or below a loop of parent records
        if one not in self.index or other not in self.index:
            return Fraction(0)  # someone in no family at all
        return Fraction(2 * self._row(self.index[one], self.index[other]), self.one)

    def _row(self, source: int, target: int) -> int:
        """φ(source, ·), memoized per source: someone who is not an ancestor of the
        source expands into their parents, ½ Σ φ(source, parent)."""

        row = self._rows.get(source)
        if row is None:
            ancestry = {source}
            stack = [source]
            while stack:
                for parent in self.parents[stack.pop()]:
                    if parent not in ancestry:
                        ancestry.add(parent)
                        stack.append(parent)
            row = (ancestry, {})
            self._rows[source] = row
        ancestry, values = row
        founders = self.founders[source]
        parents = self.parents
        stack = [target]
        while stack:
            person = stack[-1]
            if person in values:
                stack.pop()
                continue
            if not self.founders[person] & founders:
                values[person] = 0
            elif person in ancestry:
                values[person] = self._phi(source, person)
            else:
                missing = [p for p in parents[person] if p not in values]
                if missing:
                    stack.extend(missing)
                    continue
                values[person] = sum(values[p] for p in parents[person]) >> 1
            stack.pop()
        return values[target]

    def _known(self, one: int, other: int) -> int | None:
        if one != other and not self.founders[one] & self.founders[other]:
            return 0
        if one > other:
            one, other = other, one
        return self._pairs.get(one * self.size + other)

    def _phi(self, first: int, second: int) -> int:
        """φ of two people, expanding the later-numbered one (never an ancestor of
        the other); iterative, so a deep pedigree cannot exhaust the stack."""

        found = self._known(first, second)
        if found is not None:
            return found
        parents = self.parents
        founders = self.founders
        pairs = self._pairs
        size = self.size
        half_one = self.one >> 1
        stack = [(first, second) if first <= second else (second, first)]
        while stack:
            one, other = stack[-1]
            key = one * size + other
            if key in pairs:
                stack.pop()
                continue
            if one == other:
                own = parents[one]
                if len(own) == 2:
                    inbred = self._known(own[0], own[1])
                    if inbred is None:
                        stack.append((own[0], own[1]) if own[0] <= own[1] else (own[1], own[0]))
                        continue
                    pairs[key] = (self.one + inbred) >> 1
                else:
                    pairs[key] = half_one
                stack.pop()
                continue
            total = 0
            missing = None
            mask = founders[one]
            for parent in parents[other]:
                if not mask & founders[parent]:
                    continue
                pair = (one, parent) if one <= parent else (parent, one)
                value = pairs.get(pair[0] * size + pair[1])
                if value is None:
                    missing = pair
                    break
                total += value
            if missing is not None:
                stack.append(missing)
                continue
            pairs[key] = total >> 1
            stack.pop()
        return pairs[(min(first, second)) * size + max(first, second)]


__all__ = [
    "BY_MARRIAGE",
    "ByMarriageTerm",
    "KinPartnerTerm",
    "KinPath",
    "Kinship",
    "KinshipEngine",
    "LineTerm",
    "Namer",
    "PartnerKinTerm",
    "PartnerTerm",
    "PathLink",
    "StepTerm",
    "Term",
    "name_en",
    "ordinal",
]
