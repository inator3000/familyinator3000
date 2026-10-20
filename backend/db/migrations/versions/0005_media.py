"""media

Revision ID: 0005_media
Revises: 0004_places
Create Date: 2026-10-20 00:35:44.754205

Photos, document scans and other documents (``media``; their bytes live in
the file store, not the database), the people, events, sources and families
each is shown with (``media_links``, ordered per target, a person's optionally
with a region on the photo) and people's portraits (``portraits``: a square
crop of a linked photo). Three new tables; no existing table changes.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0005_media"
down_revision: Union[str, Sequence[str], None] = "0004_places"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "media",
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("place_id", sa.Uuid(), nullable=True),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("date_qualifier", sa.String(length=16), nullable=True),
        sa.Column("date_calendar", sa.String(length=16), nullable=True),
        sa.Column("date_start_year", sa.Integer(), nullable=True),
        sa.Column("date_start_month", sa.Integer(), nullable=True),
        sa.Column("date_start_day", sa.Integer(), nullable=True),
        sa.Column("date_end_year", sa.Integer(), nullable=True),
        sa.Column("date_end_month", sa.Integer(), nullable=True),
        sa.Column("date_end_day", sa.Integer(), nullable=True),
        sa.Column("date_phrase", sa.String(length=500), nullable=True),
        sa.Column("date_earliest", sa.Date(), nullable=True),
        sa.Column("date_latest", sa.Date(), nullable=True),
        sa.Column("date_sort_key", sa.Integer(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("updated_by_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "date_calendar IS NULL OR date_calendar IN ('gregorian', 'julian')",
            name="ck_media_date_calendar_value",
        ),
        sa.CheckConstraint(
            "date_qualifier IS NULL OR date_qualifier IN ('exact', 'about', 'calculated', 'estimated', 'before', 'after', 'between', 'from_to', 'from', 'to')",
            name="ck_media_date_qualifier",
        ),
        sa.CheckConstraint("kind IN ('photo', 'scan', 'document')", name="ck_media_kind"),
        sa.CheckConstraint(
            "(date_qualifier IS NULL) = (date_calendar IS NULL)", name="ck_media_date_calendar"
        ),
        sa.CheckConstraint("(width IS NULL) = (height IS NULL)", name="ck_media_dimensions_pair"),
        sa.CheckConstraint(
            "date_earliest IS NULL OR date_latest IS NULL OR date_earliest <= date_latest",
            name="ck_media_date_bounds",
        ),
        sa.CheckConstraint("size_bytes >= 0", name="ck_media_size"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["place_id", "workspace_id"],
            ["places.id", "places.workspace_id"],
            name="fk_media_place_workspace",
        ),
        sa.ForeignKeyConstraint(["updated_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "workspace_id", name="uq_media_id_workspace"),
    )
    op.create_index(
        "ix_media_workspace_created", "media", ["workspace_id", "created_at"], unique=False
    )
    op.create_index(op.f("ix_media_workspace_id"), "media", ["workspace_id"], unique=False)
    op.create_index("ix_media_workspace_place", "media", ["workspace_id", "place_id"], unique=False)
    op.create_index(
        "ix_media_workspace_sort", "media", ["workspace_id", "date_sort_key"], unique=False
    )
    op.create_table(
        "media_links",
        sa.Column("media_id", sa.Uuid(), nullable=False),
        sa.Column("person_id", sa.Uuid(), nullable=True),
        sa.Column("event_id", sa.Uuid(), nullable=True),
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("family_id", sa.Uuid(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("region_x", sa.Double(), nullable=True),
        sa.Column("region_y", sa.Double(), nullable=True),
        sa.Column("region_w", sa.Double(), nullable=True),
        sa.Column("region_h", sa.Double(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "(CASE WHEN person_id IS NULL THEN 0 ELSE 1 END) + (CASE WHEN event_id IS NULL THEN 0 ELSE 1 END) + (CASE WHEN source_id IS NULL THEN 0 ELSE 1 END) + (CASE WHEN family_id IS NULL THEN 0 ELSE 1 END) = 1",
            name="ck_media_links_one_target",
        ),
        sa.CheckConstraint("position >= 0", name="ck_media_links_position"),
        sa.CheckConstraint(
            "region_x IS NULL AND region_y IS NULL AND region_w IS NULL AND region_h IS NULL OR region_x IS NOT NULL AND region_y IS NOT NULL AND region_w IS NOT NULL AND region_h IS NOT NULL",
            name="ck_media_links_region_all_or_none",
        ),
        sa.CheckConstraint(
            "region_x IS NULL OR (region_x >= 0 AND region_y >= 0 AND region_w > 0 AND region_h > 0 AND region_x + region_w <= 1.000001 AND region_y + region_h <= 1.000001)",
            name="ck_media_links_region_inside",
        ),
        sa.CheckConstraint(
            "region_x IS NULL OR person_id IS NOT NULL", name="ck_media_links_region_person"
        ),
        sa.ForeignKeyConstraint(
            ["event_id", "workspace_id"],
            ["events.id", "events.workspace_id"],
            name="fk_media_links_event_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["family_id", "workspace_id"],
            ["families.id", "families.workspace_id"],
            name="fk_media_links_family_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["media_id", "workspace_id"],
            ["media.id", "media.workspace_id"],
            name="fk_media_links_media_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["person_id", "workspace_id"],
            ["people.id", "people.workspace_id"],
            name="fk_media_links_person_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id", "workspace_id"],
            ["sources.id", "sources.workspace_id"],
            name="fk_media_links_source_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "workspace_id", name="uq_media_links_id_workspace"),
        sa.UniqueConstraint("media_id", "event_id", name="uq_media_links_media_event"),
        sa.UniqueConstraint("media_id", "family_id", name="uq_media_links_media_family"),
        sa.UniqueConstraint("media_id", "person_id", name="uq_media_links_media_person"),
        sa.UniqueConstraint("media_id", "source_id", name="uq_media_links_media_source"),
    )
    op.create_index(
        "ix_media_links_workspace_event",
        "media_links",
        ["workspace_id", "event_id", "position"],
        unique=False,
    )
    op.create_index(
        "ix_media_links_workspace_family",
        "media_links",
        ["workspace_id", "family_id", "position"],
        unique=False,
    )
    op.create_index(
        op.f("ix_media_links_workspace_id"), "media_links", ["workspace_id"], unique=False
    )
    op.create_index(
        "ix_media_links_workspace_media", "media_links", ["workspace_id", "media_id"], unique=False
    )
    op.create_index(
        "ix_media_links_workspace_person",
        "media_links",
        ["workspace_id", "person_id", "position"],
        unique=False,
    )
    op.create_index(
        "ix_media_links_workspace_source",
        "media_links",
        ["workspace_id", "source_id", "position"],
        unique=False,
    )
    op.create_table(
        "portraits",
        sa.Column("person_id", sa.Uuid(), nullable=False),
        sa.Column("media_id", sa.Uuid(), nullable=False),
        sa.Column("link_id", sa.Uuid(), nullable=False),
        sa.Column("crop_x", sa.Double(), nullable=False),
        sa.Column("crop_y", sa.Double(), nullable=False),
        sa.Column("crop_w", sa.Double(), nullable=False),
        sa.Column("crop_h", sa.Double(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("crop_x IS NOT NULL", name="ck_portraits_crop_required"),
        sa.CheckConstraint(
            "crop_x IS NULL AND crop_y IS NULL AND crop_w IS NULL AND crop_h IS NULL OR crop_x IS NOT NULL AND crop_y IS NOT NULL AND crop_w IS NOT NULL AND crop_h IS NOT NULL",
            name="ck_portraits_crop_all_or_none",
        ),
        sa.CheckConstraint(
            "crop_x IS NULL OR (crop_x >= 0 AND crop_y >= 0 AND crop_w > 0 AND crop_h > 0 AND crop_x + crop_w <= 1.000001 AND crop_y + crop_h <= 1.000001)",
            name="ck_portraits_crop_inside",
        ),
        sa.ForeignKeyConstraint(
            ["link_id", "workspace_id"],
            ["media_links.id", "media_links.workspace_id"],
            name="fk_portraits_link_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["media_id", "workspace_id"],
            ["media.id", "media.workspace_id"],
            name="fk_portraits_media_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["person_id", "workspace_id"],
            ["people.id", "people.workspace_id"],
            name="fk_portraits_person_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "person_id", name="uq_portraits_workspace_person"),
    )
    op.create_index(op.f("ix_portraits_workspace_id"), "portraits", ["workspace_id"], unique=False)
    op.create_index(
        "ix_portraits_workspace_media", "portraits", ["workspace_id", "media_id"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema (the stored files stay on disk, unreferenced)."""
    op.drop_index("ix_portraits_workspace_media", table_name="portraits")
    op.drop_index(op.f("ix_portraits_workspace_id"), table_name="portraits")
    op.drop_table("portraits")
    op.drop_index("ix_media_links_workspace_source", table_name="media_links")
    op.drop_index("ix_media_links_workspace_person", table_name="media_links")
    op.drop_index("ix_media_links_workspace_media", table_name="media_links")
    op.drop_index(op.f("ix_media_links_workspace_id"), table_name="media_links")
    op.drop_index("ix_media_links_workspace_family", table_name="media_links")
    op.drop_index("ix_media_links_workspace_event", table_name="media_links")
    op.drop_table("media_links")
    op.drop_index("ix_media_workspace_sort", table_name="media")
    op.drop_index("ix_media_workspace_place", table_name="media")
    op.drop_index(op.f("ix_media_workspace_id"), table_name="media")
    op.drop_index("ix_media_workspace_created", table_name="media")
    op.drop_table("media")
