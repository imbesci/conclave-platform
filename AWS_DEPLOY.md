# Deploying Conclave to AWS (EKS + Aurora + Bedrock + Fargate Sandboxes)

This guide walks step by step through deploying Conclave to an AWS account (test/POC or production) using the Terraform modules in [`terraform/`](terraform/) and the Helmfile stack in [`cluster/`](cluster/).

---

## Architecture Summary

| Layer | AWS / Kubernetes Components | Namespace(s) |
|---|---|---|
| **Network** | Private VPC (`10.0.0.0/16`), 2 private app subnets, 2 isolated routeless Fargate sandbox subnets, NAT Gateway, VPC endpoints (ECR, S3, STS, KMS, Secrets Manager, Bedrock, EKS, EFS, X-Ray, SMTP) | — |
| **Compute** | EKS 1.34 (EC2 `m7i.xlarge` node group with IMDSv2 hop-limit 1 + VPC CNI NetworkPolicy + Security Groups for Pods) & Fargate profile for microVM sandboxes | `kube-system`, `sandboxes` |
| **Databases & Storage** | 3 Aurora PostgreSQL 16.6 Serverless v2 clusters (`app` Multi-AZ, `stores` with `pgvector`, `temporal`), KMS-encrypted S3 artifacts bucket (no expiry by age unless `artifact_expiry_days` is set), S3 WORM audit bucket (Object Lock), encrypted EFS for Pi Durable harness storage | — |
| **Keys & Identity** | KMS `ECC_NIST_P256` broker signing key + KMS data key, EKS Pod Identity role per workload (least-privilege IAM + RDS IAM auth) | — |
| **Control Plane** | `conclave-session`, `conclave-policy`, `conclave-broker` + pre-upgrade migration Job + opt-in POC seed Job | `core` |
| **Data Plane** | `store1-mcp`, `docs-mcp`, `crm-mcp`, `actions-mcp`, `actions-relay`, optional `crm-mock` + opt-in POC seed Job | `data` |
| **Sandbox Plane** | `conclave-sandbox-mcp`, `conclave-sandbox-reaper`, Envoy egress proxy + Agent Sandbox Fargate warm pool | `sandbox`, `sandboxes` |
| **Agent Plane** | Temporal Server + `conclave-agents-worker` (KMS payload codec, Bedrock Claude) + `conclave-agents-api` | `temporal`, `agents` |
| **Edge & Observability** | Internal HTTPS OIDC ALB → `conclave-edge-api` (Angular UI + API), OpenTelemetry Collector → AWS X-Ray | `edge`, `observability` |

---

## Prerequisites

### 1. Local / Bastion CLI Tools
- `aws` CLI v2 (authenticated to the target AWS account with permissions to create VPC, EKS, RDS, S3, KMS, EFS, IAM, ECR)
- `terraform` (`>= 1.6`)
- `kubectl`
- `helm` (`>= 3.14`) with the `helm-diff` plugin (`helm plugin install https://github.com/databus23/helm-diff`)
- `helmfile` (`>= 0.165`, including v1.x)
- `docker` (with `buildx` if building on Apple Silicon for `linux/amd64` EKS nodes)
- All 6 Conclave repositories cloned side-by-side in one parent directory (`conclave-core`, `conclave-data`, `conclave-sandbox`, `conclave-agents`, `conclave-edge`, `conclave-platform`).

### 2. AWS Account Prerequisites (`us-east-1` default)
1. **Amazon Bedrock model access:** Ensure your account can invoke:
   - Anthropic Claude (`us.anthropic.claude-sonnet-4-5-20250929-v1:0` or your chosen Bedrock inference profile in `model.id`)
   - Amazon Titan Text Embeddings v2 (`amazon.titan-embed-text-v2:0`) — unless using `embedder: hashing` for a Bedrock-free test deploy.
2. **ACM TLS certificate:** Issue or import an ACM certificate in your target region for your Conclave hostname (e.g. `conclave-test.example.com`).
3. **OIDC Identity Provider app (Okta, Microsoft Entra ID, or AWS Cognito):**
   - Register a confidential OIDC Web application.
   - Add Redirect URI: `https://<YOUR_HOST>/oauth2/idpresponse`
   - Request scopes: `openid`, `profile`, `email`
   - Keep the **Client ID**, **Client Secret**, and OIDC endpoints (`issuer`, `authorizationEndpoint`, `tokenEndpoint`, `userInfoEndpoint`).
4. **Optional — Amazon SES:** Verify a domain/email identity if you want `actions-relay` to send real emails (`relayMode: ses`). For a test environment without SES, set `relayMode: file` in `env.yaml` (writes approved emails to `/tmp/conclave-mailbox.jsonl` inside the relay pod).

---

## Step 1 — Provision AWS Infrastructure with Terraform

Create `conclave-platform/terraform/terraform.tfvars`.

### Production defaults vs. Disposable Test Environment

> **Important for disposable test environments:**
> By default, [`terraform/variables.tf`](terraform/variables.tf) enforces production safety controls:
> - **Private-only EKS API** (`eks_public_access_cidrs = []`) — requires a VPC bastion/VPN to run `kubectl`.
> - **Aurora deletion protection** (`rds_deletion_protection = true`) — blocks `terraform destroy` until disabled.
> - **S3 Object Lock in `COMPLIANCE` mode for 7 years** (`audit_object_lock_mode = "COMPLIANCE"`) — once any audit object is written, **AWS will refuse to delete it for 7 years (even as the root user)**.
>
> For a **disposable test environment** you plan to tear down later, override those three variables as shown below.

**Example `conclave-platform/terraform/terraform.tfvars` (Test Environment):**

```hcl
region = "us-east-1"
env    = "test"

# Your IAM role/user ARN granted EKS cluster-admin via EKS Access Entries
# Find yours with: aws sts get-caller-identity --query Arn --output text
admin_role_arns = [
  "arn:aws:iam::<ACCOUNT_ID>:role/<YOUR_ADMIN_ROLE>",
]

# Optional: allow kubectl/helmfile from your current IP only (remove or set [] if using a VPC bastion/VPN)
# Find your IP with: curl -s https://checkip.amazonaws.com
eks_public_access_cidrs = ["<YOUR_PUBLIC_IP>/32"]

# Disposable test-env settings so `terraform destroy` can clean up RDS and the audit S3 bucket:
rds_deletion_protection = false
audit_object_lock_mode  = "GOVERNANCE"
audit_object_lock_years = 1

# Optional SES identity ARN (leave empty if using relayMode: file in test)
email_identity_arn = ""
```

> **Note:** For production, omit `eks_public_access_cidrs`, `rds_deletion_protection`, `audit_object_lock_mode`, and `audit_object_lock_years` so Terraform keeps private-only EKS API, Aurora deletion protection, and 7-year `COMPLIANCE` WORM audit retention.

Run Terraform:

```bash
cd conclave-platform
make tf-plan
make tf-apply

# Save outputs for Steps 2 and 5
terraform -chdir=terraform output
```

> Provisioning EKS + 3 Aurora clusters + NAT Gateway + VPC endpoints typically takes **15–20 minutes**.

---

## Step 2 — Build & Push All 6 Container Images to ECR

Run from the **parent directory containing all 6 repos** (required because `conclave-data/Dockerfile` and `conclave-sandbox/Dockerfile` copy shared packages from `conclave-core`):

```bash
cd /path/to/parent-dir-containing-all-6-repos

export AWS_REGION=us-east-1
export ECR=$(terraform -chdir=conclave-platform/terraform output -raw ecr_registry)
export TAG=test-v1   # pin to a commit SHA or release tag in production

aws ecr get-login-password --region "$AWS_REGION" | \
  docker login --username AWS --password-stdin "$ECR"

docker build --platform linux/amd64 -t "$ECR/conclave-core:$TAG"        conclave-core
docker build --platform linux/amd64 -f conclave-data/Dockerfile    -t "$ECR/conclave-data:$TAG"        .
docker build --platform linux/amd64 -f conclave-sandbox/Dockerfile -t "$ECR/conclave-sandbox-mcp:$TAG" .
docker build --platform linux/amd64 -t "$ECR/conclave-executor:$TAG"    conclave-sandbox/images/executor
docker build --platform linux/amd64 -t "$ECR/conclave-agents:$TAG"      conclave-agents
docker build --platform linux/amd64 -t "$ECR/conclave-edge:$TAG"        conclave-edge

for img in conclave-core conclave-data conclave-sandbox-mcp conclave-executor conclave-agents conclave-edge; do
  docker push "$ECR/$img:$TAG"
done
```

---

## Step 3 — Configure `kubectl` & Install Agent Sandbox CRDs

```bash
export CLUSTER=$(terraform -chdir=conclave-platform/terraform output -raw cluster_name)
aws eks update-kubeconfig --region "$AWS_REGION" --name "$CLUSTER"

# Verify cluster connectivity and EC2 worker nodes
kubectl get nodes

# Install Kubernetes Agent Sandbox CRDs & controller (SandboxTemplate, SandboxClaim, SandboxWarmPool)
cd conclave-platform
make agent-sandbox
```

---

## Step 4 — Bootstrap Aurora Databases & Kubernetes Secrets

### 4a. Bootstrap RDS databases, IAM roles, and admin Secrets

Run [`scripts/bootstrap-rds-secrets.sh`](scripts/bootstrap-rds-secrets.sh). This reads the Aurora master credentials from AWS Secrets Manager, creates the required namespaces (`core`, `data`, `sandbox`, `agents`, `temporal`, `edge`, `observability`) and K8s Secrets (`conclave-app-admin`, `conclave-sandbox-db-admin`, `conclave-stores-admin`, `temporal-db`), and runs an ephemeral in-cluster `postgres:16-alpine` pod to create the `conclave_agents` database + `rds_iam` role and the `temporal` + `temporal_visibility` databases:

```bash
cd conclave-platform
AWS_REGION="$AWS_REGION" ./scripts/bootstrap-rds-secrets.sh
```

> **Note:** `conclave_app`, `conclave_sandbox`, `conclave_store1`, `conclave_docs`, and `conclave_actions` are created automatically by each chart's `pre-install` migration Job via `--create-db`.

### 4b. Create Application Secrets

```bash
# 1. ALB OIDC client credentials (required by conclave-edge Ingress)
kubectl -n edge create secret generic conclave-edge-oidc \
  --from-literal=clientID='<OIDC_CLIENT_ID>' \
  --from-literal=clientSecret='<OIDC_CLIENT_SECRET>' \
  --dry-run=client -o yaml | kubectl apply -f -

# 2. CRM API key (required by conclave-data; use any placeholder when crmMockEnabled: true)
kubectl -n data create secret generic conclave-crm-api-key \
  --from-literal=api-key='test-crm-mock-key' \
  --dry-run=client -o yaml | kubectl apply -f -

# 3. Optional: SCIM bearer token if integrating Okta/Entra SCIM sync (also set scimTokenSecret: conclave-scim-token in env.yaml)
kubectl -n core create secret generic conclave-scim-token \
  --from-literal=token="$(openssl rand -hex 32)" \
  --dry-run=client -o yaml | kubectl apply -f -

# 4. Optional: AES-256-GCM encryption key for storing write-only OpenRouter API keys in Admin -> Platform
#    (required on EKS before saving OpenRouter keys via UI; set coreSecretEncKeySecret: conclave-secret-enc-key in env.yaml)
kubectl -n core create secret generic conclave-secret-enc-key \
  --from-literal=key="$(openssl rand -hex 32)" \
  --dry-run=client -o yaml | kubectl apply -f -
```

---

## Step 5 — Configure `cluster/values/env.yaml`

Copy [`cluster/values/env.example.yaml`](cluster/values/env.example.yaml) to `cluster/values/env.yaml` and populate every Terraform output:

```bash
cd conclave-platform
cp cluster/values/env.example.yaml cluster/values/env.yaml
```

You can inspect all required values in one shot with:

```bash
terraform -chdir=terraform output -json
```

Fill `cluster/values/env.yaml`:

```yaml
region: us-east-1
clusterName: <cluster_name>
vpcId: <vpc_id>
ecrRegistry: <ecr_registry>
appDbEndpoint: <app_db_endpoint>
storesDbEndpoint: <stores_db_endpoint>
temporalDbEndpoint: <temporal_db_endpoint>
artifactBucket: <artifact_bucket>
auditBucket: <audit_bucket>
brokerKmsKeyId: <broker_kms_key_id>
dataKmsKeyId: <data_kms_key_id>
harnessEfsId: <harness_efs_id>
executorSecurityGroup: <executor_security_group>
egressProxySecurityGroup: <egress_proxy_security_group>
sandboxSubnetCidrs: ["10.0.128.0/19", "10.0.160.0/19"]
imageTag: test-v1

# Test / POC toggles:
seedEnabled: true          # runs opt-in POC seed Jobs (demo firm + 15 SQL records + 6 MD + 6 multi-page PDFs)
crmMockEnabled: true       # runs bundled CRM mock backed by seed/crm.json
embedder: bedrock          # or "hashing" if Bedrock Titan v2 isn't enabled yet
relayMode: file            # use "ses" once SES identity is configured (also set relayEmailDomain & relayEmailFrom)
relayEmailDomain: ""       # required when relayMode: ses
relayEmailFrom: ""         # required when relayMode: ses
scimTokenSecret: ""        # optional: set to "conclave-scim-token" if created in Step 4b
coreSecretEncKeySecret: "" # optional: set to "conclave-secret-enc-key" to enable Admin UI OpenRouter key storage
model:
  provider: bedrock        # "bedrock", "openrouter", or "scripted"
  id: us.anthropic.claude-sonnet-4-5-20250929-v1:0  # or e.g. "openai/gpt-4o" when provider: openrouter
  specialistId: ""

host: conclave-test.example.com
certificateArn: arn:aws:acm:us-east-1:<ACCOUNT_ID>:certificate/<CERT_ID>
authMode: alb              # default "alb" (AWS ALB OIDC) or "entra" (Entra ID JWT + ACG groups via reverse proxy)
oidc:
  issuer: https://<YOUR_IDP_ISSUER>
  authorizationEndpoint: https://<YOUR_IDP_AUTH_ENDPOINT>
  tokenEndpoint: https://<YOUR_IDP_TOKEN_ENDPOINT>
  userInfoEndpoint: https://<YOUR_IDP_USERINFO_ENDPOINT>
  clientSecretName: conclave-edge-oidc
  principalClaim: preferred_username
  emailDomain: ""
  albArn: ""
  allowAnyAlbBootstrap: true   # temporary for first deploy only; pin albArn and set false in Step 7
  albSubnetCidr: 10.0.0.0/16
```

> **Optional custom POC seed pack:** To seed your own synthetic firm JSON/PDFs instead of the built-in pack, create a ConfigMap in `core` (with `world.json`) and `data` (with `store1.json` + `docs/`) and pass `seed.configMapName` to `conclave-core` and `conclave-data`.

---

## Step 6 — Deploy the Stack via Helmfile

```bash
cd conclave-platform
make cluster
```

This runs [`cluster/helmfile.yaml.gotmpl`](cluster/helmfile.yaml.gotmpl) in dependency order:
1. `aws-load-balancer-controller` (`kube-system`)
2. `efs-storage-class` (`kube-system`)
3. `otel-collector` (`observability`)
4. `temporal` (`temporal`)
5. `conclave-core` (`core`) — runs `pre-install` DB migration (`conclave-db migrate`), starts `session`/`policy`/`broker`, and (when `seedEnabled: true`) runs `post-install` `conclave-core-seed-1` (`conclave-seed --only core` under `serviceAccountName: conclave-core`)
6. `conclave-data` (`data`) — runs `pre-install` migrations for `store1`/`docs`/`actions`, starts MCP servers + relay + optional `crm-mock`, and (when `seedEnabled: true`) runs `post-install` `conclave-data-seed-1` (`conclave-seed --only stores` under `serviceAccountName: conclave-data`, embedding all 6 Markdown docs + 6 multi-page PDFs)
7. `conclave-sandbox` (`sandbox` + `sandboxes`) — migrates `conclave_sandbox`, deploys Envoy egress proxy, `sandbox-mcp`, reaper CronJob, and Fargate warm pool
8. `conclave-agents` (`agents`) — mounts EFS PVC, starts `conclave-agents-worker` (KMS-encrypted Temporal payloads) and `conclave-agents-api`
9. `conclave-edge` (`edge`) — starts `conclave-edge-api` (UI + API) and creates the internal HTTPS OIDC ALB

---

## Step 7 — Point DNS & Pin the ALB ARN (Disable Bootstrap Mode)

1. Retrieve the ALB hostname and ARN created by the AWS Load Balancer Controller:

```bash
ALB_DNS=$(kubectl -n edge get ingress conclave-edge -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')
echo "ALB DNS: $ALB_DNS"

ALB_ARN=$(aws elbv2 describe-load-balancers --region "$AWS_REGION" \
  --query "LoadBalancers[?DNSName=='${ALB_DNS}'].LoadBalancerArn" --output text)
echo "ALB ARN: $ALB_ARN"
```

2. Create a **Route 53 Alias / CNAME** record pointing your `host` (e.g. `conclave-test.example.com`) to `$ALB_DNS`.
3. Update `cluster/values/env.yaml`:
   - Set `oidc.albArn: <ALB_ARN>`
   - Set `oidc.allowAnyAlbBootstrap: false`
   - Set `seedEnabled: false` (so future upgrades do not re-run the seed Jobs)
4. Re-apply:

```bash
make cluster
```

---

## Step 8 — Verify the Live Deployment

```bash
# 1. Confirm all pods are Running/Ready across namespaces (including Fargate warm pool in sandboxes)
kubectl get pods -A | grep -E 'NAMESPACE|core|data|sandbox|agents|edge|temporal|observability'

# 2. Confirm DB migration & POC seed Jobs completed cleanly
kubectl -n core get jobs
kubectl -n data get jobs
kubectl -n data logs job/conclave-data-seed-1
# Expected output: {"store1_records": 15, "documents": 12}

# 3. Check health endpoint through the ALB (from inside the VPC / VPN / bastion)
curl -fsS "https://conclave-test.example.com/healthz"
```

### Accessing the Internal ALB in a Test Environment
Because [`conclave-edge` Ingress](../conclave-edge/deploy/helm/conclave-edge/templates/edge.yaml) is `alb.ingress.kubernetes.io/scheme: internal` and requires ALB OIDC (`CONCLAVE_EDGE_AUTH=alb`):
- **Recommended:** Connect through your corporate VPN / AWS Client VPN, or open an SSM port-forward session via a small EC2 jump box in the VPC (`aws ssm start-session --target <INSTANCE_ID> --document-name AWS-StartPortForwardingSessionToRemoteHost --parameters '{"host":["<ALB_DNS>"],"portNumber":["443"],"localPortNumber":["8443"]}'`) with a `/etc/hosts` entry mapping `127.0.0.1 conclave-test.example.com`.
- **Mapping IdP users to POC principals:** Ensure your OIDC `principalClaim` matches a seeded principal ID (`ana`, `ben`, `chloe`, `dana`, `elena`, `frank`), or provision your real IdP users/groups into `conclave-core` via SCIM (`/scim/v2/Users` & `/scim/v2/Groups`) or `seed/world.json`.

---

## Ongoing Operations

- **RDS master password rotation (~7 days):** Aurora Secrets Manager rotates `conclave_admin` passwords automatically. Re-run `./scripts/bootstrap-rds-secrets.sh` and restart Temporal (`kubectl -n temporal rollout restart deployment`) when rotated, or install External Secrets Operator to sync Secrets Manager automatically.
- **Rolling out code updates:** Push new SHA-tagged images to ECR (Step 2), update `imageTag` in `cluster/values/env.yaml`, and run `make cluster`.
- **Running smoke checks against the live edge:** Once authenticated, verify:
  1. Shared room (`Ana + Ben`) answers Northwind queries and surfaces **Click-to-Verify** chips (including `Page N` on `pdf-northwind-ic-memo`) with zero Falcon/Wealth/Equities canary leakage.
  2. Analyst sandbox execution runs inside a Fargate pod in namespace `sandboxes` and generates `.xlsx`/`.pdf` deliverables downloadable via `/api/artifacts/{id}`.
  3. Outbound email triggers the approval card, blocks unauthorized recipients via flow-check, and only drains through `conclave-actions-relay` after approval.

---

## Tearing Down a Disposable Test Environment

Only valid if you configured `rds_deletion_protection = false` and `audit_object_lock_mode = "GOVERNANCE"` in Step 1:

```bash
cd conclave-platform

# 1. Remove Helm releases (deletes the ALB, Target Groups, and Fargate sandbox pods cleanly)
helmfile -f cluster/helmfile.yaml.gotmpl destroy
kubectl delete -f https://github.com/kubernetes-sigs/agent-sandbox/releases/download/v1.0.11/sandbox-with-extensions.yaml --ignore-not-found

# 2. Empty the S3 buckets (bypassing GOVERNANCE retention on the audit bucket)
ART_BUCKET=$(terraform -chdir=terraform output -raw artifact_bucket)
AUD_BUCKET=$(terraform -chdir=terraform output -raw audit_bucket)
aws s3 rm "s3://${ART_BUCKET}" --recursive
# For versioned GOVERNANCE-locked objects in the audit bucket, delete object versions with --bypass-governance-retention
python3 - "$AUD_BUCKET" "$AWS_REGION" <<'PY'
import sys, boto3
bucket, region = sys.argv[1], sys.argv[2]
s3 = boto3.client("s3", region_name=region)
for page in s3.get_paginator("list_object_versions").paginate(Bucket=bucket):
    objs = [{"Key": o["Key"], "VersionId": o["VersionId"]} for o in page.get("Versions", []) + page.get("DeleteMarkers", [])]
    for i in range(0, len(objs), 1000):
        s3.delete_objects(Bucket=bucket, Delete={"Objects": objs[i:i+1000]}, BypassGovernanceRetention=True)
PY

# 3. Destroy AWS infrastructure
terraform -chdir=terraform destroy
```
