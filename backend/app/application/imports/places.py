"""GEDCOM place strings as the archive's places.

``Sorochyntsi, Lubny, Poltava, Ukraine`` is a chain from the smallest place
to the largest. It is matched from the top: a place without a parent named
"Ukraine", then one named "Poltava" that lies in it, and so on; any of a
place's names counts, case and accents as written. What does not match is
created under the last match, and reused by the rest of the import. The
event keeps the wording itself in ``place_text``.
"""

from __future__ import annotations

import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from inator_backend_kit import uuid7
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.gedcom.mapping import PlaceRef
from db.models import Place, PlaceName, PlaceParent, utc_now

_FORM_TYPES = {
    "country": "country",
    "state": "region",
    "province": "region",
    "region": "region",
    "oblast": "region",
    "gubernia": "region",
    "governorate": "region",
    "county": "district",
    "district": "district",
    "uezd": "district",
    "raion": "district",
    "rayon": "district",
    "volost": "district",
    "parish": "parish",
    "city": "settlement",
    "town": "settlement",
    "village": "settlement",
    "settlement": "settlement",
    "hamlet": "settlement",
    "church": "building",
    "building": "building",
    "cemetery": "cemetery",
}


def key(text: str) -> str:
    return unicodedata.normalize("NFC", text).strip().casefold()


def place_type(form: list[str] | None, index: int, total: int) -> str:
    """The type of the ``index``-th part (0 = the smallest) of a chain."""

    if form and len(form) == total:
        word = key(form[index])
        for name, kind in _FORM_TYPES.items():
            if name in word:
                return kind
    if index == 0:
        return "settlement"
    if index == total - 1 and total >= 3:
        return "country"
    return "region" if index == total - 2 else "district"


@dataclass
class Resolver:
    workspace_id: UUID
    actor_id: UUID | None
    # (name key, the place it lies in or None) → that place; of several, the lowest id.
    # One look per name: thousands of villages may each have a "Church".
    places: dict[tuple[str, UUID | None], UUID] = field(default_factory=dict)
    coordinates: set[UUID] = field(default_factory=set)
    created: list[UUID] = field(default_factory=list)
    matched: set[UUID] = field(default_factory=set)
    # Places of the archive (not created here) this import gave coordinates
    # to, with the values: undo takes them away again.
    coordinated: list[tuple[UUID, float, float]] = field(default_factory=list)
    _chains: dict[tuple[str, ...], UUID] = field(default_factory=dict)
    # An import's run: the time its rows carry (``Writer.stamp``).
    stamp: datetime | None = None

    @classmethod
    async def load(cls, db: AsyncSession, workspace_id: UUID, actor_id: UUID | None) -> Resolver:
        resolver = cls(workspace_id, actor_id)
        parents: dict[UUID, list[UUID | None]] = defaultdict(list)
        for place_id, parent_id in await db.execute(
            select(PlaceParent.place_id, PlaceParent.parent_id).where(
                PlaceParent.workspace_id == workspace_id
            )
        ):
            parents[place_id].append(parent_id)
        for place_id, name in await db.execute(
            select(PlaceName.place_id, PlaceName.name).where(PlaceName.workspace_id == workspace_id)
        ):
            for parent in parents.get(place_id) or (None,):
                resolver._place(name, parent, place_id)
        for (place_id,) in await db.execute(
            select(Place.id).where(Place.workspace_id == workspace_id, Place.latitude.is_not(None))
        ):
            resolver.coordinates.add(place_id)
        return resolver

    def find(self, name: str, parent: UUID | None) -> UUID | None:
        return self.places.get((key(name), parent))

    def _place(self, name: str, parent: UUID | None, place_id: UUID) -> None:
        at = (key(name), parent)
        known = self.places.get(at)
        if known is None or str(place_id) < str(known):
            self.places[at] = place_id

    async def resolve(self, db: AsyncSession, ref: PlaceRef | None) -> UUID | None:
        if ref is None or not ref.parts:
            return None
        chain = tuple(key(part) for part in ref.parts)
        # The chain names the place once (its identity); coordinates fill in whenever a
        # mention brings them, an earlier one without MAP or not (audit 2 B-P2-2).
        place_id = self._chains.get(chain)
        if place_id is None:
            place_id = await self._walk(db, ref)
            self._chains[chain] = place_id
        await self._fill_coordinates(db, place_id, ref)
        return place_id

    async def _walk(self, db: AsyncSession, ref: PlaceRef) -> UUID:
        """The place of the chain: each part found under the one above it, or created."""

        parent: UUID | None = None
        total = len(ref.parts)
        place_id: UUID | None = None
        for index in range(total - 1, -1, -1):
            part = ref.parts[index]
            found = self.find(part, parent)
            if found is None:
                found = await self._create(db, part, parent, place_type(ref.form, index, total))
            else:
                self.matched.add(found)
            parent = place_id = found
        assert place_id is not None
        return place_id

    async def _fill_coordinates(self, db: AsyncSession, place_id: UUID, ref: PlaceRef) -> None:
        if ref.latitude is not None and place_id not in self.coordinates:
            # Only a place without coordinates gets the file's.
            await db.execute(
                Place.__table__.update()
                .where(
                    Place.workspace_id == self.workspace_id,
                    Place.id == place_id,
                    Place.latitude.is_(None),
                )
                .values(
                    latitude=ref.latitude,
                    longitude=ref.longitude,
                    updated_by_id=self.actor_id,
                    # Not an edit of the place (``imports.changes``): the import that
                    # gave them is on record (its ``coordinated`` row). A form open on the
                    # place shows them empty, though: a new version for it.
                    updated_at=Place.updated_at,
                    edited_at=utc_now(),
                    edited_by_id=self.actor_id,
                )
            )
            self.coordinates.add(place_id)
            if place_id not in self.created:
                self.coordinated.append((place_id, ref.latitude, ref.longitude))

    async def _create(self, db: AsyncSession, name: str, parent: UUID | None, kind: str) -> UUID:
        place_id = uuid7()
        await db.execute(
            insert(Place.__table__).values(
                id=place_id,
                workspace_id=self.workspace_id,
                type=kind,
                created_by_id=self.actor_id,
                updated_by_id=self.actor_id,
                **({"created_at": self.stamp, "updated_at": self.stamp} if self.stamp else {}),
            )
        )
        await db.execute(
            insert(PlaceName.__table__).values(
                id=uuid7(), workspace_id=self.workspace_id, place_id=place_id, position=0, name=name
            )
        )
        if parent is not None:
            await db.execute(
                insert(PlaceParent.__table__).values(
                    id=uuid7(),
                    workspace_id=self.workspace_id,
                    place_id=place_id,
                    parent_id=parent,
                    position=0,
                )
            )
        self._place(name, parent, place_id)
        self.created.append(place_id)
        return place_id


def preview_places(resolver: Resolver, refs: list[PlaceRef]) -> dict:
    """How many distinct places the file names, how many of them match a
    place of the archive and how many would be new (with examples)."""

    seen: dict[tuple[str, ...], PlaceRef] = {}
    for ref in refs:
        if ref.parts:
            seen.setdefault(tuple(key(part) for part in ref.parts), ref)
    matched, new = [], []
    new_parts: set[tuple[str, ...]] = set()
    for chain, ref in seen.items():
        parent: UUID | None = None
        whole = True
        for depth, part in enumerate(reversed(ref.parts)):
            # Below a new place everything is new.
            found = resolver.find(part, parent) if whole else None
            if found is None:
                whole = False
                new_parts.add(chain[len(chain) - 1 - depth :])
            parent = found
        (matched if whole else new).append(ref.text)
    return {
        "distinct": len(seen),
        "matched": len(matched),
        "new": len(new),
        "places_to_create": len(new_parts),
        "matched_examples": matched[:5],
        "new_examples": new[:5],
    }


__all__ = ["Resolver", "key", "place_type", "preview_places"]
