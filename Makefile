# Local: `make up` (needs Postgres with pgvector, e.g. `docker compose up -d`), `make e2e`, `make down`.
# AWS:   `make tf-plan`, `make tf-apply`, `make agent-sandbox`, `make cluster`. With OpenTofu, add TF=tofu.
TF ?= terraform
AGENT_SANDBOX_VERSION ?= v1.0.11

.PHONY: up up-e2e seed down status obs-up obs-down obs-status obs-ui-up obs-ui-down obs-ui-status e2e test test-all tf-init tf-plan tf-apply agent-sandbox secrets cluster

up:
	python3 local/stack.py up

# The same stack, marked as one for tests, so `make e2e` runs against it.
up-e2e:
	python3 local/stack.py up --e2e

# Put the demo people, divisions, settings and records back as they were. Undoes what admins changed.
seed:
	python3 local/stack.py seed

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

obs-ui-up:
	python3 local/stack.py obs-ui-up

obs-ui-down:
	python3 local/stack.py obs-ui-down

obs-ui-status:
	python3 local/stack.py obs-ui-status

e2e:
	uv run pytest e2e

# This repository's own tests. The database ones run when CONCLAVE_TEST_PG names a Postgres.
test:
	uv run --all-groups pytest

# Every repo's own tests (each needs Postgres on :5432).
test-all:
	cd ../conclave-core && uv run pytest
	cd ../conclave-data && uv run pytest
	cd ../conclave-sandbox && uv run pytest
	cd ../conclave-agents && pnpm test
	cd ../conclave-edge && uv run pytest

# State goes to the S3 bucket in terraform/backend.hcl. LOCAL_STATE=1 keeps it in a file on this machine instead: only
# for a test environment you will throw away, because without the file Terraform can't change or remove anything.
tf-init:
ifdef LOCAL_STATE
	printf 'terraform {\n  backend "local" {}\n}\n' > terraform/backend_override.tf
endif
	@if [ -f terraform/backend_override.tf ]; then \
	  $(TF) -chdir=terraform init; \
	elif [ -f terraform/backend.hcl ]; then \
	  $(TF) -chdir=terraform init -backend-config=backend.hcl; \
	else \
	  echo "Terraform has nowhere to keep its state. Fill in terraform/backend.hcl (AWS_DEPLOY.md, Step 0)," \
	    "or add LOCAL_STATE=1 for an environment you will throw away."; exit 1; \
	fi

tf-plan: tf-init
	$(TF) -chdir=terraform plan -out=conclave.plan

tf-apply:
	$(TF) -chdir=terraform apply conclave.plan

# Core controller and extensions (SandboxTemplate, SandboxClaim, SandboxWarmPool) in one manifest.
agent-sandbox:
	kubectl apply --server-side -f https://github.com/kubernetes-sigs/agent-sandbox/releases/download/$(AGENT_SANDBOX_VERSION)/sandbox-with-extensions.yaml

# RDS changes the master passwords about every 7 days, and the migration jobs need the current ones.
secrets:
	TF="$(TF)" ./scripts/refresh-db-secrets.sh

cluster: secrets
	helmfile -f cluster/helmfile.yaml.gotmpl apply
