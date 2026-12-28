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
- `terraform` (`>= 1.10`), or OpenTofu (`>= 1.10`, then add `TF=tofu` to every `make` command)
- `kubectl`
- `helm` (`>= 3.14`) with the `helm-diff` plugin (`helm plugin install https://github.com/databus23/helm-diff`)
- `helmfile` (`>= 0.165`, including v1.x)
- `docker` (with `buildx` if building on Apple Silicon for `linux/amd64` EKS nodes)
- All 6 Conclave repositories cloned side-by-side in one parent directory (`conclave-core`, `conclave-data`, `conclave-sandbox`, `conclave-agents`, `conclave-edge`, `conclave-platform`).

### 2. AWS Account Prerequisites (`us-east-1` default)
1. **Amazon Bedrock model access:** Ensure your account can invoke:
   - Anthropic Claude (`us.anthropic.claude-sonnet-4-5-20250929-v1:0` or your chosen Bedrock inference profile in `model.id`)
   - Amazon Titan Text Embeddings v2 (`amazon.titan-embed-text-v2:0`) — unless using `embedder: hashing` for a Bedrock-free test deploy.

   In Admin, Platform an admin can enable other Bedrock models, by ID or by ARN. The pods may call only what
   `bedrock_model_arns` lists in `terraform.tfvars`: by default Anthropic models, their `us.` inference profiles and the
   Titan embedder. The Amazon Nova models that a new install has in its list are not in it. For any other model, add its
   ARN there too, then run `make tf-plan` and `make tf-apply`. Until then AWS refuses the model, and a run on it fails and
   says so. What you set replaces the default, so keep the lines you still need:

   ```hcl
   bedrock_model_arns = [
     "arn:aws:bedrock:*::foundation-model/anthropic.*",
     "arn:aws:bedrock:*:*:inference-profile/us.anthropic.*",
     "arn:aws:bedrock:*::foundation-model/amazon.titan-embed-text-v2:0",
     "arn:aws:bedrock:*::foundation-model/amazon.nova-pro-v1:0",
     "arn:aws:bedrock:us-east-1:<ACCOUNT_ID>:application-inference-profile/<PROFILE_ID>",
   ]
   ```

   - An inference profile, also an application one, needs its own ARN and the foundation model's ARN in every region it
     can send a request to. A `*` for the region covers them all.
   - A provisioned model or a custom model deployment needs its own ARN.
   - After the first install, choose AWS Bedrock as the provider in Admin, Platform, even though `model.provider` already
     says it. From then on only that page's list decides which models run, and nothing in the environment adds to it.
   - A model marked "Price unknown" there is counted at a high rate, so spending caps still hold but are reached sooner.
   - When you upgrade to a version that takes ARNs, roll out agents, then core, then edge, and enter ARNs after all three.
   - An ARN of another region is called in that region, through the NAT gateway and not the VPC's Bedrock endpoint.
2. **ACM TLS certificate:** Issue or import an ACM certificate in your target region for your Conclave hostname (e.g. `conclave-test.example.com`).
3. **OIDC Identity Provider app (Okta, Microsoft Entra ID, or AWS Cognito):**
   - Register a confidential OIDC Web application.
   - Add Redirect URI: `https://<YOUR_HOST>/oauth2/idpresponse`
   - Request scopes: `openid`, `profile`, `email`
   - Keep the **Client ID**, **Client Secret**, and OIDC endpoints (`issuer`, `authorizationEndpoint`, `tokenEndpoint`, `userInfoEndpoint`).
4. **Optional — Amazon SES:** Verify a domain/email identity if you want `actions-relay` to send real emails (`relayMode: ses`). For a test environment without SES, set `relayMode: file` in `env.yaml` (writes approved emails to `/tmp/conclave-mailbox.jsonl` inside the relay pod).

---

## Step 0: Give Terraform a place for its state

The state is Terraform's record of everything it built. Without it, a running environment can no longer be changed or removed, so keep it in an S3 bucket with versions, not on one laptop:

```bash
export AWS_REGION=us-east-1
STATE_BUCKET=<YOUR_STATE_BUCKET>
# Outside us-east-1, add: --create-bucket-configuration LocationConstraint="$AWS_REGION"
aws s3api create-bucket --bucket "$STATE_BUCKET" --region "$AWS_REGION"
aws s3api put-bucket-versioning --bucket "$STATE_BUCKET" --versioning-configuration Status=Enabled
aws s3api put-public-access-block --bucket "$STATE_BUCKET" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true

cd conclave-platform
cp terraform/backend.example.hcl terraform/backend.hcl   # then fill in the bucket, key and region
```

If you already have a local `terraform.tfstate`, move it once with `terraform -chdir=terraform init -backend-config=backend.hcl -migrate-state`.

For an environment you will throw away, you can skip this and use `make tf-plan LOCAL_STATE=1`, which keeps the state in a file in `terraform/`.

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
> For a **disposable test environment** you plan to tear down later, override those three variables and set `disposable = true` as shown below. `disposable` lets `terraform destroy` delete the files, images and databases too, without a final snapshot.

**Example `conclave-platform/terraform/terraform.tfvars` (Test Environment):**

```hcl
region = "us-east-1"
env    = "test"

# IAM roles given cluster-admin. Only these get into the cluster, so include the one you use yourself.
# This must be the role's IAM ARN, not the "assumed-role" ARN that `aws sts get-caller-identity` prints. Find it with:
#   aws iam get-role --role-name <YOUR_ADMIN_ROLE> --query Role.Arn --output text
admin_role_arns = [
  "arn:aws:iam::<ACCOUNT_ID>:role/<YOUR_ADMIN_ROLE>",
]

# Optional: allow kubectl/helmfile from your current IP only (remove or set [] if using a VPC bastion/VPN)
# Find your IP with: curl -s https://checkip.amazonaws.com
eks_public_access_cidrs = ["<YOUR_PUBLIC_IP>/32"]

# Names the VPC may look up, besides AWS and the image registries. Every other lookup gets no answer, so sandbox code
# can't send data out inside one. List what you use: identity provider, model provider, CRM, chat, mail and push
# services, and every host in the sandbox chart's egress.allowed.
dns_allowed_domains = [
  "login.example.com",                                  # your identity provider
  # "openrouter.ai",                                    # model.provider: openrouter
  # "login.microsoftonline.com", "graph.microsoft.com", # authMode: entra
  # "slack.com", "*.slack.com",                         # Slack
  # "login.microsoftonline.com", "*.botframework.com", "smba.trafficmanager.net", # Teams
  # "fcm.googleapis.com", "*.push.services.mozilla.com", "*.push.apple.com", "*.notify.windows.com", # browser push
]

# Disposable test-env settings so `terraform destroy` can remove everything, audit bucket included:
disposable              = true
rds_deletion_protection = false
audit_object_lock_mode  = "GOVERNANCE"
audit_object_lock_years = 1

# Optional SES identity ARN (leave empty if using relayMode: file in test)
email_identity_arn = ""
```

> **Note:** For production, omit `disposable`, `eks_public_access_cidrs`, `rds_deletion_protection`, `audit_object_lock_mode`, and `audit_object_lock_years` so Terraform keeps private-only EKS API, Aurora deletion protection, and 7-year `COMPLIANCE` WORM audit retention.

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
export TAG=$(date +%Y%m%d-%H%M)   # new for every build: a tag can't be pushed twice, so it always means the same code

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

Run [`scripts/bootstrap-rds-secrets.sh`](scripts/bootstrap-rds-secrets.sh). This reads the Aurora master credentials from AWS Secrets Manager, copies them into Kubernetes, creates the required namespaces (`core`, `data`, `sandbox`, `agents`, `temporal`, `edge`, `observability`) and K8s Secrets (`conclave-app-admin`, `conclave-sandbox-db-admin`, `conclave-stores-admin`, `temporal-db`), and runs a short-lived `postgres:16-alpine` pod in the cluster that creates the `conclave_agents` database + `rds_iam` role, and the `temporal` + `temporal_visibility` databases with their own `temporal` login:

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
imageTag: "<TAG>"          # what you pushed in Step 2; images pushed by CI carry their own commit SHA: see imageTags in env.example.yaml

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
  emailDomain: <YOUR_EMAIL_DOMAIN>   # required: only name@<this domain> may sign in as "name"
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

It first copies the current database passwords from Secrets Manager into the cluster (`make secrets`), then runs [`cluster/helmfile.yaml.gotmpl`](cluster/helmfile.yaml.gotmpl) in dependency order:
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
kubectl -n data logs -l app.kubernetes.io/name=conclave-data-seed
# Expected output: {"store1_records": 15, "documents": 12}
# A seed Job that succeeded may already be gone; `helm -n data status conclave-data` then says "deployed".

# 3. Check health endpoint through the ALB (from inside the VPC / VPN / bastion)
curl -fsS "https://conclave-test.example.com/healthz"
```

### Accessing the Internal ALB in a Test Environment
Because [`conclave-edge` Ingress](../conclave-edge/deploy/helm/conclave-edge/templates/edge.yaml) is `alb.ingress.kubernetes.io/scheme: internal` and requires ALB OIDC (`CONCLAVE_EDGE_AUTH=alb`):
- **Recommended:** Connect through your corporate VPN / AWS Client VPN, or open an SSM port-forward session via a small EC2 jump box in the VPC (`aws ssm start-session --target <INSTANCE_ID> --document-name AWS-StartPortForwardingSessionToRemoteHost --parameters '{"host":["<ALB_DNS>"],"portNumber":["443"],"localPortNumber":["8443"]}'`) with a `/etc/hosts` entry mapping `127.0.0.1 conclave-test.example.com`.
- **Mapping IdP users to POC principals:** Ensure your OIDC `principalClaim` matches a seeded principal ID (`ana`, `ben`, `chloe`, `dana`, `elena`, `frank`), or provision your real IdP users/groups into `conclave-core` via SCIM (`/scim/v2/Users` & `/scim/v2/Groups`) or `seed/world.json`.
- **First super admin:** set `firstSuperAdmin` in the core chart to that person's principal ID or sign-in name. They get the role within a minute of existing, and give out the rest under Admin > Access.

---

## Ongoing Operations

- **RDS master password rotation (~7 days):** nothing to do. No running service uses the master login, and `make cluster` fetches the current passwords for the migration jobs first.
- **Rolling out code updates:** Push new images under a new tag (Step 2), update `imageTag` in `cluster/values/env.yaml`, and run `make cluster`.
- **Logs:** Container logs are in CloudWatch under `/aws/containerinsights/<cluster_name>/application` for `log_retention_days` (90). The sandbox's outbound attempts are the entries of the `conclave-egress-proxy` pods.
- **A lookup that gets no answer:** if a service can't find a host it should reach, add the name to `dns_allowed_domains` and run `make tf-plan` and `make tf-apply`.
- **Getting a file back:** a replaced or deleted room file stays in the artifact bucket as an old version for `artifact_history_days` (30), so it is there when you restore a database to an earlier time. The bucket policy lets only the Conclave roles read and delete versions; change it for the length of the repair. The agents' EFS storage is in AWS Backup.
- **Running smoke checks against the live edge:** Once authenticated, verify:
  1. Shared room (`Ana + Ben`) answers Northwind queries and surfaces **Click-to-Verify** chips (including `Page N` on `pdf-northwind-ic-memo`) with zero Falcon/Wealth/Equities canary leakage.
  2. Analyst sandbox execution runs inside a Fargate pod in namespace `sandboxes` and generates `.xlsx`/`.pdf` deliverables downloadable via `/api/artifacts/{id}`.
  3. Outbound email triggers the approval card, blocks unauthorized recipients via flow-check, and only drains through `conclave-actions-relay` after approval.

---

## Tearing Down a Disposable Test Environment

Only valid with `disposable = true`, `rds_deletion_protection = false` and `audit_object_lock_mode = "GOVERNANCE"` from Step 1. If you set them only now, run `make tf-plan` and `make tf-apply` first: `destroy` goes by the settings last applied.

```bash
cd conclave-platform

# 1. Remove Helm releases (deletes the ALB, Target Groups, and Fargate sandbox pods cleanly)
helmfile -f cluster/helmfile.yaml.gotmpl destroy
kubectl delete -f https://github.com/kubernetes-sigs/agent-sandbox/releases/download/v1.0.11/sandbox-with-extensions.yaml --ignore-not-found

# 2. Destroy AWS infrastructure. This also empties both S3 buckets and the image repositories; a bucket with many
#    files takes a while.
terraform -chdir=terraform destroy
```

## Moving an older environment to this version

Do these in order, before the next `make cluster`:

1. Fill in `terraform/backend.hcl` and move the state (Step 0), and set `admin_role_arns` and `dns_allowed_domains` in `terraform.tfvars`. If the role in `admin_role_arns` already has an access entry in the cluster, import it: `terraform -chdir=terraform import 'aws_eks_access_entry.admins["<ROLE_ARN>"]' <cluster_name>:<ROLE_ARN>`.
2. `make tf-plan` and `make tf-apply`. Read the plan for names your services use that are missing from `dns_allowed_domains`: they stop resolving when it is applied.
3. `./scripts/bootstrap-rds-secrets.sh`, then `make cluster` right after it. The first gives Temporal its own login; the second makes it use it.
4. If the RDS console says `pending-reboot` for a database, restart it now, not earlier: from then on it refuses connections without TLS, and the old Temporal setup had none.
