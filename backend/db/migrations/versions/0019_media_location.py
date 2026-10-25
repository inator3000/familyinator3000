"""media location

Revision ID: 0019_media_location
Revises: 0018_suggestion_groups_off
Create Date: 2026-10-25 15:00:00.000000

Where a photo was taken, for the map: ``media.latitude`` / ``media.longitude`` from the
original's EXIF GPS, and ``media.gps_read`` saying it has been read. Upload and import read
it from now on. The photos stored before are read once by the app at startup
(``application.media.gps.backfill``), not here: a migration has no file store and runs
while the app is stopped, so reading every original would lengthen the deploy's downtime
and one bad file could fail it. Rows that are no image (a PDF, a text) have nothing to
read and are marked read here.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0019_media_location"
down_revision: Union[str, Sequence[str], None] = "0018_suggestion_groups_off"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_CHECKS = (
    ("ck_media_location_pair", "(latitude IS NULL) = (longitude IS NULL)"),
    ("ck_media_latitude", "latitude IS NULL OR (latitude >= -90 AND latitude <= 90)"),
    ("ck_media_longitude", "longitude IS NULL OR (longitude >= -180 AND longitude <= 180)"),
)


def upgrade() -> None:
    """Upgrade schema."""
    # Plain ADD COLUMN, never a batch rebuild: rebuilding ``media`` on SQLite drops the
    # table, and its DELETE cascades to the photo's links and portraits. The CHECKs go on
    # PostgreSQL only (SQLite cannot add one to an existing table without that rebuild).
    op.add_column("media", sa.Column("latitude", sa.Double(), nullable=True))
    op.add_column("media", sa.Column("longitude", sa.Double(), nullable=True))
    op.add_column(
        "media", sa.Column("gps_read", sa.Boolean(), server_default=sa.false(), nullable=False)
    )
    if op.get_bind().dialect.name != "sqlite":
        for name, condition in _CHECKS:
            op.create_check_constraint(name, "media", condition)
    op.execute("UPDATE media SET gps_read = true WHERE content_type NOT LIKE 'image/%'")


def downgrade() -> None:
    """Downgrade schema."""
    if op.get_bind().dialect.name != "sqlite":
        for name, _condition in reversed(_CHECKS):
            op.drop_constraint(name, "media", type_="check")
    op.drop_column("media", "gps_read")
    op.drop_column("media", "longitude")
    op.drop_column("media", "latitude")
