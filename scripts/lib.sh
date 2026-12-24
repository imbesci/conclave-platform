# Shared by the scripts in this folder: Terraform outputs, Secrets Manager and Kubernetes Secrets.
TF="${TF:-terraform}"
TF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../terraform" && pwd)"
REGION="${AWS_REGION:-us-east-1}"

tf_output() { "$TF" -chdir="$TF_DIR" output -raw "$1"; }

# The current master login of one Aurora cluster (app, stores or temporal), as a URL without a database.
admin_url() {
  local arn password
  arn=$("$TF" -chdir="$TF_DIR" output -json db_admin_secrets | python3 -c "import json,sys; print(json.load(sys.stdin)['$1'])")
  password=$(aws secretsmanager get-secret-value --region "$REGION" --secret-id "$arn" --query SecretString --output text |
    python3 -c "import json,sys,urllib.parse; print(urllib.parse.quote(json.load(sys.stdin)['password'], safe=''))")
  echo "postgresql://conclave_admin:${password}@$(tf_output "$1_db_endpoint"):5432"
}

# put_secret <namespace> <name> <key> <value>
put_secret() {
  printf '%s' "$4" | kubectl -n "$1" create secret generic "$2" --from-file="$3"=/dev/stdin --dry-run=client -o yaml |
    kubectl apply -f -
}
