from __future__ import annotations

import os
import secrets

from local_stack.settings import STATE


def local_secret(setting: str, file: str) -> str:
    """A secret only this machine's services share: from the environment, or made once and kept in .conclave/."""
    if os.environ.get(setting):
        return os.environ[setting]
    path = STATE / file
    if not path.exists():
        STATE.mkdir(exist_ok=True)
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write(secrets.token_urlsafe(32))
    return path.read_text().strip()
