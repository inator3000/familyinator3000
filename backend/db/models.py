from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime
from uuid import UUID

from inator_backend_kit import (
    AdminUserFieldsMixin,
    BrowserSessionClientMixin,
    BrowserSessionSignInMixin,
    InviteCodeHintMixin,
    KitSettingMixin,
    UUIDv7ActorAuditMixin,
    UUIDv7ApiTokenMixin,
    UUIDv7AuthUserMixin,
    UUIDv7BrowserSessionMixin,
    UUIDv7InviteCodeMixin,
    UUIDv7PrimaryKeyMixin,
    UUIDv7UserWorkspaceMixin,
    UUIDv7WorkspaceMembershipMixin,
    WorkspaceOwnedMixin,
    uuid7_foreign_key,
)
from inator_backend_kit.avatar_models import UUIDv7UserAvatarMixin
from inator_backend_kit.notifications import (
    DailyNoticeSettingsMixin,
    DailyNoticeStateMixin,
    NotificationDeliveryMixin,
    NotificationMixin,
    NotificationPreferenceMixin,
    NotificationSettingsMixin,
)
from inator_backend_kit.oidc_models import UUIDv7OidcIdentityMixin
from inator_backend_kit.preferences import UUIDv7UserPreferencesMixin
from inator_backend_kit.push import UUIDv7PushSubscriptionMixin
from inator_backend_kit.workspace_avatars import WorkspaceAvatarMixin
from inator_backend_kit.workspace_management import UUIDv7UserWorkspaceInviteMixin
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Double,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from app.domain.dates import CALENDARS, QUALIFIERS
from app.domain.graph import CHILD_RELATIONS, FAMILY_KINDS
from app.domain.people import EVENT_TYPES
from app.domain.places import PLACE_TYPES
from app.secret_storage import EncryptedText
from db.base import Base


class User(UUIDv7AuthUserMixin, AdminUserFieldsMixin, Base):
    __tablename__ = "users"

    default_workspace_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "workspaces.id",
            name="fk_users_default_workspace_id",
            ondelete="SET NULL",
            use_alter=True,
        ),
        nullable=True,
        index=True,
    )
    workspace_memberships: Mapped[list[WorkspaceMembership]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        foreign_keys="WorkspaceMembership.user_id",
    )
    default_workspace: Mapped[Workspace | None] = relationship(
        foreign_keys=[default_workspace_id], post_update=True
    )


class BrowserSession(
    UUIDv7BrowserSessionMixin, BrowserSessionClientMixin, BrowserSessionSignInMixin, Base
):
    """One signed-in browser; the User-Agent and address it last refreshed from
    and how it signed in, for Settings → Security → Sessions (backend-kit
    records them)."""

    __tablename__ = "browser_sessions"


class UserPreferences(UUIDv7UserPreferencesMixin, Base):
    """How the account wants dates and times written (backend-kit
    ``preferences``): date format, clock, first day of the week and zone, the
    same in every browser. One row per account, none until its first change,
    gone with it."""

    __tablename__ = "user_preferences"


class Workspace(UUIDv7UserWorkspaceMixin, Base):
    __tablename__ = "workspaces"
    __table_args__ = (
        CheckConstraint("kind IN ('personal', 'shared')", name="ck_workspaces_kind"),
        CheckConstraint(
            "(kind = 'personal' AND personal_owner_user_id IS NOT NULL) OR "
            "(kind = 'shared' AND personal_owner_user_id IS NULL)",
            name="ck_workspaces_personal_owner",
        ),
    )

    memberships: Mapped[list[WorkspaceMembership]] = relationship(
        back_populates="workspace", cascade="all, delete-orphan"
    )


class WorkspaceMembership(UUIDv7WorkspaceMembershipMixin, Base):
    __tablename__ = "workspace_memberships"
    __table_args__ = (
        CheckConstraint(
            "role IN ('owner', 'editor', 'viewer')", name="ck_workspace_memberships_role"
        ),
        Index("ix_workspace_memberships_user_workspace", "user_id", "workspace_id"),
    )

    workspace: Mapped[Workspace] = relationship(back_populates="memberships")
    user: Mapped[User] = relationship(
        back_populates="workspace_memberships", foreign_keys="WorkspaceMembership.user_id"
    )


class WorkspaceAvatar(WorkspaceAvatarMixin, Base):
    """A workspace's picture (backend-kit ``workspace_avatars``), deleted with it."""

    __tablename__ = "workspace_avatars"


class WorkspaceInvite(UUIDv7UserWorkspaceInviteMixin, Base):
    """A link that brings an existing account into a workspace as an editor or a viewer
    (backend-kit ``workspace_management``): only its code's SHA-256 is kept, it is good
    once, and it goes with the workspace."""

    __tablename__ = "workspace_invites"
    __table_args__ = (
        CheckConstraint("role IN ('editor', 'viewer')", name="ck_workspace_invites_role"),
    )


class InviteCode(UUIDv7InviteCodeMixin, InviteCodeHintMixin, Base):
    """An invite that makes an account here (backend-kit): only the code's
    SHA-256 and its last four characters (``code_hint``) are kept."""

    __tablename__ = "invite_codes"


class KitSetting(KitSettingMixin, Base):
    """Instance-wide settings an admin changes in Settings → Instance
    (registration mode, who may create invites) and the bootstrap claim
    (backend-kit ``kit_settings``)."""

    __tablename__ = "kit_settings"


class UserAvatar(UUIDv7UserAvatarMixin, Base):
    """The account's picture (backend-kit ``avatars``): a 256 px WebP the
    server re-encoded, one row per account, deleted with it."""

    __tablename__ = "user_avatars"


class OidcIdentity(UUIDv7OidcIdentityMixin, Base):
    """Which single sign-on account signs which user in, by (issuer, subject)
    only; ``email`` is shown in Settings → Account and never looked up."""

    __tablename__ = "oidc_identities"


class ApiToken(UUIDv7ApiTokenMixin, Base):
    __tablename__ = "api_tokens"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "user_id"],
            ["workspace_memberships.workspace_id", "workspace_memberships.user_id"],
            name="fk_api_tokens_workspace_membership",
            ondelete="CASCADE",
        ),
    )


SEXES = ("male", "female", "other", "unknown")
NAME_TYPES = ("birth", "married", "also_known_as", "religious", "other")
PARTICIPANT_ROLES = ("principal", "witness", "godparent", "officiant", "informant", "other")


def utc_now() -> datetime:
    return datetime.now(UTC)


def _one_of(column: str, values: Iterable[str]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def _created_at() -> Mapped[datetime]:
    # Stamped in Python as well: SQLite's CURRENT_TIMESTAMP has whole seconds,
    # and lists order by these instants.
    return mapped_column(DateTime(timezone=True), default=utc_now, server_default=func.now())


def _updated_at() -> Mapped[datetime]:
    return mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), onupdate=utc_now
    )


class _Versioned:
    """A record with an edit form: ``version`` moves when what the form shows changes, and
    the form's save names the one it was opened with (``app.application.archive.edits``)."""

    updated_at: Mapped[datetime]

    @property
    def version(self) -> datetime:
        return self.updated_at


class FormVersioned(_Versioned):
    """``updated_at`` does not follow what the form shows (a person's and a family's moves
    with their events and relatives, a place's and a photo's stay when an import fills them in):
    the form's own marks beside it."""

    @declared_attr
    def edited_at(cls) -> Mapped[datetime]:
        return _created_at()

    @declared_attr
    def edited_by_id(cls) -> Mapped[UUID | None]:
        return uuid7_foreign_key("users.id", nullable=True, ondelete="SET NULL")

    @property
    def version(self) -> datetime:
        return self.edited_at


def _person_key(column: str, table: str, *, cascade: bool) -> ForeignKeyConstraint:
    """A person of the same workspace."""

    return ForeignKeyConstraint(
        [column, "workspace_id"],
        ["people.id", "people.workspace_id"],
        name=f"fk_{table}_{column.removesuffix('_id')}_workspace",
        ondelete="CASCADE" if cascade else None,
    )


class Person(
    FormVersioned, UUIDv7PrimaryKeyMixin, WorkspaceOwnedMixin, UUIDv7ActorAuditMixin, Base
):
    """Someone in the archive (GEDCOM INDI). Names, events and family links
    hang off it; ``updated_at`` moves with any of them."""

    __tablename__ = "people"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_people_id_workspace"),
        CheckConstraint(_one_of("sex", SEXES), name="ck_people_sex"),
        Index("ix_people_workspace_updated", "workspace_id", "updated_at", "id"),
    )

    sex: Mapped[str] = mapped_column(String(16), default="unknown", server_default="unknown")
    # NULL: derived from the records.
    living_override: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    biography: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()


class PersonName(UUIDv7PrimaryKeyMixin, WorkspaceOwnedMixin, Base):
    """One name of a person (GEDCOM NAME); position 0 is the one shown."""

    __tablename__ = "person_names"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_person_names_id_workspace"),
        _person_key("person_id", "person_names", cascade=True),
        CheckConstraint(_one_of("type", NAME_TYPES), name="ck_person_names_type"),
        CheckConstraint("position >= 0", name="ck_person_names_position"),
        Index("ix_person_names_person_position", "person_id", "position"),
    )

    person_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True))
    position: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(16), default="birth", server_default="birth")
    given: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # Goes by (Gramps' call name, GEDCOM ``_RUFNAME``): one word or a run of words of
    # ``given`` that short forms use («Woodrow» of «Thomas Woodrow»); NULL: all of them.
    call_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    patronymic: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # NULL: unknown.
    surname: Mapped[str | None] = mapped_column(String(200), nullable=True)
    prefix: Mapped[str | None] = mapped_column(String(100), nullable=True)
    suffix: Mapped[str | None] = mapped_column(String(100), nullable=True)
    nickname: Mapped[str | None] = mapped_column(String(200), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # ``app.domain.names.search_key`` of given, patronymic, surname and
    # nickname: casefolded plus the KMU 2010 transliteration.
    search_key: Mapped[str] = mapped_column(Text, default="", server_default="")


class Family(
    FormVersioned, UUIDv7PrimaryKeyMixin, WorkspaceOwnedMixin, UUIDv7ActorAuditMixin, Base
):
    """A union (GEDCOM FAM) of up to two partners, with its children. No
    gender rules; a family without partners holds children of unknown parents."""

    __tablename__ = "families"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_families_id_workspace"),
        # The unordered pair: ``"<lower id>:<higher id>"`` when both are set.
        UniqueConstraint("workspace_id", "pair_key", name="uq_families_workspace_pair"),
        _person_key("partner1_id", "families", cascade=False),
        _person_key("partner2_id", "families", cascade=False),
        CheckConstraint(_one_of("kind", FAMILY_KINDS), name="ck_families_kind"),
        CheckConstraint(
            "partner1_id IS NULL OR partner2_id IS NULL OR partner1_id <> partner2_id",
            name="ck_families_distinct_partners",
        ),
        CheckConstraint(
            "(pair_key IS NULL) = (partner1_id IS NULL OR partner2_id IS NULL)",
            name="ck_families_pair_key",
        ),
        Index("ix_families_workspace_partner1", "workspace_id", "partner1_id"),
        Index("ix_families_workspace_partner2", "workspace_id", "partner2_id"),
    )

    partner1_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    partner2_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    pair_key: Mapped[str | None] = mapped_column(String(80), nullable=True)
    kind: Mapped[str] = mapped_column(String(16), default="unknown", server_default="unknown")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()

    def set_partners(self, partner1_id: UUID | None, partner2_id: UUID | None) -> None:
        self.partner1_id, self.partner2_id = partner1_id, partner2_id
        self.pair_key = pair_key(partner1_id, partner2_id)


def pair_key(partner1_id: UUID | None, partner2_id: UUID | None) -> str | None:
    if partner1_id is None or partner2_id is None:
        return None
    low, high = sorted((str(partner1_id), str(partner2_id)))
    return f"{low}:{high}"


class FamilyChild(WorkspaceOwnedMixin, Base):
    """A child of a family (GEDCOM FAMC + PEDI); ``relation1`` / ``relation2``
    are the child's relation to partner1 / partner2."""

    __tablename__ = "family_children"
    __table_args__ = (
        ForeignKeyConstraint(
            ["family_id", "workspace_id"],
            ["families.id", "families.workspace_id"],
            name="fk_family_children_family_workspace",
            ondelete="CASCADE",
        ),
        _person_key("child_id", "family_children", cascade=True),
        CheckConstraint(_one_of("relation1", CHILD_RELATIONS), name="ck_family_children_relation1"),
        CheckConstraint(_one_of("relation2", CHILD_RELATIONS), name="ck_family_children_relation2"),
        CheckConstraint("position >= 0", name="ck_family_children_position"),
        Index("ix_family_children_workspace_child", "workspace_id", "child_id"),
    )

    family_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    child_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    relation1: Mapped[str] = mapped_column(String(16), default="birth", server_default="birth")
    relation2: Mapped[str] = mapped_column(String(16), default="birth", server_default="birth")


def _place_key(table: str, column: str = "place_id", *, cascade: bool = False):
    """A place of the same workspace."""

    return ForeignKeyConstraint(
        [column, "workspace_id"],
        ["places.id", "places.workspace_id"],
        name=f"fk_{table}_{column.removesuffix('_id')}_workspace",
        ondelete="CASCADE" if cascade else None,
    )


def _date_columns_checks(table: str) -> tuple:
    return (
        CheckConstraint(
            "date_qualifier IS NULL OR " + _one_of("date_qualifier", QUALIFIERS),
            name=f"ck_{table}_date_qualifier",
        ),
        CheckConstraint(
            "(date_qualifier IS NULL) = (date_calendar IS NULL)", name=f"ck_{table}_date_calendar"
        ),
        CheckConstraint(
            "date_calendar IS NULL OR " + _one_of("date_calendar", CALENDARS),
            name=f"ck_{table}_date_calendar_value",
        ),
        CheckConstraint(
            "date_earliest IS NULL OR date_latest IS NULL OR date_earliest <= date_latest",
            name=f"ck_{table}_date_bounds",
        ),
    )


class _DateColumns:
    """A genealogical date stored like an event's (``app.domain.dates``)."""

    date_qualifier: Mapped[str | None] = mapped_column(String(16), nullable=True)
    date_calendar: Mapped[str | None] = mapped_column(String(16), nullable=True)
    date_start_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_start_month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_start_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_end_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_end_month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_end_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_phrase: Mapped[str | None] = mapped_column(String(500), nullable=True)
    date_earliest: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_latest: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_sort_key: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Place(FormVersioned, UUIDv7PrimaryKeyMixin, WorkspaceOwnedMixin, UUIDv7ActorAuditMixin, Base):
    """A place (GEDCOM PLAC, Gramps' place): a settlement, a region, a church.
    Its names and the places it lies in change over time
    (``place_names``, ``place_parents``)."""

    __tablename__ = "places"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_places_id_workspace"),
        CheckConstraint(_one_of("type", PLACE_TYPES), name="ck_places_type"),
        CheckConstraint(
            "(latitude IS NULL) = (longitude IS NULL)", name="ck_places_coordinates_pair"
        ),
        CheckConstraint(
            "latitude IS NULL OR (latitude >= -90 AND latitude <= 90)", name="ck_places_latitude"
        ),
        CheckConstraint(
            "longitude IS NULL OR (longitude >= -180 AND longitude <= 180)",
            name="ck_places_longitude",
        ),
    )

    type: Mapped[str] = mapped_column(String(16), default="settlement", server_default="settlement")
    latitude: Mapped[float | None] = mapped_column(Double, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Double, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()


class PlaceName(_DateColumns, UUIDv7PrimaryKeyMixin, WorkspaceOwnedMixin, Base):
    """A name of a place over a range of days (the date columns; none: always)."""

    __tablename__ = "place_names"
    __table_args__ = (
        _place_key("place_names", cascade=True),
        CheckConstraint("position >= 0", name="ck_place_names_position"),
        *_date_columns_checks("place_names"),
        Index("ix_place_names_workspace_place", "workspace_id", "place_id", "position"),
    )

    place_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True))
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(500))
    lang: Mapped[str | None] = mapped_column(String(16), nullable=True)


class PlaceParent(_DateColumns, UUIDv7PrimaryKeyMixin, WorkspaceOwnedMixin, Base):
    """A place lying in another over a range of days (the date columns)."""

    __tablename__ = "place_parents"
    __table_args__ = (
        _place_key("place_parents", cascade=True),
        _place_key("place_parents", "parent_id", cascade=True),
        CheckConstraint("place_id <> parent_id", name="ck_place_parents_not_self"),
        CheckConstraint("position >= 0", name="ck_place_parents_position"),
        *_date_columns_checks("place_parents"),
        Index("ix_place_parents_workspace_place", "workspace_id", "place_id", "position"),
        Index("ix_place_parents_workspace_parent", "workspace_id", "parent_id"),
    )

    place_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True))
    parent_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True))
    position: Mapped[int] = mapped_column(Integer)


class Event(_Versioned, UUIDv7PrimaryKeyMixin, WorkspaceOwnedMixin, UUIDv7ActorAuditMixin, Base):
    """Something that happened to people or a family, with a genealogical date.

    The date is stored as its parts plus the derived proleptic-Gregorian
    bounds and sort key (``app.domain.dates``), so timelines and upcoming dates
    query columns. No date at all: every ``date_*`` column is NULL.
    ``place_id`` is the place; ``place_text`` the place as the record wrote it.
    """

    __tablename__ = "events"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_events_id_workspace"),
        _place_key("events"),
        Index("ix_events_workspace_place", "workspace_id", "place_id"),
        CheckConstraint(_one_of("type", EVENT_TYPES), name="ck_events_type"),
        CheckConstraint(
            "(type = 'custom') = (custom_type IS NOT NULL)", name="ck_events_custom_type"
        ),
        CheckConstraint(
            "date_qualifier IS NULL OR " + _one_of("date_qualifier", QUALIFIERS),
            name="ck_events_date_qualifier",
        ),
        CheckConstraint(
            "(date_qualifier IS NULL) = (date_calendar IS NULL)", name="ck_events_date_calendar"
        ),
        CheckConstraint(
            "date_calendar IS NULL OR " + _one_of("date_calendar", CALENDARS),
            name="ck_events_date_calendar_value",
        ),
        CheckConstraint(
            "date_earliest IS NULL OR date_latest IS NULL OR date_earliest <= date_latest",
            name="ck_events_date_bounds",
        ),
        Index("ix_events_workspace_sort", "workspace_id", "date_sort_key"),
        Index("ix_events_workspace_type_latest", "workspace_id", "type", "date_latest"),
    )

    type: Mapped[str] = mapped_column(String(32))
    custom_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    date_qualifier: Mapped[str | None] = mapped_column(String(16), nullable=True)
    date_calendar: Mapped[str | None] = mapped_column(String(16), nullable=True)
    date_start_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_start_month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_start_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_end_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_end_month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_end_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_phrase: Mapped[str | None] = mapped_column(String(500), nullable=True)
    date_earliest: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_latest: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_sort_key: Mapped[int | None] = mapped_column(Integer, nullable=True)
    place_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    place_text: Mapped[str | None] = mapped_column(String(500), nullable=True)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()


class EventParticipant(UUIDv7PrimaryKeyMixin, WorkspaceOwnedMixin, Base):
    """A person or a family in an event, in a role. A principal's
    ``preferred`` marks the event its lifespan and the tree use among
    several of the same type (competing claims)."""

    __tablename__ = "event_participants"
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "workspace_id"],
            ["events.id", "events.workspace_id"],
            name="fk_event_participants_event_workspace",
            ondelete="CASCADE",
        ),
        _person_key("person_id", "event_participants", cascade=True),
        ForeignKeyConstraint(
            ["family_id", "workspace_id"],
            ["families.id", "families.workspace_id"],
            name="fk_event_participants_family_workspace",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "(person_id IS NULL) <> (family_id IS NULL)", name="ck_event_participants_one_target"
        ),
        CheckConstraint(_one_of("role", PARTICIPANT_ROLES), name="ck_event_participants_role"),
        CheckConstraint(
            "NOT preferred OR role = 'principal'", name="ck_event_participants_preferred"
        ),
        UniqueConstraint("event_id", "person_id", name="uq_event_participants_event_person"),
        UniqueConstraint("event_id", "family_id", name="uq_event_participants_event_family"),
        Index("ix_event_participants_workspace_person", "workspace_id", "person_id"),
        Index("ix_event_participants_workspace_family", "workspace_id", "family_id"),
    )

    event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True))
    person_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    family_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    role: Mapped[str] = mapped_column(String(16), default="principal", server_default="principal")
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    preferred: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


SOURCE_KINDS = (
    "church_record",
    "civil_record",
    "census",
    "military_record",
    "letter",
    "interview",
    "photo",
    "newspaper",
    "book",
    "website",
    "other",
)
# GEDCOM QUAY 3, 2, 1, 0.
CITATION_QUALITIES = ("primary", "secondary", "questionable", "unreliable")


class Repository(
    _Versioned, UUIDv7PrimaryKeyMixin, WorkspaceOwnedMixin, UUIDv7ActorAuditMixin, Base
):
    """Where sources are kept (GEDCOM REPO): an archive, a library, a family box."""

    __tablename__ = "repositories"
    __table_args__ = (UniqueConstraint("id", "workspace_id", name="uq_repositories_id_workspace"),)

    name: Mapped[str] = mapped_column(String(300))
    short_name: Mapped[str | None] = mapped_column(String(50), nullable=True)
    address: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    url: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()


class Source(_Versioned, UUIDv7PrimaryKeyMixin, WorkspaceOwnedMixin, UUIDv7ActorAuditMixin, Base):
    """A record facts are taken from (GEDCOM SOUR): a metric book, a census, a
    letter, an interview. ``number`` is the workspace's "S1", "S2", … (never
    reused). Its own date is stored like an event's."""

    __tablename__ = "sources"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_sources_id_workspace"),
        UniqueConstraint("workspace_id", "number", name="uq_sources_workspace_number"),
        ForeignKeyConstraint(
            ["repository_id", "workspace_id"],
            ["repositories.id", "repositories.workspace_id"],
            name="fk_sources_repository_workspace",
        ),
        _place_key("sources"),
        CheckConstraint(_one_of("kind", SOURCE_KINDS), name="ck_sources_kind"),
        CheckConstraint("number >= 1", name="ck_sources_number"),
        *_date_columns_checks("sources"),
        Index("ix_sources_workspace_repository", "workspace_id", "repository_id"),
        Index("ix_sources_workspace_place", "workspace_id", "place_id"),
    )

    number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(500))
    kind: Mapped[str] = mapped_column(String(32), default="other", server_default="other")
    author: Mapped[str | None] = mapped_column(String(300), nullable=True)
    repository_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    call_number: Mapped[str | None] = mapped_column(String(200), nullable=True)
    date_qualifier: Mapped[str | None] = mapped_column(String(16), nullable=True)
    date_calendar: Mapped[str | None] = mapped_column(String(16), nullable=True)
    date_start_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_start_month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_start_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_end_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_end_month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_end_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_phrase: Mapped[str | None] = mapped_column(String(500), nullable=True)
    date_earliest: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_latest: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_sort_key: Mapped[int | None] = mapped_column(Integer, nullable=True)
    place_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    place_text: Mapped[str | None] = mapped_column(String(500), nullable=True)
    url: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()


class SourceCounter(Base):
    """The last "S" number a workspace handed out, so a deleted source's
    number is never given to another."""

    __tablename__ = "source_counters"

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    last_number: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class Citation(UUIDv7PrimaryKeyMixin, WorkspaceOwnedMixin, UUIDv7ActorAuditMixin, Base):
    """A source cited for one fact (GEDCOM SOUR @S@ with PAGE, QUAY, DATA TEXT).

    Exactly one target: an event, a name, a family, a child link
    (``family_id`` + ``child_id``: FAMC evidence) or the person in general.
    Deleting the target deletes its citations; a cited source is kept
    unless its citations are deleted with it.
    """

    __tablename__ = "citations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["source_id", "workspace_id"],
            ["sources.id", "sources.workspace_id"],
            name="fk_citations_source_workspace",
        ),
        ForeignKeyConstraint(
            ["event_id", "workspace_id"],
            ["events.id", "events.workspace_id"],
            name="fk_citations_event_workspace",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["person_name_id", "workspace_id"],
            ["person_names.id", "person_names.workspace_id"],
            name="fk_citations_person_name_workspace",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["family_id", "workspace_id"],
            ["families.id", "families.workspace_id"],
            name="fk_citations_family_workspace",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["family_id", "child_id"],
            ["family_children.family_id", "family_children.child_id"],
            name="fk_citations_family_child",
            ondelete="CASCADE",
        ),
        _person_key("person_id", "citations", cascade=True),
        CheckConstraint(
            "(CASE WHEN event_id IS NULL THEN 0 ELSE 1 END)"
            " + (CASE WHEN person_name_id IS NULL THEN 0 ELSE 1 END)"
            " + (CASE WHEN family_id IS NULL THEN 0 ELSE 1 END)"
            " + (CASE WHEN person_id IS NULL THEN 0 ELSE 1 END) = 1",
            name="ck_citations_one_target",
        ),
        CheckConstraint(
            "child_id IS NULL OR family_id IS NOT NULL", name="ck_citations_child_in_family"
        ),
        CheckConstraint(
            "quality IS NULL OR " + _one_of("quality", CITATION_QUALITIES),
            name="ck_citations_quality",
        ),
        Index("ix_citations_workspace_source", "workspace_id", "source_id"),
        Index("ix_citations_workspace_event", "workspace_id", "event_id"),
        Index("ix_citations_workspace_person_name", "workspace_id", "person_name_id"),
        Index("ix_citations_workspace_family", "workspace_id", "family_id", "child_id"),
        Index("ix_citations_workspace_person", "workspace_id", "person_id"),
    )

    source_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True))
    event_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    person_name_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    family_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    child_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    person_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    page: Mapped[str | None] = mapped_column(String(200), nullable=True)
    quality: Mapped[str | None] = mapped_column(String(16), nullable=True)
    excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()


class HomePerson(Base):
    """A member's own place in the tree: the default focus."""

    __tablename__ = "home_people"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "user_id"],
            ["workspace_memberships.workspace_id", "workspace_memberships.user_id"],
            name="fk_home_people_workspace_membership",
            ondelete="CASCADE",
        ),
        _person_key("person_id", "home_people", cascade=True),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    person_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True))


class ClosePerson(Base):
    """One person in a member's Close family in one archive: theirs alone, never archive
    data (no GEDCOM, no import change). Goes with the membership and with the person."""

    __tablename__ = "close_people"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "user_id"],
            ["workspace_memberships.workspace_id", "workspace_memberships.user_id"],
            name="fk_close_people_workspace_membership",
            ondelete="CASCADE",
        ),
        _person_key("person_id", "close_people", cascade=True),
        # A person's rows, for a merge and for the cascade when the person goes.
        Index("ix_close_people_workspace_person", "workspace_id", "person_id"),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    person_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)


# What a member hears about their Close family's dates (app/application/notices): "Remind
# ahead" is off (0) or that many days before.
REMIND_AHEAD_DAYS = (0, 1, 3, 7)


class CloseFamilyPreferences(Base):
    """An account's Close family notices, for every archive it is in (like the time of its
    daily notices): how many days ahead a date is told besides its own day. No row is Off;
    goes with the account. Each archive's Close family itself stays the member's own there."""

    __tablename__ = "close_family_preferences"
    __table_args__ = (
        CheckConstraint(
            "remind_ahead IN (0, 1, 3, 7)", name="ck_close_family_preferences_remind_ahead"
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    remind_ahead: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


def json_type():
    return JSON().with_variant(JSONB(), "postgresql")


TREE_CARD_FIELDS_DEFAULT = ("patronymic",)
TREE_CARD_FIELDS_SERVER_DEFAULT = '["patronymic"]'


class TreeSettings(Base):
    """A member's tree view in an archive: which relatives, which way up."""

    __tablename__ = "tree_settings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "user_id"],
            ["workspace_memberships.workspace_id", "workspace_memberships.user_id"],
            name="fk_tree_settings_workspace_membership",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "mode IN ('direct', 'direct_siblings', 'blood', 'all')", name="ck_tree_settings_mode"
        ),
        CheckConstraint(
            "ancestors IS NULL OR ancestors BETWEEN 0 AND 8", name="ck_tree_settings_ancestors"
        ),
        CheckConstraint(
            "descendants IS NULL OR descendants BETWEEN 0 AND 8",
            name="ck_tree_settings_descendants",
        ),
        CheckConstraint(
            "avatar_size IN ('small', 'medium', 'large')", name="ck_tree_settings_avatar_size"
        ),
        CheckConstraint("card_style IN ('side', 'top')", name="ck_tree_settings_card_style"),
        CheckConstraint(
            "relation_language IN ('en', 'uk')", name="ck_tree_settings_relation_language"
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    mode: Mapped[str] = mapped_column(String(16), default="direct", server_default="direct")
    newer_on_top: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    family_sides: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    # Generations each way the tree shows; null is all of them (the default).
    ancestors: Mapped[int | None] = mapped_column(Integer, nullable=True)
    descendants: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # The cards: their extra lines (unique CardField values), portrait size and layout.
    card_fields: Mapped[list[str]] = mapped_column(
        json_type(),
        default=lambda: list(TREE_CARD_FIELDS_DEFAULT),
        server_default=TREE_CARD_FIELDS_SERVER_DEFAULT,
    )
    avatar_size: Mapped[str] = mapped_column(String(8), default="small", server_default="small")
    card_style: Mapped[str] = mapped_column(String(8), default="side", server_default="side")
    minimap: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    generation_labels: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    # The language of the relation names on the tree (cards, panel, path, export) only.
    relation_language: Mapped[str] = mapped_column(String(2), default="en", server_default="en")


MERGED_KINDS = ("person", "family", "place")


class MergedRecord(Base):
    """A person, a family or a place merged into another: ``from_id`` (gone) now reads as
    ``to_id`` (the survivor), so an old link opens the survivor. Merging the survivor
    later moves its rows on to the next one. ``imports``: the GEDCOM imports the merged
    record came from (none: a member's own); a merge turns their undo off."""

    __tablename__ = "merged_records"
    __table_args__ = (
        CheckConstraint(_one_of("kind", MERGED_KINDS), name="ck_merged_records_kind"),
        Index("ix_merged_records_workspace_to", "workspace_id", "kind", "to_id"),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(String(8), primary_key=True)
    from_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    to_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True))
    imports: Mapped[list[str]] = mapped_column(json_type(), default=list, server_default="[]")
    created_at: Mapped[datetime] = _created_at()


class DuplicateDismissal(Base):
    """Two people a member said are not the same person ("Not a duplicate"): the pair,
    lower id first, never suggested again. Goes with either person."""

    __tablename__ = "duplicate_dismissals"
    __table_args__ = (
        _person_key("person1_id", "duplicate_dismissals", cascade=True),
        _person_key("person2_id", "duplicate_dismissals", cascade=True),
        CheckConstraint("person1_id < person2_id", name="ck_duplicate_dismissals_order"),
        Index("ix_duplicate_dismissals_workspace_person2", "workspace_id", "person2_id"),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    person1_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    person2_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    created_at: Mapped[datetime] = _created_at()


# The research suggestions a member may answer "Not needed": true of the record and
# still not wanted (a sex left unknown, no patronymic or surname to add).
DISMISSABLE_SUGGESTIONS = ("sex", "patronymic", "surname")


class SuggestionDismissal(Base):
    """A research suggestion a member answered "Not needed" for one person ("Keep unknown"
    for the sex): never suggested for them again. Goes with the person."""

    __tablename__ = "suggestion_dismissals"
    __table_args__ = (
        _person_key("person_id", "suggestion_dismissals", cascade=True),
        CheckConstraint(
            "kind IN (" + ", ".join(f"'{kind}'" for kind in DISMISSABLE_SUGGESTIONS) + ")",
            name="ck_suggestion_dismissals_kind",
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    person_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    created_at: Mapped[datetime] = _created_at()


# The Research suggestions switches in Settings, one per group of the tree legend's chips
# (``app.application.archive.suggestions.SUGGESTION_GROUPS``).
SUGGESTION_GROUPS = (
    "parents",
    "birth",
    "death",
    "sources",
    "conflicts",
    "duplicates",
    "photo",
    "names",
    "sex",
)


class SuggestionGroupOff(Base):
    """A group of research suggestions an owner or editor turned off for the whole archive:
    none of its suggestions is made for anyone, every member sees the same. A group with no
    row is on."""

    __tablename__ = "suggestion_groups_off"
    __table_args__ = (
        CheckConstraint(
            "suggestion_group IN (" + ", ".join(f"'{group}'" for group in SUGGESTION_GROUPS) + ")",
            name="ck_suggestion_groups_off_group",
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    suggestion_group: Mapped[str] = mapped_column(String(16), primary_key=True)
    created_at: Mapped[datetime] = _created_at()


# Archive-wide switches with their defaults in code (``app.application.tree.upcoming``):
# Upcoming's «Ages of the dead» (on by default), «Approximate and month-only dates» (off by
# default), and which dates it counts: birthdays, wedding and death anniversaries (on);
# Names' «Patronymics» (on by default: the forms ask for a patronymic, tree cards show it).
ARCHIVE_SWITCHES = (
    "dead_ages",
    "inexact_dates",
    "birthdays",
    "wedding_anniversaries",
    "death_anniversaries",
    "patronymics",
)


class ArchiveSwitch(Base):
    """A Settings switch an owner or editor set for the whole archive; every member sees the
    same. A switch with no row is at its default."""

    __tablename__ = "archive_switches"
    __table_args__ = (
        CheckConstraint(
            "switch IN (" + ", ".join(f"'{name}'" for name in ARCHIVE_SWITCHES) + ")",
            name="ck_archive_switches_switch",
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    switch: Mapped[str] = mapped_column(String(32), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean)
    updated_at: Mapped[datetime] = _updated_at()


NAME_FORM_MATCHES = ("exact", "ending")


class PatronymicRule(_Versioned, UUIDv7PrimaryKeyMixin, WorkspaceOwnedMixin, Base):
    """A child's patronymic from the father's given name: an exact name, or an ending
    ('' for any) that the son's and the daughter's endings replace. Data the members
    edit; ``name_key`` is the NFC-casefolded ``name`` (``app.domain.name_forms``)."""

    __tablename__ = "patronymic_rules"
    __table_args__ = (
        UniqueConstraint("workspace_id", "kind", "name_key", name="uq_patronymic_rules_name"),
        CheckConstraint(_one_of("kind", NAME_FORM_MATCHES), name="ck_patronymic_rules_kind"),
        CheckConstraint("kind = 'ending' OR name <> ''", name="ck_patronymic_rules_exact_name"),
        CheckConstraint("son <> '' AND daughter <> ''", name="ck_patronymic_rules_forms"),
    )

    # exact | ending
    kind: Mapped[str] = mapped_column(String(8))
    name: Mapped[str] = mapped_column(String(60))
    name_key: Mapped[str] = mapped_column(String(60))
    son: Mapped[str] = mapped_column(String(60))
    daughter: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()
    updated_by_id: Mapped[UUID | None] = uuid7_foreign_key(
        "users.id", nullable=True, ondelete="SET NULL"
    )


class SurnameRule(_Versioned, UUIDv7PrimaryKeyMixin, WorkspaceOwnedMixin, Base):
    """A masculine surname ending and the feminine ending that replaces it."""

    __tablename__ = "surname_rules"
    __table_args__ = (
        UniqueConstraint("workspace_id", "masculine_key", name="uq_surname_rules_masculine"),
        CheckConstraint("masculine <> '' AND feminine <> ''", name="ck_surname_rules_forms"),
    )

    masculine: Mapped[str] = mapped_column(String(60))
    masculine_key: Mapped[str] = mapped_column(String(60))
    feminine: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()
    updated_by_id: Mapped[UUID | None] = uuid7_foreign_key(
        "users.id", nullable=True, ondelete="SET NULL"
    )


MEDIA_KINDS = ("photo", "scan", "document")


def _region_checks(table: str, prefix: str) -> tuple:
    """A rectangle in fractions of the upright image (all four or none)."""

    columns = [f"{prefix}_{part}" for part in ("x", "y", "w", "h")]
    return (
        CheckConstraint(
            " AND ".join(f"{column} IS NULL" for column in columns)
            + " OR "
            + " AND ".join(f"{column} IS NOT NULL" for column in columns),
            name=f"ck_{table}_{prefix}_all_or_none",
        ),
        CheckConstraint(
            f"{prefix}_x IS NULL OR ({prefix}_x >= 0 AND {prefix}_y >= 0"
            f" AND {prefix}_w > 0 AND {prefix}_h > 0"
            f" AND {prefix}_x + {prefix}_w <= 1.000001 AND {prefix}_y + {prefix}_h <= 1.000001)",
            name=f"ck_{table}_{prefix}_inside",
        ),
    )


class Media(
    FormVersioned,
    _DateColumns,
    UUIDv7PrimaryKeyMixin,
    WorkspaceOwnedMixin,
    UUIDv7ActorAuditMixin,
    Base,
):
    """A photo, a document scan or another document (GEDCOM OBJE). The stored
    bytes live in the file store under the row's id (``app.ports.files``);
    ``created_by_id`` is who uploaded it."""

    __tablename__ = "media"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_media_id_workspace"),
        _place_key("media"),
        CheckConstraint(_one_of("kind", MEDIA_KINDS), name="ck_media_kind"),
        CheckConstraint("size_bytes >= 0", name="ck_media_size"),
        CheckConstraint("(width IS NULL) = (height IS NULL)", name="ck_media_dimensions_pair"),
        CheckConstraint("(latitude IS NULL) = (longitude IS NULL)", name="ck_media_location_pair"),
        CheckConstraint(
            "latitude IS NULL OR (latitude >= -90 AND latitude <= 90)", name="ck_media_latitude"
        ),
        CheckConstraint(
            "longitude IS NULL OR (longitude >= -180 AND longitude <= 180)",
            name="ck_media_longitude",
        ),
        *_date_columns_checks("media"),
        Index("ix_media_workspace_sort", "workspace_id", "date_sort_key"),
        Index("ix_media_workspace_created", "workspace_id", "created_at"),
        Index("ix_media_workspace_place", "workspace_id", "place_id"),
        Index(
            "ix_media_workspace_waiting",
            "workspace_id",
            "waiting_name",
            postgresql_where=text("waiting_name IS NOT NULL"),
            sqlite_where=text("waiting_name IS NOT NULL"),
        ),
    )

    kind: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    place_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    # The uploaded file's name, as display metadata only (never a path).
    file_name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    # The upright image's size; NULL for a PDF or a text document.
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Where the photo was taken, from the original's EXIF GPS
    # (``application.media.gps``); shown only on the map.
    latitude: Mapped[float | None] = mapped_column(Double, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Double, nullable=True)
    # Whether the original's GPS has been read. Upload and import read it
    # as they decode the image and say so; any other row (one stored before
    # the columns existed) is read once by the backfill at startup.
    gps_read: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # The name of the missing files it may be, with different paths, until a member says
    # which (``application.imports.waiting``); NULL for every other item.
    waiting_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()


class MediaLink(UUIDv7PrimaryKeyMixin, WorkspaceOwnedMixin, Base):
    """A media item shown with one person, event, source or family, at a
    position among that target's media. A person's link may name where they
    are on the photo (``region_*``)."""

    __tablename__ = "media_links"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_media_links_id_workspace"),
        ForeignKeyConstraint(
            ["media_id", "workspace_id"],
            ["media.id", "media.workspace_id"],
            name="fk_media_links_media_workspace",
            ondelete="CASCADE",
        ),
        _person_key("person_id", "media_links", cascade=True),
        ForeignKeyConstraint(
            ["event_id", "workspace_id"],
            ["events.id", "events.workspace_id"],
            name="fk_media_links_event_workspace",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["source_id", "workspace_id"],
            ["sources.id", "sources.workspace_id"],
            name="fk_media_links_source_workspace",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["family_id", "workspace_id"],
            ["families.id", "families.workspace_id"],
            name="fk_media_links_family_workspace",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "(CASE WHEN person_id IS NULL THEN 0 ELSE 1 END)"
            " + (CASE WHEN event_id IS NULL THEN 0 ELSE 1 END)"
            " + (CASE WHEN source_id IS NULL THEN 0 ELSE 1 END)"
            " + (CASE WHEN family_id IS NULL THEN 0 ELSE 1 END) = 1",
            name="ck_media_links_one_target",
        ),
        CheckConstraint(
            "region_x IS NULL OR person_id IS NOT NULL", name="ck_media_links_region_person"
        ),
        *_region_checks("media_links", "region"),
        CheckConstraint("position >= 0", name="ck_media_links_position"),
        UniqueConstraint("media_id", "person_id", name="uq_media_links_media_person"),
        UniqueConstraint("media_id", "event_id", name="uq_media_links_media_event"),
        UniqueConstraint("media_id", "source_id", name="uq_media_links_media_source"),
        UniqueConstraint("media_id", "family_id", name="uq_media_links_media_family"),
        Index("ix_media_links_workspace_media", "workspace_id", "media_id"),
        Index("ix_media_links_workspace_person", "workspace_id", "person_id", "position"),
        Index("ix_media_links_workspace_event", "workspace_id", "event_id", "position"),
        Index("ix_media_links_workspace_source", "workspace_id", "source_id", "position"),
        Index("ix_media_links_workspace_family", "workspace_id", "family_id", "position"),
    )

    media_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True))
    person_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    event_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    family_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    position: Mapped[int] = mapped_column(Integer)
    region_x: Mapped[float | None] = mapped_column(Double, nullable=True)
    region_y: Mapped[float | None] = mapped_column(Double, nullable=True)
    region_w: Mapped[float | None] = mapped_column(Double, nullable=True)
    region_h: Mapped[float | None] = mapped_column(Double, nullable=True)
    created_at: Mapped[datetime] = _created_at()


class Portrait(UUIDv7PrimaryKeyMixin, WorkspaceOwnedMixin, Base):
    """A person's portrait: a square crop of a photo linked to them. Each
    change is a new row (a new id), and the rendered square is stored in the
    file store under that id; deleting the link (with its person or its
    media) deletes the portrait."""

    __tablename__ = "portraits"
    __table_args__ = (
        UniqueConstraint("workspace_id", "person_id", name="uq_portraits_workspace_person"),
        _person_key("person_id", "portraits", cascade=True),
        ForeignKeyConstraint(
            ["link_id", "workspace_id"],
            ["media_links.id", "media_links.workspace_id"],
            name="fk_portraits_link_workspace",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["media_id", "workspace_id"],
            ["media.id", "media.workspace_id"],
            name="fk_portraits_media_workspace",
            ondelete="CASCADE",
        ),
        *_region_checks("portraits", "crop"),
        CheckConstraint("crop_x IS NOT NULL", name="ck_portraits_crop_required"),
        Index("ix_portraits_workspace_media", "workspace_id", "media_id"),
    )

    person_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True))
    media_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True))
    link_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True))
    crop_x: Mapped[float] = mapped_column(Double)
    crop_y: Mapped[float] = mapped_column(Double)
    crop_w: Mapped[float] = mapped_column(Double)
    crop_h: Mapped[float] = mapped_column(Double)
    created_at: Mapped[datetime] = _created_at()


IMPORT_STATUSES = (
    "ready",
    "queued",
    "running",
    "done",
    "failed",
    "cancelled",
    "undoing",
    "undone",
)
IMPORT_JOBS = ("import", "undo")


class GedcomImport(UUIDv7PrimaryKeyMixin, WorkspaceOwnedMixin, UUIDv7ActorAuditMixin, Base):
    """One uploaded GEDCOM file and its import into the archive as new records.

    ``ready``: uploaded and previewed, nothing written. ``queued`` /
    ``running``: the background worker holds it through the kit's
    ``LeaseQueue`` columns, ``job`` says what for (``import``, or ``undo``
    of a finished one). ``done`` / ``failed`` / ``cancelled`` close an import
    (a cancelled one has removed what it wrote), ``undone`` an undo. The
    uploaded file waits under the file store until the import ends.
    ``created_by_id`` is who uploaded it.
    """

    __tablename__ = "gedcom_imports"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_gedcom_imports_id_workspace"),
        CheckConstraint(_one_of("status", IMPORT_STATUSES), name="ck_gedcom_imports_status"),
        CheckConstraint(_one_of("job", IMPORT_JOBS), name="ck_gedcom_imports_job"),
        CheckConstraint("size_bytes >= 0", name="ck_gedcom_imports_size"),
        Index("ix_gedcom_imports_workspace_created", "workspace_id", "created_at", "id"),
        Index("ix_gedcom_imports_available", "available_at"),
    )

    status: Mapped[str] = mapped_column(String(16), default="ready", server_default="ready")
    job: Mapped[str] = mapped_column(String(16), default="import", server_default="import")
    file_name: Mapped[str] = mapped_column(String(255))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    # The character set the user chose over the detected one (NULL: detected).
    encoding: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # What the file holds, measured at upload; what the run did so far.
    preview: Mapped[dict] = mapped_column(json_type(), default=dict)
    result: Mapped[dict] = mapped_column(json_type(), default=dict)
    total: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    done: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # The kit's lease columns (``LeaseQueue``); ``available_at`` NULL = not queued.
    lease_token: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = _updated_at()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    undone_by_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


GEDCOM_RECORD_KINDS = (
    "person",
    "name",
    "family",
    "child",
    "event",
    "source",
    "repository",
    "place",
    "media",
    "media_link",
    "citation",
    "record",
)


class GedcomRecord(UUIDv7PrimaryKeyMixin, WorkspaceOwnedMixin, Base):
    """What an imported record was in its GEDCOM file: the import that made
    it, its original xref and every line the archive has no column for
    (``data``: ``ext`` raw lines, ``orig`` hints to write it back the way it
    came). ``record`` rows hold whole records of a kind the archive does not
    have (SUBM, a program's own ``_xxx``). ``child`` rows are a child link,
    keyed by the child with the family in ``part_id``. The export reads them;
    undoing the import deletes what they name."""

    __tablename__ = "gedcom_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["import_id", "workspace_id"],
            ["gedcom_imports.id", "gedcom_imports.workspace_id"],
            name="fk_gedcom_records_import_workspace",
            ondelete="CASCADE",
        ),
        CheckConstraint(_one_of("kind", GEDCOM_RECORD_KINDS), name="ck_gedcom_records_kind"),
        UniqueConstraint(
            "workspace_id", "kind", "record_id", "part_id", name="uq_gedcom_records_record"
        ),
        Index("ix_gedcom_records_import_kind", "import_id", "kind"),
        Index("ix_gedcom_records_workspace_record", "workspace_id", "record_id"),
    )

    import_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(16))
    record_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True))
    # The family of a ``child`` row; else a fixed zero id (so the key is unique).
    part_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True))
    xref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    data: Mapped[dict | None] = mapped_column(json_type(), nullable=True)


class MissingMedia(UUIDv7PrimaryKeyMixin, WorkspaceOwnedMixin, Base):
    """A media file an imported record points to that was not in the upload.
    It keeps the original path and where it was shown (``links``: the
    people, events, sources and families, with a person's crop), until the
    file is uploaded and becomes a media item with those links."""

    __tablename__ = "missing_media"
    __table_args__ = (
        ForeignKeyConstraint(
            ["import_id", "workspace_id"],
            ["gedcom_imports.id", "gedcom_imports.workspace_id"],
            name="fk_missing_media_import_workspace",
            ondelete="CASCADE",
        ),
        Index("ix_missing_media_import", "import_id"),
        Index("ix_missing_media_workspace_created", "workspace_id", "created_at"),
    )

    import_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True))
    path: Mapped[str] = mapped_column(String(1000))
    # The base name it is matched by, case-folded.
    file_key: Mapped[str] = mapped_column(String(255))
    title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    form: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Why it is missing: not_in_upload, too_large, unreadable, unsupported.
    reason: Mapped[str] = mapped_column(String(32), default="not_in_upload")
    links: Mapped[list] = mapped_column(json_type(), default=list)
    data: Mapped[dict | None] = mapped_column(json_type(), nullable=True)
    created_at: Mapped[datetime] = _created_at()


class Notification(NotificationMixin, Base):
    """A notification in an account's inbox behind the bell (backend-kit's
    notifications): unique per account by its dedupe key, gone with the
    account or its archive."""

    __tablename__ = "notifications"


class NotificationDelivery(NotificationDeliveryMixin, Base):
    """A notification on its way to a device (Web Push), retried by the
    delivery worker under a lease."""

    __tablename__ = "notification_deliveries"


class NotificationPreference(NotificationPreferenceMixin, Base):
    """An account's choice of one event on one channel; no row is the
    event's default (app/application/notices/events.py)."""

    __tablename__ = "notification_preferences"


class NotificationSettings(NotificationSettingsMixin, Base):
    """An account's quiet hours, on its Preferences zone's clock, and its own
    ntfy topic with an optional access token, stored encrypted."""

    __tablename__ = "notification_settings"
    # The purpose is part of every stored envelope (0029_encrypted_ntfy_tokens).
    __ntfy_token_type__ = EncryptedText("notification_settings.ntfy_token")


class PushSubscription(UUIDv7PushSubscriptionMixin, Base):
    """A browser's Web Push subscription (the kit's store and routes)."""

    __tablename__ = "push_subscriptions"


class DailyNoticeSettings(DailyNoticeSettingsMixin, Base):
    """The time of an account's daily notices (backend-kit's daily notices:
    09:00 until it picks one), on its Preferences zone's clock. One per
    account, for every archive it is a member of."""

    __tablename__ = "daily_notice_settings"


class DailyNoticeState(DailyNoticeStateMixin, Base):
    """The day an account last got an archive's daily notices (backend-kit's
    claim): taken in the transaction that stores them, so a restart or a
    second replica never tells a day twice."""

    __tablename__ = "daily_notice_state"
