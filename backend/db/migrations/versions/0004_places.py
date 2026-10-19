"""places

Revision ID: 0004_places
Revises: 0003_sources
Create Date: 2026-10-19 23:30:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from inator_backend_kit import uuid7


# revision identifiers, used by Alembic.
revision: str = "0004_places"
down_revision: Union[str, Sequence[str], None] = "0003_sources"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_QUALIFIERS = (
    "'exact', 'about', 'calculated', 'estimated', 'before', 'after', 'between', 'from_to', "
    "'from', 'to'"
)
_TYPES = "'country', 'region', 'district', 'settlement', 'parish', 'building', 'cemetery', 'other'"


def _date_columns() -> list[sa.Column]:
    return [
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
    ]


def _date_checks(table: str) -> list[sa.CheckConstraint]:
    return [
        sa.CheckConstraint(
            "date_calendar IS NULL OR date_calendar IN ('gregorian', 'julian')",
            name=f"ck_{table}_date_calendar_value",
        ),
        sa.CheckConstraint(
            f"date_qualifier IS NULL OR date_qualifier IN ({_QUALIFIERS})",
            name=f"ck_{table}_date_qualifier",
        ),
        sa.CheckConstraint(
            "(date_qualifier IS NULL) = (date_calendar IS NULL)",
            name=f"ck_{table}_date_calendar",
        ),
        sa.CheckConstraint(
            "date_earliest IS NULL OR date_latest IS NULL OR date_earliest <= date_latest",
            name=f"ck_{table}_date_bounds",
        ),
    ]


def _owned_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
    ]


def upgrade() -> None:
    """Three new tables (places, place_names, place_parents) and a nullable
    place_id on events and sources. Every distinct non-empty place_text of a
    workspace (events and sources together) becomes one settlement with that
    text as its only name, and the rows that wrote it link to it; place_text
    itself is kept as the record's wording."""

    op.create_table(
        "places",
        sa.Column("type", sa.String(length=16), server_default="settlement", nullable=False),
        sa.Column("latitude", sa.Double(), nullable=True),
        sa.Column("longitude", sa.Double(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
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
        *_owned_columns(),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("updated_by_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint(f"type IN ({_TYPES})", name="ck_places_type"),
        sa.CheckConstraint(
            "(latitude IS NULL) = (longitude IS NULL)", name="ck_places_coordinates_pair"
        ),
        sa.CheckConstraint(
            "latitude IS NULL OR (latitude >= -90 AND latitude <= 90)", name="ck_places_latitude"
        ),
        sa.CheckConstraint(
            "longitude IS NULL OR (longitude >= -180 AND longitude <= 180)",
            name="ck_places_longitude",
        ),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["updated_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "workspace_id", name="uq_places_id_workspace"),
    )
    op.create_index(op.f("ix_places_workspace_id"), "places", ["workspace_id"], unique=False)
    op.create_table(
        "place_names",
        sa.Column("place_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=500), nullable=False),
        sa.Column("lang", sa.String(length=16), nullable=True),
        *_date_columns(),
        *_owned_columns(),
        *_date_checks("place_names"),
        sa.CheckConstraint("position >= 0", name="ck_place_names_position"),
        sa.ForeignKeyConstraint(
            ["place_id", "workspace_id"],
            ["places.id", "places.workspace_id"],
            name="fk_place_names_place_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_place_names_workspace_id"), "place_names", ["workspace_id"], unique=False
    )
    op.create_index(
        "ix_place_names_workspace_place",
        "place_names",
        ["workspace_id", "place_id", "position"],
        unique=False,
    )
    op.create_table(
        "place_parents",
        sa.Column("place_id", sa.Uuid(), nullable=False),
        sa.Column("parent_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        *_date_columns(),
        *_owned_columns(),
        *_date_checks("place_parents"),
        sa.CheckConstraint("place_id <> parent_id", name="ck_place_parents_not_self"),
        sa.CheckConstraint("position >= 0", name="ck_place_parents_position"),
        sa.ForeignKeyConstraint(
            ["place_id", "workspace_id"],
            ["places.id", "places.workspace_id"],
            name="fk_place_parents_place_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parent_id", "workspace_id"],
            ["places.id", "places.workspace_id"],
            name="fk_place_parents_parent_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_place_parents_workspace_id"), "place_parents", ["workspace_id"], unique=False
    )
    op.create_index(
        "ix_place_parents_workspace_place",
        "place_parents",
        ["workspace_id", "place_id", "position"],
        unique=False,
    )
    op.create_index(
        "ix_place_parents_workspace_parent",
        "place_parents",
        ["workspace_id", "parent_id"],
        unique=False,
    )
    for table in ("events", "sources"):
        op.add_column(table, sa.Column("place_id", sa.Uuid(), nullable=True))
        op.create_foreign_key(
            f"fk_{table}_place_workspace",
            table,
            "places",
            ["place_id", "workspace_id"],
            ["id", "workspace_id"],
        )
        op.create_index(
            f"ix_{table}_workspace_place", table, ["workspace_id", "place_id"], unique=False
        )
    _places_from_text()


def _places_from_text() -> None:
    bind = op.get_bind()
    places = sa.table(
        "places",
        sa.column("id", sa.Uuid()),
        sa.column("workspace_id", sa.Uuid()),
        sa.column("type", sa.String()),
    )
    names = sa.table(
        "place_names",
        sa.column("id", sa.Uuid()),
        sa.column("workspace_id", sa.Uuid()),
        sa.column("place_id", sa.Uuid()),
        sa.column("position", sa.Integer()),
        sa.column("name", sa.String()),
    )
    found: dict[tuple, dict[str, list]] = {}
    tables = {}
    for table_name in ("events", "sources"):
        table = sa.table(
            table_name,
            sa.column("id", sa.Uuid()),
            sa.column("workspace_id", sa.Uuid()),
            sa.column("place_text", sa.String()),
            sa.column("place_id", sa.Uuid()),
        )
        tables[table_name] = table
        rows = bind.execute(
            sa.select(table.c.id, table.c.workspace_id, table.c.place_text).where(
                table.c.place_text.is_not(None)
            )
        )
        for row_id, workspace_id, text in rows:
            text = text.strip()
            if text:
                found.setdefault((workspace_id, text), {"events": [], "sources": []})[
                    table_name
                ].append(row_id)
    links: dict[str, list[dict]] = {"events": [], "sources": []}
    for workspace_id, text in sorted(found, key=lambda key: (str(key[0]), key[1])):
        place_id = uuid7()
        bind.execute(
            places.insert().values(id=place_id, workspace_id=workspace_id, type="settlement")
        )
        bind.execute(
            names.insert().values(
                id=uuid7(), workspace_id=workspace_id, place_id=place_id, position=0, name=text
            )
        )
        for table_name, row_ids in found[(workspace_id, text)].items():
            links[table_name] += [{"row_id": row_id, "new_place": place_id} for row_id in row_ids]
    for table_name, params in links.items():
        if params:
            table = tables[table_name]
            bind.execute(
                table.update()
                .where(table.c.id == sa.bindparam("row_id"))
                .values(place_id=sa.bindparam("new_place")),
                params,
            )


def downgrade() -> None:
    """Downgrade schema (place_text was kept, so events and sources keep
    their wording; the places themselves go)."""
    for table in ("sources", "events"):
        op.drop_index(f"ix_{table}_workspace_place", table_name=table)
        op.drop_constraint(f"fk_{table}_place_workspace", table, type_="foreignkey")
        op.drop_column(table, "place_id")
    op.drop_index("ix_place_parents_workspace_parent", table_name="place_parents")
    op.drop_index("ix_place_parents_workspace_place", table_name="place_parents")
    op.drop_index(op.f("ix_place_parents_workspace_id"), table_name="place_parents")
    op.drop_table("place_parents")
    op.drop_index("ix_place_names_workspace_place", table_name="place_names")
    op.drop_index(op.f("ix_place_names_workspace_id"), table_name="place_names")
    op.drop_table("place_names")
    op.drop_index(op.f("ix_places_workspace_id"), table_name="places")
    op.drop_table("places")
