from __future__ import annotations

from uuid import UUID

from inator_backend_kit import (
    UUIDv7ApiTokenMixin,
    UUIDv7AuthUserMixin,
    UUIDv7BrowserSessionMixin,
    UUIDv7InviteCodeMixin,
    UUIDv7UserWorkspaceMixin,
    UUIDv7WorkspaceMembershipMixin,
)
from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.base import Base


class User(UUIDv7AuthUserMixin, Base):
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


class BrowserSession(UUIDv7BrowserSessionMixin, Base):
    __tablename__ = "browser_sessions"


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


class InviteCode(UUIDv7InviteCodeMixin, Base):
    __tablename__ = "invite_codes"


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
