# conclave-platform

How Conclave runs: on one machine for development, and on AWS for real. Also the end-to-end tests that check the
access rule holds through every layer.

| Repo | Namespace | What it is |
|---|---|---|
| [conclave-core](https://github.com/imbesci/conclave-core) | `core` | Labels and scope, spaces and epochs, tasks, the credential broker, approvals, the shared MCP kit |
| [conclave-data](https://github.com/imbesci/conclave-data) | `data` | MCP servers for the warehouse, documents, CRM and actions |
| [conclave-sandbox](https://github.com/imbesci/conclave-sandbox) | `sandbox`, `sandboxes` | Sandbox MCP tools on Agent Sandbox warm pools (Fargate) |
| [conclave-agents](https://github.com/imbesci/conclave-agents) | `agents` | Pi Durable harnesses supervised by Temporal |
| [conclave-edge](https://github.com/imbesci/conclave-edge) | `edge` | The web app and the API browsers call |
| conclave-platform | | Terraform, the cluster install, the local stack, end-to-end tests |

Clone all six side by side.

Writing code here? Follow [AGENTS.md](AGENTS.md).

## Features

- **Multiplayer Human + Agent Workspaces, Multi-Session Personal Desk & Zero-Jank UI:** Collaborate live with teammates and specialist agents (`lead`, `analyst`, `researcher`, `reviewer`) across **multi-session Personal workspaces** (`+ New session`, auto-titling, inline rename/archive, live **Working** vs **Idle** grouping with `Approval` / `Review` badges), **Private** multi-person rooms, and policy-scoped **Division** spaces. Includes multi-tab online presence avatars, live typing indicators, `@`/`/`/`#` composer autocomplete, sub-50ms live token/thinking/tool-activity streaming over PG `LISTEN/NOTIFY` + SSE/WebSocket, live run steering, minimalist high-density Tailwind CSS v4 + spartan/ui Light/Dark UI, user-scoped SWR caching, skeleton loaders, and 65ms dwell-hover prefetching.
- **Microsoft Entra ID + ACG Groups Auth & Live OpenRouter / Bedrock Routing:** Authenticate via Microsoft Entra ID Bearer JWTs or reverse-proxy OIDC headers (`CONCLAVE_EDGE_AUTH=entra`) with RS256/384/512 JWKS validation, direct ACG group names and/or Entra GUID mapping, Microsoft Graph `/me/transitiveMemberOf` overage fallback (>200 groups), barrier-conflict fail-closed checks, and atomic core epoch/task rescoping on group changes. Switch live between **OpenRouter** (write-only AES-256-GCM encrypted API key + any free-text model ID), **Amazon Bedrock**, and local **Scripted** mode directly from Admin → Platform without restarting pods.
- **In-Room File Uploads & Rich Markdown:** Drag-and-drop, paste, or attach PDFs, Word (`.docx`), Excel (`.xlsx`), PowerPoint (`.pptx`), CSVs, Markdown, TXT, and JSON directly into any room with automatic epoch/label inheritance, per-page text extraction (`room_files.search` / `room_files.read`), Click-to-Verify page previews, and full GFM Markdown rendering (including inline fenced ```` ```chart ```` and ```` ```mermaid ```` blocks) with right-aligned financial tables in a Tailwind CSS v4 + spartan/ui Light/Dark workspace.
- **Unified Split-Pane Artifact Drawer, Interactive Charts & Extend-HQ Live Office Viewers:** Inspect and collaborate on every room artifact in one resizable split pane—including agent-generated interactive SVG charts (`bar`, `grouped_bar`, `stacked_bar`, `line`, `area`, `waterfall`, `scatter`, `donut`) with hover tooltips, clickable series toggles, data table toggle, and styled SVG/CSV export; air-gapped Mermaid diagrams; fail-closed sandboxed HTML/SVG frames (`sandbox=""` with scripts disabled, inert `DOMParser` allowlist sanitization, and strict `default-src 'none'` / `frame-src blob:` CSP); self-hosted Extend-HQ Rust/WASM `.docx`/`.xlsx`/`.pptx` viewers with live Word/Excel editing and **"Save as v(N+1)"** immutable version history; inline PDF & image previews; versioned `artifacts__read` / `artifacts__create` / `artifacts__revise` surgical diffs and **"Revise with agent"**; and anchored review comments that inherit exact IFC taint labels.
- **Pinned Room Context (Labeled Persistent Memory):** Pin key agent answers or deal assumptions directly to a room's sidebar with exact `label_ids` and private-room epoch inheritance—automatically injected into future agent runs (with `read_log` taint propagation to prevent label laundering) and `memory__read` full-text inspection.
- **Reusable Prompt Templates & Agent Skills (`SKILL.md`):** Create and run global, division, and private personal slash-command templates and procedural Agent Skills (including built-in `/ic-memo`, `/covenant-check`, `/comp-table`, `/red-flag-scan`) with typed parameters (`text`, `number`, `select`), inline parameter runner, canonical core slug resolution, WORM-audited rendered prompts, and platform kill-switch enforcement on autonomous `skills__load`.
- **Side-by-Side & Unified Diff Viewer:** Compare uploaded document versions (e.g., Credit Agreement v1 vs v2) or playbook runs side-by-side or unified with full-text SHA-256 verification, truncation/no-text warnings, decimal-accurate leverage & financial metric delta tables, added/removed findings, and Click-to-Verify source & page jumps.
- **Dynamic Room Entitlement Intersection & Epochs:** Agents in a private room automatically narrow to the exact intersection (`∩`) of what *every* member is permitted to see (`all_of` / `any_of` labels enforced via forced PostgreSQL Row-Level Security). Adding a member advances the space epoch, hides pre-join history from newcomers, and delivers in-flight work privately to its requester; removing a member or revoking a group via SCIM terminates in-flight tokens immediately.
- **Information Barriers & Time-Boxed Wall-Crossings:** Enforces Chinese-wall barriers between conflicting teams (with anti-oracle neutral directory checks) and supports Compliance-approved, time-limited wall-crossing exceptions.
- **Roles from Tick-Box Permissions:** Super admins build roles from single permissions and give them to people for the whole firm or one division; nobody can hand out a permission they don't hold. Built-in `platform_admin`, `compliance_admin`, and `division_admin` keep strict privilege boundaries—no admin can read private rooms or personal workspaces. Includes emergency fail-closed kill switches (`actions_frozen`), live connector enable/disable, and SCIM v2 user/group provisioning.
- **Closed Rooms, Legal Holds & Spend Caps:** Close a room when the deal is done: read-only for everyone (enforced in the database), exportable with file hashes, kept for as long as the firm says, and held by Compliance if need be. See cost by month, division, person, and model, and cap it per firm or division.
- **Files from SharePoint, OneDrive & Network Folders:** People browse with their own Microsoft sign-in and copy files into a room; scanned pages are read on the machine, so quotes are highlighted on the scan itself. Set-up is in the `conclave-edge` README.
- **Zero Raw Credentials (KMS Broker):** Agents and sandboxes never see database passwords or API keys. `conclave-broker` mints 5-minute, single-server, single-tool ES256 JWTs signed inside AWS KMS (`ECC_NIST_P256`), re-checked live by MCP guards on every call.
- **Click-to-Verify Citations & Lineage DAG:** Every source chip opens a live-verified drawer showing the exact SQL warehouse row/aggregate, highlighted Markdown passage or **1-indexed PDF page**, uploaded room file page, pinned memory, CRM note, or Python sandbox cell—re-checked against `viewer_permitted` at inspect time—alongside a full task provenance DAG.
- **Labeled Data Plane & Multi-Page PDF / Office Ingestion:** Out-of-the-box MCP servers for structured SQL (`store1-mcp`), `pgvector` semantic search over Markdown, multi-page PDFs, and Word/Excel/PowerPoint files via Extend-HQ (`extend-pages`, `duke-sheets`, `extend-slides`) with hidden-slide/sheet/deleted-revision filtering (`docs-mcp`), per-user ACL client notes (`crm-mcp`, suppressed in policy-scoped division spaces), and flow-checked outbound actions (`actions-mcp` + outbox relay).
- **Isolated MicroVM / Docker Sandboxes & Extend-HQ Office Deliverables:** Executes agent-written Python and isolated Rust-backed Extend-HQ Office tools (`office_inspect`, `office_export_html`, `office_create`, `office_mutate`, `render_deliverable`) inside routeless AWS Fargate microVM warm pools (or locked-down `--network=none` Docker containers locally) with allowlisted Envoy egress, deterministic OOXML/zip-bomb/tar-bomb/DLP scanning, and watermarked `.docx`, `.xlsx` (live evaluated formulas via DukeSheets), `.pptx`, and `.pdf` deliverables.
- **Taint Tracking, Outbound Flow-Checks & Multi-Stage Approvals:** Tracks every label an agent reads into a task taint ledger, blocks outbound emails/shares to unauthorized recipients before approval is even requested, and supports declarative multi-stage approval policies (e.g., requester → Compliance) with zero-worker-hold Temporal sleep.
- **Microsoft Teams Channel Bridge:** Binds division or private spaces to Teams channels with HMAC-SHA256 replay-protected webhooks, self-confirmed user links, live flow-checked answer delivery, and interactive Adaptive Cards v1.5 multi-stage approvals.
- **Scheduled Playbooks & Diff Alerts:** Recurring division and global playbooks powered by KMS-encrypted Temporal Schedules (`AES-256-GCM`) with metric/bullet diffing, configurable materiality thresholds, and Inbox delta alerts.
- **Immutable Audit & Enterprise AWS Infrastructure:** 7-year S3 Object Lock WORM audit trail, redacted OpenTelemetry → AWS X-Ray tracing, private EKS 1.34 + 3× Aurora PostgreSQL 16.6 Serverless v2 (RDS IAM auth) + EKS Pod Identity + VPC CNI default-deny NetworkPolicies, plus opt-in POC seed Jobs and an 18-test end-to-end canary suite.

## Architecture

```mermaid
flowchart TB
  subgraph Edge["1. Entry & Edge Plane (ns: edge · conclave-edge)"]
    direction LR
    UI["React SPA + Internal OIDC ALB"]
    Bridge["Teams Bridge (HMAC-SHA256)"]
    EdgeAPI["conclave-edge-api (SSE, Citations, Lineage, Approvals)"]
    UI --> EdgeAPI
    Bridge --> EdgeAPI
  end

  subgraph Core["2. Control Plane (ns: core · conclave-core)"]
    direction TB
    Session["conclave-session (Spaces, Epochs, Barriers, SCIM, Approvals, Citations)"]
    Policy["conclave-policy (Cedar, Label Intersection, Flow-Check)"]
    Broker["conclave-broker (5-min ES256 KMS Task Tokens)"]
  end

  subgraph Agents["3. Durable Agent Plane (ns: agents, temporal · conclave-agents)"]
    direction TB
    AgentsAPI["conclave-agents-api (Workflows & Playbook Schedules)"]
    Temporal["Temporal Server + KMS Codec (AES-256-GCM)"]
    Worker["conclave-agents-worker (Pi Durable + Bedrock Claude)"]
    AgentsAPI --> Temporal --> Worker
  end

  subgraph Data["4. Labeled Data Plane (ns: data · conclave-data)"]
    direction LR
    Store1["store1-mcp (SQL + Forced RLS)"]
    Docs["docs-mcp (pgvector Markdown & PDFs + Page RLS)"]
    CRM["crm-mcp (Per-User ACL Notes)"]
    Actions["actions-mcp + relay (Flow-Check + Multi-Stage Approvals, a Temporal workflow per email)"]
  end

  subgraph Sandbox["5. Isolated Sandbox Plane (ns: sandbox, sandboxes · conclave-sandbox)"]
    direction TB
    SandboxMCP["conclave-sandbox-mcp + Reaper (.xlsx / .pptx / .pdf Export Scan)"]
    Fargate["Fargate MicroVM Warm Pool (Routeless Subnets, No DNS/IMDS)"]
    Envoy["Envoy Egress Proxy (172.20.255.128:3128)"]
    SandboxMCP --> Fargate --> Envoy
  end

  subgraph AWS["6. AWS Infrastructure Backbone (conclave-platform)"]
    direction LR
    Aurora["3x Aurora PG 16.6 (app, stores, temporal)"]
    KMS["AWS KMS (Broker ES256, Data Envelope, EKS)"]
    S3["S3 Artifacts + 7-yr WORM Audit"]
    BedrockEFS["Amazon Bedrock (Claude + Titan v2) & EFS"]
    OTel["OTel Collector -> AWS X-Ray (Redacted)"]
  end

  EdgeAPI -- "Projected K8s SA JWT (conclave-internal)" --> Session
  EdgeAPI -- "Projected K8s SA JWT" --> AgentsAPI
  Worker -- "Mint Tool Token" --> Broker
  Worker -- "Broker ES256 JWT + Live Guard" --> Data
  Worker -- "Broker ES256 JWT + Live Guard" --> SandboxMCP
  Data --> Policy
  SandboxMCP --> Policy
  Core --> Aurora
  Core --> KMS
  Core --> S3
  Agents --> Aurora
  Agents --> BedrockEFS
  Agents --> KMS
  Data --> Aurora
  Data --> S3
  Data --> BedrockEFS
  SandboxMCP --> Aurora
  SandboxMCP --> S3
  EdgeAPI -. "S3 Artifact Download" .-> S3
```

**Core security invariants:**
- **Room intersection & epochs:** Agents see only the intersection (`∩`) of everyone in a private room; member joins or SCIM revocations bump the epoch and hide pre-join history.
- **No role opens a private room:** permissions cover administration only, for `super_admin` too. Name the first super admin with `CONCLAVE_FIRST_SUPER_ADMIN`.
- **Zero raw credentials:** Agents and Fargate sandboxes never hold DB passwords or API keys—only 5-minute KMS-signed, single-tool task JWTs.
- **Live Click-to-Verify:** Every citation chip (SQL row, PDF page, CRM note, sandbox cell) is re-checked live against `viewer_permitted`.

## Local

```sh
docker compose up -d postgres        # or any Postgres 16 with pgvector on :5432, trust auth
make up                              # migrate, start all 14 processes; the first time also seed the demo firm
open http://localhost:8080           # sign in as ana, ben, chloe or dana
make down
```

`make up` runs `local/stack.py`, which uses only the standard library. It starts Temporal's dev server, core
(session, policy, broker), the data servers and the CRM mock, the outbox relay, sandbox-mcp on the local backend,
the agent worker and API, and the edge. Logs, files, the outbox mailbox and agent storage go in `.conclave/`, or in
`CONCLAVE_STATE_DIR` if you set it. Models
are scripted by default; set `CONCLAVE_MODEL_PROVIDER=openrouter` + `OPENROUTER_API_KEY` + `CONCLAVE_MODEL_ID` (for
example `CONCLAVE_MODEL_ID=openai/gpt-4o`), or set `CONCLAVE_MODEL_PROVIDER=bedrock` (with AWS credentials) to use Claude
on Bedrock. An admin can also do this live in **Admin → Platform**: store an encrypted OpenRouter API key, choose the
provider, and list the models enabled for it (up to 10 per provider). People, workflows and the default models can only
use models on that list; a default set by the environment is allowed while it is in force.

The services listen on this machine only and share secrets made on the first run (`.conclave/service-token`,
`.conclave/crm-key`). In `dev` sign-in anyone who can open the page can be anyone, so share it only through something
that checks people first. `make seed` puts the demo firm's people, divisions, connectors and policies back as they were;
`make up` seeds only an empty stack, so what you change in the admin pages stays.

`make obs-up` starts `grafana/otel-lgtm` (Grafana + Tempo + Loki + Prometheus) on <http://127.0.0.1:3000> with OTLP on
`127.0.0.1:4318`/`4317` for local trace viewing (loopback-only with Grafana host enforcement, Explore enabled, and
anonymous Viewer role). For local WORM audit chain verification, Pi harness JSONL token/cost summaries, sandbox
workspace inspection, and read-only SQL diagnostics (`make up` or `python3 local/stack.py observer` creates the
read-only `conclave_observer` login; note that row-level security hides labeled store rows from it):

```sh
uv run --group obs python -m observability audit verify
uv run --group obs python -m observability harness stats
uv run --group obs python -m observability sandbox sessions
uv run --group obs python -m observability sql conclave_app "SELECT count(*) FROM space"
```

### Microsoft Entra ID & ACG Groups (`CONCLAVE_EDGE_AUTH=entra`)

For production Entra ID authentication with ACG groups:
- Place your Entra ID reverse proxy (Azure App Proxy, `oauth2-proxy`, Envoy OIDC, or Azure Easy Auth) in front of
  `conclave-edge-api` forwarding `Authorization: Bearer <jwt>` or `x-ms-token-aad-id-token` (and
  `x-ms-token-aad-access-token` if users exceed the 200-group JWT overage threshold). The web app also supports signing
  in directly with a short-lived Entra Bearer JWT (stored in `sessionStorage` only; WebSockets authenticate via
  `Sec-WebSocket-Protocol: conclave-v1, conclave-bearer.<jwt>` and never put tokens in the URL).
- Set `CONCLAVE_EDGE_AUTH=entra`, `CONCLAVE_ENTRA_TENANT_ID`, `CONCLAVE_ENTRA_AUDIENCE`, and `CONCLAVE_EMAIL_DOMAIN`
  (required in `entra` mode). Map Entra group GUIDs with `CONCLAVE_ENTRA_GROUP_MAP` (JSON) and/or enforce barriers
  fail-closed with `CONCLAVE_ENTRA_BARRIER_GROUPS` (JSON). When also configuring Entra SCIM 2.0 provisioning
  (`/scim/v2/Users` & `/scim/v2/Groups`), map SCIM `externalId` ← Entra `objectId` (UUID) rather than Entra's default
  `mailNickname` mapping (non-UUID `externalId` values are safely ignored). See `AWS_DEPLOY.md` for Helm / EKS values
  (`authMode: entra` and `coreSecretEncKeySecret` for storing OpenRouter API keys).

### The demo firm

| Person | Groups |
|---|---|
| Ana Reyes | research, credit, deal-falcon |
| Ben Okafor | research, credit, wealth-clients |
| Chloe Park | research, equities |
| Dana Wu | research, credit, deal-falcon (behind the information barrier) |

Records only some people may see carry canary strings: Falcon `CANARY-FALCON-7731`, wealth `CANARY-WEALTH-4410`,
equities `CANARY-EQ-2209`.

### End-to-end tests (`e2e/`)

```sh
make up-e2e && make e2e
```

They cancel running tasks and freeze outgoing actions for a moment, so they only run against a stack started for tests.
`CONCLAVE_E2E_OK=1 make e2e` runs them against any other stack; use it only when nobody else is on it. `make test` runs
this repository's own tests, which need no stack.

Through the edge, as real people:

- In Ana and Ben's room the agents use research and credit data and their shared client notes. Every canary, and
  every record or note only one of them can see, stays out.
- Each personal workspace sees its owner's own data.
- A room is invisible to people outside it.
- An email waits for the requester's approval, the other person can't approve it, and it is sent once.
- An email to someone who can't read the sources is refused before anyone is asked to approve it.
- A division space's scope comes from its policy: per-person client notes never appear there.
- The lead can run code in a sandbox.

## AWS

See the full step-by-step deployment, POC seeding, verification, and test-environment teardown runbook in **[AWS_DEPLOY.md](AWS_DEPLOY.md)**.

Quick summary:

```sh
cp terraform/backend.example.hcl terraform/backend.hcl       # where Terraform keeps its state
make tf-plan && make tf-apply                                # VPC, EKS, Aurora x3, ECR, S3, KMS, EFS, Pod Identity
# Build & push all 6 images to ECR (see AWS_DEPLOY.md Step 2)
make agent-sandbox                                           # Agent Sandbox CRDs and controller
./scripts/bootstrap-rds-secrets.sh                           # Aurora DBs, conclave_agents IAM role, K8s secrets
cp cluster/values/env.example.yaml cluster/values/env.yaml   # fill from `terraform -chdir=terraform output`
make cluster                                                 # helmfile: LB controller, OTel, Temporal, the 5 Conclave charts
```

What Terraform builds (`terraform/`):

- **Network.** Private subnets for nodes and pods; separate sandbox subnets with no route out of the VPC; VPC
  endpoints for STS, KMS, Secrets Manager, Bedrock, ECR, EKS, EFS, logs, X-Ray, SMTP and S3. The sandbox subnets
  reach only ECR (this account's registries) and an S3 endpoint that serves nothing but ECR's image layers. Endpoints
  refuse other accounts' credentials, and the VPC looks up only AWS, the image registries and `dns_allowed_domains`.
- **EKS.** Private API endpoint by default (optional IP-restricted public CIDR for test environments), secrets
  encrypted with KMS, EC2 nodes with instance metadata closed to pods, VPC CNI NetworkPolicy + security groups for
  pods, and a Fargate profile for the `sandboxes` namespace.
- **Sandbox network.** Executor security group: outbound only to the egress proxy (plus image pulls), inbound
  only kubelet from the control plane. Fargate doesn't enforce NetworkPolicy, so this is the wall.
- **Data.** Three Aurora PostgreSQL 16.6 Serverless v2 clusters (`app` Multi-AZ for core, agents and sandbox state;
  `stores` for the data stores + pgvector; `temporal` for Temporal workflow persistence), IAM authentication for
  every service user; an artifact bucket (KMS, private; files stay until `artifact_expiry_days` says otherwise); an audit bucket with seven-year Object Lock
  in compliance mode (configurable to `GOVERNANCE` for disposable test environments); EFS for Pi Durable task storage.
- **Keys.** The broker's ES256 signing key lives in KMS (`ECC_NIST_P256`, sign only); only core's role may use it.
  Temporal workflow payloads are envelope-encrypted with the KMS data key.
- **Identity.** One Pod Identity role per workload, each with only its own database user, bucket access, Bedrock
  models or signing key.

CI runs `terraform fmt`, `init -backend=false`, `validate` and `test` (with AWS faked), `ruff check`, `pytest`, and `helm lint`.
