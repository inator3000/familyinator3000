"""Hand the file store's bind mount to app:app, then exec the command as app:app.

backend-kit's ``runtime_launcher.launch`` does the work (the descriptor-pinned
ownership handoff of ``/app/family-files`` for the API and the storage probe,
the multipart spool on the store, the privilege drop); Compose starts this
as root with only ``CHOWN``, ``DAC_OVERRIDE``, ``SETUID`` and ``SETGID``.

Run with ``python -I -S``: the application's virtualenv is added explicitly,
so nothing from the current directory or the environment is imported while
the process is still root.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(
    str(
        Path("/app/backend/.venv/lib")
        / f"python{sys.version_info.major}.{sys.version_info.minor}"
        / "site-packages"
    )
)

from inator_backend_kit.runtime_launcher import launch

if __name__ == "__main__":
    launch(sys.argv[1:], storage_root=Path("/app/family-files"), storage_name="family-files")
