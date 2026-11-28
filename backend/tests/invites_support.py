"""An invite as Settings → Invites makes one, for tests that register accounts.

Familyinator keeps only an invite's hash, and while no account exists
registration takes the bootstrap code instead of an invite. So the invite is
made by the instance's admin: an account that exists before the test's own
registrations, which therefore run in invite mode as they do in production.
"""

from __future__ import annotations

from inator_backend_kit import generate_invite_code, hash_invite_code
from inator_backend_kit.invite_codes import invite_code_hint
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import InviteCode, KitSetting, User

PREFIX = "FAMILY"
ADMIN = "instance-admin"


async def instance_admin(db: AsyncSession) -> User:
    """The instance's admin, made once per database; it never signs in (its
    password hash matches no password)."""

    admin = await db.scalar(select(User).where(User.username == ADMIN))
    if admin is None:
        admin = User(username=ADMIN, password_hash="!", is_admin=True)
        db.add(admin)
        await db.flush()
    return admin


async def admins_invite(db: AsyncSession) -> str:
    """An unused invite code the admin made, committed; the plaintext, once."""

    admin = await instance_admin(db)
    code = generate_invite_code(PREFIX)
    db.add(
        InviteCode(
            code=hash_invite_code(code, PREFIX),
            code_hint=invite_code_hint(code, PREFIX),
            created_by_user_id=admin.id,
        )
    )
    await db.commit()
    return code


async def everyone_creates_invites(db: AsyncSession) -> None:
    """Every account may create invites, as on an install that had accounts
    before ``0026_instance_admin`` (it keeps ``invites.creators = "all"``)."""

    db.add(KitSetting(key="invites.creators", value="all"))
    await db.commit()
