# Container image repositories for every Conclave service and the sandbox executor image.
resource "aws_ecr_repository" "conclave" {
  for_each = toset(["conclave-core", "conclave-data", "conclave-sandbox-mcp", "conclave-executor", "conclave-agents", "conclave-edge"])
  name     = each.key
  # A tag names one build for good, so every pod of a release runs the same code. Push each build under its commit SHA.
  image_tag_mutability = "IMMUTABLE"
  force_delete         = var.disposable
  image_scanning_configuration {
    scan_on_push = true
  }
  encryption_configuration {
    encryption_type = "KMS"
    kms_key         = aws_kms_key.data.arn
  }
}
