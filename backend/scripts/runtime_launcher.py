"""Hand the file store's bind mount to app:app, then exec the command as app:app.

Docker creates a missing bind-mount source as ``root:root 0755``, which is
what the first deploy finds: the non-root API could not write its photos
there. Compose therefore starts this launcher as root with only ``CHOWN``,
``DAC_OVERRIDE``, ``SETUID`` and ``SETGID``. For the API (not for the
migration commands, which never touch files) it hands the mount, and anything
a root process ever left in it, to 10001:10001 with backend-kit's
descriptor-pinned handoff (no symlinks, no nested mounts, no hard links,
no special files), prepares the multipart spool, then drops to 10001:10001
with every capability gone and no-new-privileges set, and execs the command.
Started without root (the image's default user), it only verifies that
identity and drops nothing.

Run with ``python -I -S``: the application's virtualenv is added explicitly,
so nothing from the current directory or the environment is imported while
the process is still root.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Final

_VENV_SITE_PACKAGES = (
    Path("/app/backend/.venv/lib")
    / f"python{sys.version_info.major}.{sys.version_info.minor}"
    / "site-packages"
)
sys.path.append(str(_VENV_SITE_PACKAGES))

from inator_backend_kit import (
    drop_runtime_identity,
    prepare_fd_pinned_ownership,
)

APP_UID: Final = 10001
APP_GID: Final = 10001
STORAGE_ROOT: Final = Path("/app/family-files")
# Starlette spools uploads above 1 MiB to TMPDIR: on the store's filesystem
# instead of the 64 MiB memory-backed /tmp. CPython's temporary files there
# have no name (O_TMPFILE, or unlinked at once), so nothing stays behind.
MULTIPART_SPOOL: Final = STORAGE_ROOT / ".multipart-spool"


class UnsafeRuntimeStorage(RuntimeError):
    """The ownership handoff found something it refuses to hand over."""


def command_needs_storage(argv: list[str]) -> bool:
    """The API needs the store; the migration commands and anything else do not."""

    if len(argv) < 3 or argv[1] != "-m":
        return False
    if argv[2] == "scripts.storage_probe":
        return True
    if argv[2] != "scripts.entrypoint":
        return False
    return "--migrate-only" not in argv and "--migration-preflight" not in argv


def main() -> None:
    command = sys.argv[1:]
    if not command:
        raise SystemExit("runtime launcher requires a command")
    needs_storage = command_needs_storage(command)
    if needs_storage and os.geteuid() == 0:
        directories, files = prepare_fd_pinned_ownership(
            STORAGE_ROOT,
            target_uid=APP_UID,
            target_gid=APP_GID,
            storage_name="family-files",
            error_factory=UnsafeRuntimeStorage,
        )
        print(
            f"Prepared family-files ownership for {directories} directories and {files} files",
            flush=True,
        )
    drop_runtime_identity(APP_UID, APP_GID, error_factory=RuntimeError)
    if needs_storage:
        MULTIPART_SPOOL.mkdir(mode=0o700, exist_ok=True)
        os.environ["TMPDIR"] = os.fspath(MULTIPART_SPOOL)
    os.environ["HOME"] = "/nonexistent"
    os.execvpe(command[0], command, os.environ)


if __name__ == "__main__":
    main()
