#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/lib.sh"

for ns in core data sandbox agents temporal edge observability; do
  kubectl create namespace "$ns" --dry-run=client -o yaml | kubectl apply -f -
done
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
