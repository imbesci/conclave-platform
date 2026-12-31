"""scripts/bootstrap-rds-secrets.sh and refresh-db-secrets.sh, with terraform, aws, curl and kubectl faked."""

from __future__ import annotations

import base64
import json
import os
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"

FAKE = '''#!/usr/bin/env python3
"""Stands in for every outside command; keeps Kubernetes objects in one JSON file."""
import base64, json, os, sys
from pathlib import Path

piped = sys.stdin.read() if "apply" in sys.argv else ""  # first, so the command before the pipe is finished
store = Path(os.environ["FAKE_STATE"])
state = json.loads(store.read_text())
name, args = Path(sys.argv[0]).name, sys.argv[1:]

if name == "terraform":
    if "-json" in args:
        print(json.dumps({k: k for k in ("app", "stores", "temporal")}))
    else:
        print(args[-1].replace("_", "-") + ".example")
elif name == "aws":
    print(json.dumps({"password": state["master"] + "/" + args[args.index("--secret-id") + 1]}))
elif name == "curl":
    Path(args[args.index("-o") + 1]).write_text("CERTIFICATES")
elif name == "kubectl":
    ns = args[args.index("-n") + 1] if "-n" in args else ""
    if "create" in args and "secret" in args:
        data = {}
        for a in args:
            if a.startswith("--from-file="):
                key, _, path = a.removeprefix("--from-file=").partition("=")
                data[key] = base64.b64encode(open(path, "rb").read()).decode()
            elif a.startswith("--from-literal="):
                key, _, value = a.removeprefix("--from-literal=").partition("=")
                data[key] = base64.b64encode(value.encode()).decode()
        print(json.dumps({"id": f"{ns}/{args[args.index('generic') + 1]}", "data": data}))
    elif "create" in args and "configmap" in args:
        print(json.dumps({"id": f"{ns}/{args[args.index('configmap') + 1]}", "data": {}}))
    elif "create" in args:
        print(json.dumps({"id": args[args.index("namespace") + 1], "data": {}}))
    elif "apply" in args:
        obj = json.loads(piped)
        state["objects"][obj["id"]] = obj["data"]
    elif "get" in args:
        path = args[args.index("-o") + 1]
        key = path.removeprefix("jsonpath={.data.").removesuffix("}")
        print(state["objects"].get("temporal/temporal-db", {}).get(key, ""), end="")
    elif "label" in args:
        state["labels"].append(args[-2])
    elif "run" in args:
        state["pod"] = json.loads(next(a for a in args if a.startswith("--overrides=")).removeprefix("--overrides="))
    elif "delete" in args:
        state["objects"].pop(f"{ns}/{args[args.index('secret') + 1]}", None)
    if {"apply", "label", "run", "delete"} & set(args):
        store.write_text(json.dumps(state))
'''


@pytest.fixture
def fake(tmp_path):
    for name in ["terraform", "aws", "curl", "kubectl"]:
        (tmp_path / name).write_text(FAKE)
        (tmp_path / name).chmod(0o755)
    store = tmp_path / "state.json"
    store.write_text(json.dumps({"master": "week1", "objects": {}, "labels": []}))

    def run(script: str, master: str) -> dict:
        state = json.loads(store.read_text())
        store.write_text(json.dumps({**state, "master": master}))
        env = {
            **os.environ,
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "FAKE_STATE": str(store),
            "TF": "terraform",
        }
        done = subprocess.run(
            ["bash", str(SCRIPTS / script)], check=False, env=env, capture_output=True, text=True
        )
        assert done.returncode == 0, done.stderr
        return json.loads(store.read_text())

    return run


def value(state: dict, secret: str, key: str) -> str:
    return base64.b64decode(state["objects"][secret][key]).decode()


def test_temporal_never_holds_the_master_password(fake):
    first = fake("bootstrap-rds-secrets.sh", "week1")
    password = value(first, "temporal/temporal-db", "password")
    assert value(first, "temporal/temporal-db", "username") == "temporal"
    assert len(password) == 64 and "week1" not in password
    assert "core/conclave-db-bootstrap" not in first["objects"], "the pod's Secret is removed afterwards"
    assert "@sha256:" in first["pod"]["spec"]["containers"][0]["image"]

    again = fake("bootstrap-rds-secrets.sh", "week2")
    assert value(again, "temporal/temporal-db", "password") == password


def test_refresh_brings_the_current_master_passwords(fake):
    before = fake("bootstrap-rds-secrets.sh", "week1")
    after = fake("refresh-db-secrets.sh", "week2")
    for secret, database in [
        ("core/conclave-app-admin", "app"),
        ("sandbox/conclave-sandbox-db-admin", "app"),
        ("data/conclave-stores-admin", "stores"),
    ]:
        assert (
            value(after, secret, "url")
            == f"postgresql://conclave_admin:week2%2F{database}@{database}-db-endpoint.example:5432"
        )
    assert after["objects"]["temporal/temporal-db"] == before["objects"]["temporal/temporal-db"]
    assert "temporal/rds-ca" in after["objects"]
    assert "elbv2.k8s.aws/pod-readiness-gate-inject=enabled" in after["labels"]
