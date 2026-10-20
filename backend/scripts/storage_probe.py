"""Release-gate probe: the API's identity can use a freshly created file store.

The release-test Compose file starts this through the runtime launcher on a
new root-owned volume, the way the first deploy finds a bind-mount directory
Docker has just created. It proves the launcher handed the mount over and
dropped every privilege: the process runs as 10001:10001 with no
capabilities, stores, reads and removes a file through the application's
own file store, and spools a temporary file where uploads are spooled.
Then it writes the ready file and holds, so the gate's ``backend-gate``
(which waits for it to be healthy) runs while it is up.
"""

from __future__ import annotations

import argparse
import os
import tempfile
import time
from pathlib import Path
from uuid import uuid4

from app.infrastructure.file_store import DiskFileStore
from app.ports.files import Variant


def _capabilities() -> dict[str, int]:
    status = {}
    for line in Path("/proc/self/status").read_text().splitlines():
        name, _, value = line.partition(":")
        if name in {"CapEff", "CapPrm", "CapAmb"}:
            status[name] = int(value.strip(), 16)
    return status


def probe(root: Path) -> None:
    if (os.geteuid(), os.getegid()) != (10001, 10001):
        raise SystemExit(f"storage probe runs as {os.geteuid()}:{os.getegid()}, not 10001:10001")
    capabilities = _capabilities()
    if any(capabilities.values()):
        raise SystemExit(f"storage probe still holds capabilities: {capabilities}")
    if not os.environ.get("TMPDIR", "").startswith(f"{root}/"):
        raise SystemExit("uploads would not spool on the file store")
    with tempfile.TemporaryFile() as spooled:
        spooled.write(b"spool")

    store = DiskFileStore(root)
    store.check_free_space()
    workspace_id, file_id = uuid4(), uuid4()
    store.write(workspace_id, file_id, {Variant.ORIGINAL: b"probe"})
    if store.read(workspace_id, file_id, Variant.ORIGINAL) != b"probe":
        raise SystemExit("the file store did not read back what it wrote")
    store.remove(workspace_id, file_id)
    if store.read(workspace_id, file_id, Variant.ORIGINAL) is not None:
        raise SystemExit("the file store did not remove the file")
    print(f"Storage probe passed on {root} as 10001:10001 without capabilities", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/app/family-files")
    parser.add_argument("--hold-ready-file", required=True)
    args = parser.parse_args()
    probe(Path(args.root))
    Path(args.hold_ready_file).write_text("ready\n")
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
