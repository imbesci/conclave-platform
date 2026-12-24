#!/usr/bin/env bash
# Prepare the databases for a first install: the Kubernetes Secrets (refresh-db-secrets.sh), the `conclave_agents`
# database and its IAM role, and Temporal's databases and its own login.
#
# Run once after `make tf-apply` and before `make cluster`. Safe to repeat; Temporal keeps its password.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/lib.sh"
# Pinned: this pod is given the master logins of two databases.
IMAGE="postgres:16-alpine@sha256:e7642ac3e515e24afb33f63eb6a21f3326e4c0ae6110129f5ef206ee48502c93"

"$HERE/refresh-db-secrets.sh"

# An older install has the master password in temporal-db and no username.
temporal_db() { kubectl -n temporal get secret temporal-db --ignore-not-found -o jsonpath="{.data.$1}" | base64 -d; }
if [ "$(temporal_db username)" = temporal ]; then
  TEMPORAL_PASSWORD=$(temporal_db password)
else
  TEMPORAL_PASSWORD=$(openssl rand -hex 32)
fi

cleanup() { kubectl -n core delete secret conclave-db-bootstrap --ignore-not-found >/dev/null 2>&1 || true; }
trap cleanup EXIT
TEMPORAL_ADMIN_URL=$(admin_url temporal)
kubectl -n core create secret generic conclave-db-bootstrap --dry-run=client -o yaml \
  --from-file=url=<(printf '%s' "$TEMPORAL_ADMIN_URL") \
  --from-file=password=<(printf '%s' "$TEMPORAL_PASSWORD") | kubectl apply -f -

# Build the pod override with Python so quoting and newlines in the script can't break it.
OVERRIDES=$(python3 - "$HERE/db-bootstrap.sh" "$IMAGE" <<'PY'
import json
import sys
from pathlib import Path


def secret(env, name, key):
    return {"name": env, "valueFrom": {"secretKeyRef": {"name": name, "key": key}}}


print(json.dumps({
    "metadata": {"labels": {"app.kubernetes.io/name": "conclave-db-bootstrap", "app.kubernetes.io/part-of": "conclave"}},
    "spec": {
        "containers": [{
            "name": "bootstrap",
            "image": sys.argv[2],
            "env": [
                {"name": "PGSSLMODE", "value": "require"},
                secret("APP_URL", "conclave-app-admin", "url"),
                secret("TEMPORAL_URL", "conclave-db-bootstrap", "url"),
                secret("TEMPORAL_PASSWORD", "conclave-db-bootstrap", "password"),
            ],
            "command": ["sh", "-c", Path(sys.argv[1]).read_text()],
        }],
    },
}))
PY
)

# `conclave_app`, `conclave_sandbox` and `conclave_store*` are made by each chart's migrate job (`--create-db`).
kubectl -n core run conclave-db-bootstrap --rm -i --restart=Never --image="$IMAGE" --overrides="$OVERRIDES"

# Only now, when the login works, tell Temporal about it.
kubectl -n temporal create secret generic temporal-db --dry-run=client -o yaml \
  --from-literal=username=temporal --from-file=password=<(printf '%s' "$TEMPORAL_PASSWORD") | kubectl apply -f -

echo "Done: Secrets, the conclave_agents database and Temporal's databases and login are ready."
