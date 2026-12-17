"""Create local-only Compose secrets without echoing or overwriting credentials."""

import os
import secrets
from pathlib import Path

root = Path(os.getenv("FORGEAI_SECRET_DIR", ".forgeai/compose")).absolute()
if any(p.is_symlink() or p.is_junction() for p in (root, *root.parents)):
    raise SystemExit("Refusing linked secret directory")
root.mkdir(mode=0o700, parents=True, exist_ok=True)
if os.name != "nt" and root.stat().st_mode & 0o077:
    raise SystemExit("Use a private directory with mode 0700")
for name in ("operator", "reviewer"):
    path = root / name
    if path.is_symlink() or (
        path.exists() and (not path.is_file() or path.stat().st_nlink != 1)
    ):
        raise SystemExit("Unsafe secret file")
    if not path.exists():
        with path.open("x", encoding="ascii") as output:
            output.write(secrets.token_urlsafe(32))
        # Compose bind mounts must be readable by the unprivileged container user.
        if os.name != "nt":
            path.chmod(0o444)
