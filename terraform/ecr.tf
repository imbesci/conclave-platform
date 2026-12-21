# Container image repositories for every Conclave service and the sandbox executor image.
resource "aws_ecr_repository" "conclave" {
  for_each = toset(["conclave-core", "conclave-data", "conclave-sandbox-mcp", "conclave-executor", "conclave-agents", "conclave-edge"])
  name     = each.key
  # MUTABLE allows POC deploys using `latest`; switch to IMMUTABLE once all environments pin commit SHA tags.
  image_tag_mutability = "MUTABLE"
  image_scanning_configuration {
    scan_on_push = true
  }
  encryption_configuration {
    encryption_type = "KMS"
    kms_key         = aws_kms_key.data.arn
  }
}
