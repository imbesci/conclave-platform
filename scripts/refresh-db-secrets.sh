#!/usr/bin/env bash
# Copy the current Aurora master passwords from Secrets Manager into the Secrets the migration jobs read, and the RDS
# certificates into the ConfigMap Temporal checks the database against. RDS changes the master passwords about every
# 7 days, so `make cluster` runs this first each time. Safe to repeat. No running service uses a master password.
set -euo pipefail
source "$(dirname "$0")/lib.sh"

for ns in core data sandbox agents temporal edge observability; do
  kubectl create namespace "$ns" --dry-run=client -o yaml | kubectl apply -f -
done
# A new edge pod counts as ready only when the load balancer sends to it, so a rollout drops no requests.
kubectl label namespace edge elbv2.k8s.aws/pod-readiness-gate-inject=enabled --overwrite

APP_URL=$(admin_url app)
STORES_URL=$(admin_url stores)
put_secret core conclave-app-admin url "$APP_URL"
put_secret sandbox conclave-sandbox-db-admin url "$APP_URL"
put_secret data conclave-stores-admin url "$STORES_URL"

CA_FILE=$(mktemp)
trap 'rm -f "$CA_FILE"' EXIT
curl --proto '=https' -fsS "https://truststore.pki.rds.amazonaws.com/${REGION}/${REGION}-bundle.pem" -o "$CA_FILE"
kubectl -n temporal create configmap rds-ca --from-file=ca.pem="$CA_FILE" --dry-run=client -o yaml | kubectl apply -f -

echo "Done: database Secrets and certificates are up to date."
