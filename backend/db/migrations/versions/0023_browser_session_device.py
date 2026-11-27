"""browser session device: the browser a session was last used from and how it signed in

Revision ID: 0023_browser_session_device
Revises: 0022_upcoming_kind_switches
Create Date: 2026-11-27 22:00:00.000000

Four nullable columns on ``browser_sessions`` (backend-kit
``BrowserSessionClientMixin`` and ``BrowserSessionSignInMixin``), nothing
written; Settings → Security → Sessions reads them:

- ``user_agent``: the User-Agent of the session's last sign-in or refresh, at
  most 512 characters (the browser, system and device are read from it).
- ``ip_address``: the client address of that request, at most 64 characters.
- ``auth_method``: ``password`` or ``sso``, recorded when the session signs
  in and kept by every refresh.
- ``auth_provider``: for single sign-on, the provider's name, at most 64
  characters.

A session signed in before this upgrade shows "Unknown device" until its next
refresh and no sign-in method for as long as it lasts. Additive: every session
stays signed in. The downgrade drops the four columns; the sessions stay signed
in, the list loses their device, address and method.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0023_browser_session_device"
down_revision: Union[str, Sequence[str], None] = "0022_upcoming_kind_switches"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMNS = (
    ("user_agent", 512),
    ("ip_address", 64),
    ("auth_method", 16),
    ("auth_provider", 64),
)


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("browser_sessions") as batch:
        for name, length in COLUMNS:
            batch.add_column(sa.Column(name, sa.String(length=length), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("browser_sessions") as batch:
        for name, _length in reversed(COLUMNS):
            batch.drop_column(name)
