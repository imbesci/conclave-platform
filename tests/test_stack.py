"""local/stack.py: what it starts, who can reach it, and when it seeds."""

from __future__ import annotations

import importlib.util
import stat
from pathlib import Path

import pytest

PLATFORM = Path(__file__).resolve().parents[1]


def load(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def stack(tmp_path, monkeypatch):
    for name in ["CONCLAVE_SERVICE_TOKEN", "CRM_API_KEY", "CONCLAVE_EDGE_AUTH"]:
        monkeypatch.delenv(name, raising=False)
    module = load(PLATFORM / "local" / "stack.py")
    monkeypatch.setattr(module, "STATE", tmp_path)
    monkeypatch.setattr(module, "PIDS", tmp_path / "pids.json")
    monkeypatch.setattr(module, "SEEDING", tmp_path / "seeding")
    monkeypatch.setattr(module, "E2E_OK", tmp_path / "e2e-ok")
    monkeypatch.setattr(module, "healthy", lambda check: False)
    monkeypatch.setattr(module, "grafana_healthy", lambda: False)
    return module


def test_services_share_secrets_made_on_this_machine(stack, tmp_path):
    first = stack.env()
    assert len(first["CONCLAVE_SERVICE_TOKEN"]) > 30 and len(first["CRM_API_KEY"]) > 30
    assert first["CONCLAVE_SERVICE_TOKEN"] != first["CRM_API_KEY"]
    assert stack.env()["CONCLAVE_SERVICE_TOKEN"] == first["CONCLAVE_SERVICE_TOKEN"]
    assert stat.S_IMODE((tmp_path / "service-token").stat().st_mode) == 0o600


def test_services_listen_on_this_machine_only(stack):
    assert stack.env()["HOST"] == "127.0.0.1"
    assert stack.env()["CONCLAVE_LOG_FORMAT"] == "json"
    for name, _repo, _cmd, extra, _check in stack.SERVICES:
        if name != "temporal":
            assert extra.get("OTEL_SERVICE_NAME"), f"service {name} missing OTEL_SERVICE_NAME"
    compose = (PLATFORM / "docker-compose.yml").read_text()
    ports = [line for line in compose.splitlines() if "ports:" in line]
    assert ports and all(line.count(":") - 1 == 2 * line.count("127.0.0.1:") for line in ports)


def test_only_an_empty_or_half_seeded_stack_is_seeded(stack, monkeypatch):
    people = {"found": ""}
    monkeypatch.setattr(stack, "psql", lambda db, sql: people["found"])
    assert stack.needs_seed()
    people["found"] = "1"
    assert not stack.needs_seed(), "a restart must not undo what admins changed"

    def interrupted(*_):
        raise KeyboardInterrupt

    monkeypatch.setattr(stack, "run", interrupted)
    with pytest.raises(KeyboardInterrupt):
        stack.seed()
    assert stack.needs_seed(), "a seed that stopped half way runs again"


def test_e2e_runs_only_against_a_stack_started_for_tests(stack, tmp_path, monkeypatch):
    e2e = load(PLATFORM / "e2e" / "conftest.py")
    monkeypatch.delenv("CONCLAVE_E2E_OK", raising=False)
    assert not e2e.allowed(stack.EDGE_URL, tmp_path)
    stack.E2E_OK.write_text(stack.EDGE_URL)
    assert e2e.allowed(stack.EDGE_URL, tmp_path)
    assert not e2e.allowed("https://conclave.example.com", tmp_path)
    stack.down()
    assert not e2e.allowed(stack.EDGE_URL, tmp_path)


def test_agents_run_on_the_node_the_image_runs(stack, tmp_path, monkeypatch):
    """Node 26 queued every model call behind the one before it; the stack must not start on it unnoticed."""
    versions = {}
    for name, version in [("node26", (26, 5, 0)), ("old22", (22, 17, 0)), ("node22", (22, 24, 0))]:
        (tmp_path / name).mkdir()
        (tmp_path / name / "node").write_text("")
        versions[str(tmp_path / name / "node")] = version
    monkeypatch.setattr(stack, "node_version", lambda node: versions.get(node, ()))
    monkeypatch.setattr(stack, "NODE_HOMES", ())
    monkeypatch.delenv("CONCLAVE_NODE", raising=False)

    monkeypatch.setattr(stack.shutil, "which", lambda name: str(tmp_path / "node26" / "node"))
    stack.node_bin.cache_clear()
    with pytest.raises(SystemExit, match="Node 22"):
        stack.up()

    monkeypatch.setenv("CONCLAVE_NODE", str(tmp_path / "old22" / "node"))
    stack.node_bin.cache_clear()
    assert stack.node_bin() is None, "22.17 cannot run the TypeScript sources"

    monkeypatch.setenv("CONCLAVE_NODE", str(tmp_path / "node22" / "node"))
    stack.node_bin.cache_clear()
    assert stack.node_bin() == str(tmp_path / "node22" / "node")
    assert stack.env()["PATH"].split(":")[0] == str(tmp_path / "node22"), "services find this Node first"
    stack.node_bin.cache_clear()


def test_obs_ui_loads_stack_env_when_unset(stack, tmp_path, monkeypatch):
    monkeypatch.delenv("CONCLAVE_OBS_ALLOWED_HOSTS", raising=False)
    monkeypatch.delenv("CONCLAVE_OBS_TOKEN", raising=False)
    (tmp_path / "stack.env").write_text(
        'export CONCLAVE_OBS_ALLOWED_HOSTS=demo.ts.net\nexport CONCLAVE_OBS_TOKEN="tok-123"\n'
    )
    loaded = stack._load_stack_env(("CONCLAVE_OBS_ALLOWED_HOSTS", "CONCLAVE_OBS_TOKEN"))
    assert loaded == {"CONCLAVE_OBS_ALLOWED_HOSTS": "demo.ts.net", "CONCLAVE_OBS_TOKEN": "tok-123"}

    monkeypatch.setenv("CONCLAVE_OBS_TOKEN", "from-env")
    loaded2 = stack._load_stack_env(("CONCLAVE_OBS_ALLOWED_HOSTS", "CONCLAVE_OBS_TOKEN"))
    assert loaded2 == {"CONCLAVE_OBS_ALLOWED_HOSTS": "demo.ts.net"}
