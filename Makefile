# Local: `make up` (needs Postgres with pgvector, e.g. `docker compose up -d`), `make e2e`, `make down`.
# AWS:   `make tf-plan`, `make tf-apply`, `make agent-sandbox`, `make cluster`.
AGENT_SANDBOX_VERSION ?= v1.0.11

.PHONY: up down status obs-up obs-down obs-status e2e test-all tf-init tf-plan tf-apply agent-sandbox cluster

up:
	python3 local/stack.py up

down:
	python3 local/stack.py down

status:
	python3 local/stack.py status

obs-up:
	python3 local/stack.py obs-up

obs-down:
	python3 local/stack.py obs-down

obs-status:
	python3 local/stack.py obs-status

e2e:
	uv run pytest e2e

# Every repo's own tests (each needs Postgres on :5432).
test-all:
	cd ../conclave-core && uv run pytest
	cd ../conclave-data && uv run pytest
	cd ../conclave-sandbox && uv run pytest
	cd ../conclave-agents && pnpm test
	cd ../conclave-edge && uv run pytest

tf-init:
	terraform -chdir=terraform init

tf-plan: tf-init
	terraform -chdir=terraform plan -out=conclave.plan

tf-apply:
	terraform -chdir=terraform apply conclave.plan

# Core controller and extensions (SandboxTemplate, SandboxClaim, SandboxWarmPool) in one manifest.
agent-sandbox:
	kubectl apply --server-side -f https://github.com/kubernetes-sigs/agent-sandbox/releases/download/$(AGENT_SANDBOX_VERSION)/sandbox-with-extensions.yaml

cluster:
	helmfile -f cluster/helmfile.yaml.gotmpl apply
