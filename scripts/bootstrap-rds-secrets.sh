#!/usr/bin/env bash
# Bootstrap K8s DB Secrets, RDS databases (`conclave_agents`, `temporal`, `temporal_visibility`), and the `conclave_agents`
# RDS IAM role from Terraform outputs (H5/M10).
#
# Run once after `make tf-apply` and before `make cluster`. When RDS rotates master passwords (~every 7 days),
# re-run this script and restart Temporal pods (`kubectl -n temporal rollout restart deployment`), or install
# External Secrets Operator to sync Secrets Manager automatically.
set -euo pipefail

TF_DIR="$(cd "$(dirname "$0")/../terraform" && pwd)"
REGION="${AWS_REGION:-us-east-1}"

APP_HOST=$(terraform -chdir="$TF_DIR" output -raw app_db_endpoint)
STORES_HOST=$(terraform -chdir="$TF_DIR" output -raw stores_db_endpoint)
TEMPORAL_HOST=$(terraform -chdir="$TF_DIR" output -raw temporal_db_endpoint)
SECRETS_JSON=$(terraform -chdir="$TF_DIR" output -json db_admin_secrets)

secret_pass_url() {
  local arn="$1"
  aws secretsmanager get-secret-value --region "$REGION" --secret-id "$arn" --query SecretString --output text |
    python3 -c "import json,sys,urllib.parse; print(urllib.parse.quote(json.load(sys.stdin)['password'], safe=''))"
}

secret_pass_raw() {
  local arn="$1"
  aws secretsmanager get-secret-value --region "$REGION" --secret-id "$arn" --query SecretString --output text |
    python3 -c "import json,sys; print(json.load(sys.stdin)['password'])"
}

APP_ARN=$(echo "$SECRETS_JSON" | python3 -c "import json,sys; print(json.load(sys.stdin)['app'])")
STORES_ARN=$(echo "$SECRETS_JSON" | python3 -c "import json,sys; print(json.load(sys.stdin)['stores'])")
TEMPORAL_ARN=$(echo "$SECRETS_JSON" | python3 -c "import json,sys; print(json.load(sys.stdin)['temporal'])")

APP_PASS=$(secret_pass_url "$APP_ARN")
STORES_PASS=$(secret_pass_url "$STORES_ARN")
TEMPORAL_PASS_URL=$(secret_pass_url "$TEMPORAL_ARN")
TEMPORAL_PASS_RAW=$(secret_pass_raw "$TEMPORAL_ARN")

APP_URL="postgresql://conclave_admin:${APP_PASS}@${APP_HOST}:5432"
STORES_URL="postgresql://conclave_admin:${STORES_PASS}@${STORES_HOST}:5432"
TEMPORAL_URL="postgresql://conclave_admin:${TEMPORAL_PASS_URL}@${TEMPORAL_HOST}:5432"

for ns in core data sandbox agents temporal edge observability; do
  kubectl create namespace "$ns" --dry-run=client -o yaml | kubectl apply -f -
done

cleanup() {
  kubectl -n core delete secret conclave-temporal-admin --ignore-not-found >/dev/null 2>&1 || true
}
trap cleanup EXIT

kubectl -n core create secret generic conclave-app-admin --from-literal="url=${APP_URL}" --dry-run=client -o yaml | kubectl apply -f -
kubectl -n core create secret generic conclave-temporal-admin --from-literal="url=${TEMPORAL_URL}" --dry-run=client -o yaml | kubectl apply -f -
kubectl -n sandbox create secret generic conclave-sandbox-db-admin --from-literal="url=${APP_URL}" --dry-run=client -o yaml | kubectl apply -f -
kubectl -n data create secret generic conclave-stores-admin --from-literal="url=${STORES_URL}" --dry-run=client -o yaml | kubectl apply -f -
kubectl -n temporal create secret generic temporal-db --from-literal="password=${TEMPORAL_PASS_RAW}" --dry-run=client -o yaml | kubectl apply -f -

# Build valid single-line JSON pod override via Python so there are never raw newlines or escaping errors.
build_overrides() {
  python3 - <<'PY'
import json

script = "\n".join([
    'psql "$APP_URL/postgres" -tc "SELECT 1 FROM pg_database WHERE datname=\'conclave_agents\'" | grep -q 1 || psql "$APP_URL/postgres" -c "CREATE DATABASE conclave_agents"',
    'psql "$APP_URL/conclave_agents" -c "DO \\$\\$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=\'conclave_agents\') THEN CREATE ROLE conclave_agents LOGIN NOBYPASSRLS; END IF; IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname=\'rds_iam\') THEN EXECUTE \'GRANT rds_iam TO conclave_agents\'; END IF; END \\$\\$;"',
    'psql "$APP_URL/conclave_agents" -c "GRANT CREATE, USAGE ON SCHEMA public TO conclave_agents; GRANT ALL PRIVILEGES ON DATABASE conclave_agents TO conclave_agents;"',
    'psql "$TEMPORAL_URL/postgres" -tc "SELECT 1 FROM pg_database WHERE datname=\'temporal\'" | grep -q 1 || psql "$TEMPORAL_URL/postgres" -c "CREATE DATABASE temporal"',
    'psql "$TEMPORAL_URL/postgres" -tc "SELECT 1 FROM pg_database WHERE datname=\'temporal_visibility\'" | grep -q 1 || psql "$TEMPORAL_URL/postgres" -c "CREATE DATABASE temporal_visibility"',
])

print(json.dumps({
    "metadata": {
        "labels": {"app.kubernetes.io/name": "conclave-db-bootstrap", "app.kubernetes.io/part-of": "conclave"},
    },
    "spec": {
        "containers": [{
            "name": "bootstrap",
            "image": "postgres:16-alpine",
            "env": [
                {"name": "APP_URL", "valueFrom": {"secretKeyRef": {"name": "conclave-app-admin", "key": "url"}}},
                {"name": "TEMPORAL_URL", "valueFrom": {"secretKeyRef": {"name": "conclave-temporal-admin", "key": "url"}}},
            ],
            "command": ["sh", "-euo", "pipefail", "-c", script],
        }],
    },
}))
PY
}
OVERRIDES=$(build_overrides)

# Run an ephemeral in-cluster pod to create databases and IAM roles on private Aurora clusters (`conclave_agents` on app,
# `temporal` + `temporal_visibility` on temporal). `conclave_app`, `conclave_sandbox`, and `conclave_store*` are created by each
# Helm chart's pre-install migrate job via `--create-db`.
kubectl -n core run conclave-db-bootstrap --rm -i --restart=Never --image=postgres:16-alpine --overrides="$OVERRIDES"

echo "Done: bootstrapped K8s Secrets, conclave_agents DB + IAM role, and temporal/temporal_visibility DBs."
