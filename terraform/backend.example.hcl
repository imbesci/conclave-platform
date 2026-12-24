# Copy to backend.hcl and fill in; AWS_DEPLOY.md, Step 0, makes the bucket.
bucket       = "<YOUR_STATE_BUCKET>"
key          = "conclave/<ENV>.tfstate"
region       = "us-east-1"
encrypt      = true
use_lockfile = true
