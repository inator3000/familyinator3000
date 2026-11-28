"""Settings → Instance, hashed invite codes, the instance's admin, account
pictures and single sign-on

Revision ID: 0026_instance_admin
Revises: 0025_workspace_management
Create Date: 2026-11-28 19:20:00.000000

What changes in existing data, and only this (no row moves between
workspaces, every account keeps its workspaces):

- ``invite_codes``: a new ``code_hint`` column, and every code replaced by
  its SHA-256 (backend-kit ``hash_plaintext_invite_codes``, prefix
  ``FAMILY``). Unused codes keep redeeming however they are typed
  (``WI-XXXX-…`` from older kits too); the table no longer holds a code
  anyone could read, and a list shows only the last four characters.
  Offline SQL (``--sql``) cannot hash: it revokes the plaintext codes instead
  (issue new ones).
- ``users``: three new NULL columns (``disabled_at``, ``password_reset_hash``,
  ``password_reset_expires_at``); no account is disabled and none has a
  reset code. If no account is an admin, the oldest account (``created_at``,
  then ``id``) becomes the admin, as the first account registered with
  ``BOOTSTRAP_CODE`` is on a new install. An instance that already has an
  admin keeps its roles as they are.

``user_avatars`` (backend-kit ``avatars``: one picture per account, at most
256 KiB, deleted with it) and ``oidc_identities`` (backend-kit ``oidc``: which
single sign-on account signs which user in; unused until OIDC_ISSUER and
OIDC_CLIENT_ID are set) are new and start empty.

``kit_settings`` is new. On an install with accounts it starts with
``invites.creators = "all"``: everyone may still create invites, as before,
until an admin changes it (Settings → Registration). Registration stays
invite-only (the kit's default). A new, empty install keeps the kit's
default for invites too: only the admin creates them.

On SQLite (tests and local runs) ``users`` is altered in place, never
rebuilt: a rebuild would drop the table its archives reference. The reset
code's uniqueness is a unique index there, a unique constraint on
PostgreSQL.

The downgrade drops the new tables and columns (pictures and SSO links are
gone). Invites stay hashed (the codes cannot be recovered), so on the older
release they no longer redeem; the admin role stays where it was given. An
upgrade after such a downgrade keeps those hashes as they are (their hint is
unknown, ``----``) and the invites redeem again.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import context, op
from inator_backend_kit import hash_plaintext_invite_codes
from inator_backend_kit.models import timestamp_now

# revision identifiers, used by Alembic.
revision: str = "0026_instance_admin"
down_revision: Union[str, Sequence[str], None] = "0025_workspace_management"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INVITE_CODE_PREFIX = "FAMILY"
RESET_UNIQUE = "uq_users_password_reset_hash"
USER_COLUMNS = ("disabled_at", "password_reset_hash", "password_reset_expires_at")
INVITES = sa.table(
    "invite_codes",
    sa.column("id", sa.Uuid()),
    sa.column("code", sa.String()),
    sa.column("code_hint", sa.String()),
    sa.column("revoked_at", sa.DateTime(timezone=True)),
)
KIT_SETTINGS = sa.table(
    "kit_settings",
    sa.column("key", sa.String()),
    sa.column("value", sa.JSON()),
)
USERS = sa.table(
    "users",
    sa.column("id", sa.Uuid()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("is_admin", sa.Boolean()),
)


def _sqlite() -> bool:
    return context.get_context().dialect.name == "sqlite"


def upgrade() -> None:
    op.add_column("users", sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("password_reset_hash", sa.String(length=64), nullable=True))
    op.add_column(
        "users", sa.Column("password_reset_expires_at", sa.DateTime(timezone=True), nullable=True)
    )
    if _sqlite():
        op.create_index(RESET_UNIQUE, "users", ["password_reset_hash"], unique=True)
    else:
        op.create_unique_constraint(RESET_UNIQUE, "users", ["password_reset_hash"])

    op.add_column("invite_codes", sa.Column("code_hint", sa.String(length=8), nullable=True))
    # A code that is already its SHA-256 was hashed by this revision before a
    # downgrade dropped ``code_hint``; hashing it again would lock out the
    # invite it stands for. It keeps its hash (no plaintext code is 64
    # lowercase hex characters) and an unknown hint.
    if _sqlite():
        hashed = sa.and_(
            sa.func.length(INVITES.c.code) == 64,
            INVITES.c.code.op("NOT GLOB")("*[^0-9a-f]*"),
        )
    else:
        hashed = INVITES.c.code.op("~")("^[0-9a-f]{64}$")
    op.execute(
        sa.update(INVITES).where(INVITES.c.code_hint.is_(None), hashed).values(code_hint="----")
    )
    if context.is_offline_mode():
        # Offline SQL reads no rows, so it cannot compute the kit's hash: a
        # code still in plaintext is revoked instead and its text replaced, so
        # the table keeps no code anyone could read.
        op.execute(
            sa.update(INVITES)
            .where(INVITES.c.code_hint.is_(None))
            .values(
                code=sa.literal("revoked:") + sa.cast(INVITES.c.id, sa.String()),
                code_hint="----",
                revoked_at=sa.func.coalesce(INVITES.c.revoked_at, sa.func.now()),
            )
        )
    else:
        hash_plaintext_invite_codes(op.get_bind(), prefix=INVITE_CODE_PREFIX)

    op.create_table(
        "kit_settings",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=timestamp_now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("key"),
    )
    # Every account could create invites before this revision: an install
    # with accounts keeps that (one SQL statement, so offline --sql too).
    # The value is the JSON text "all"; SQLite stores JSON as that text (a
    # CAST AS JSON there would give it numeric affinity).
    all_creators = sa.literal('"all"', sa.String())
    if not _sqlite():
        all_creators = sa.cast(all_creators, sa.JSON())
    op.execute(
        sa.insert(KIT_SETTINGS).from_select(
            ["key", "value"],
            sa.select(sa.literal("invites.creators", sa.String()), all_creators).where(
                sa.exists().select_from(USERS)
            ),
        )
    )
    op.create_table(
        "user_avatars",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("image", sa.LargeBinary(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=timestamp_now(), nullable=False
        ),
        sa.CheckConstraint("length(image) BETWEEN 1 AND 262144", name="ck_user_avatars_image_size"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "oidc_identities",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("issuer", sa.String(length=512), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=timestamp_now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("issuer", "subject", name="uq_oidc_identities_issuer_subject"),
        sa.UniqueConstraint("user_id", "issuer", name="uq_oidc_identities_user_issuer"),
    )
    op.create_index("ix_oidc_identities_user_id", "oidc_identities", ["user_id"])

    # The oldest account becomes the admin, only where no account is one.
    # The subqueries read the table under their own names, so neither can be
    # taken as the row being updated.
    first, admins = USERS.alias("oldest_user"), USERS.alias("admin_user")
    oldest = (
        sa.select(first.c.id).order_by(first.c.created_at, first.c.id).limit(1).scalar_subquery()
    )
    no_admin = ~sa.exists().where(admins.c.is_admin.is_(True))
    op.execute(sa.update(USERS).where(USERS.c.id == oldest, no_admin).values(is_admin=True))


def downgrade() -> None:
    op.drop_index("ix_oidc_identities_user_id", table_name="oidc_identities")
    op.drop_table("oidc_identities")
    op.drop_table("user_avatars")
    op.drop_table("kit_settings")
    op.drop_column("invite_codes", "code_hint")
    if _sqlite():
        op.drop_index(RESET_UNIQUE, table_name="users")
    else:
        op.drop_constraint(RESET_UNIQUE, "users", type_="unique")
    for name in reversed(USER_COLUMNS):
        op.drop_column("users", name)
