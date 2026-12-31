from __future__ import annotations

import httpx
import pytest

from e2e.canaries.helpers import EDGE


@pytest.fixture(scope="session", autouse=True)
def stack_is_up():
    try:
        httpx.get(f"{EDGE}/healthz", timeout=3).raise_for_status()
    except httpx.HTTPError:
        pytest.skip(f"no Conclave stack at {EDGE}; run `make up` first")
