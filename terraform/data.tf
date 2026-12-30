resource "aws_kms_key" "data" {
  description         = "${local.name} data at rest (RDS, S3, EFS, Temporal payload codec)"
  enable_key_rotation = true
}

# The broker's token-signing key. The private half never leaves KMS; only the broker's role may sign.
resource "aws_kms_key" "broker" {
  description              = "${local.name} task-token signing (ES256)"
  key_usage                = "SIGN_VERIFY"
  customer_master_key_spec = "ECC_NIST_P256"
}

resource "aws_db_subnet_group" "main" {
  name       = local.name
  subnet_ids = aws_subnet.private[*].id
}

# Refuse any connection without TLS, tune planner for Aurora NVMe/SSD storage, and surface slow queries.
resource "aws_rds_cluster_parameter_group" "db" {
  name   = "${local.name}-postgresql16"
  family = "aurora-postgresql16"
  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }
  parameter {
    name  = "random_page_cost"
    value = "1.1"
  }
  parameter {
    name  = "effective_io_concurrency"
    value = "200"
  }
  parameter {
    name  = "log_min_duration_statement"
    value = "250"
  }
  # Never log bind parameters (which can carry labeled message bodies, summaries, or store content) into RDS logs.
  parameter {
    name  = "log_parameter_max_length"
    value = "0"
  }
  parameter {
    name  = "log_parameter_max_length_on_error"
    value = "0"
  }
}

# Three isolated Aurora Serverless v2 clusters:
# - "app":      core, agents state and sandbox state (Multi-AZ: 2 instances)
# - "stores":   data stores (store 1, documents/pgvector, actions outbox)
# - "temporal": Temporal workflow persistence only, isolated so it never contends with app traffic
resource "aws_rds_cluster" "db" {
  for_each                            = toset(["app", "stores", "temporal"])
  cluster_identifier                  = "${local.name}-${each.key}"
  engine                              = "aurora-postgresql"
  engine_version                      = "16.6"
  master_username                     = "conclave_admin"
  manage_master_user_password         = true
  iam_database_authentication_enabled = true
  db_subnet_group_name                = aws_db_subnet_group.main.name
  db_cluster_parameter_group_name     = aws_rds_cluster_parameter_group.db.name
  vpc_security_group_ids              = [aws_security_group.rds.id]
  storage_encrypted                   = true
  kms_key_id                          = aws_kms_key.data.arn
  backup_retention_period             = 14
  deletion_protection                 = var.rds_deletion_protection
  skip_final_snapshot                 = var.disposable
  final_snapshot_identifier           = var.disposable ? null : "${local.name}-${each.key}-final"
  copy_tags_to_snapshot               = true
  serverlessv2_scaling_configuration {
    min_capacity = var.disposable ? 0.5 : var.rds_min_capacity
    max_capacity = var.rds_max_capacity
  }
  lifecycle {
    precondition {
      condition     = (var.disposable ? 0.5 : var.rds_min_capacity) <= var.rds_max_capacity
      error_message = "Effective Aurora Serverless v2 min_capacity must be <= rds_max_capacity."
    }
  }
}

# Primary instance per cluster (preserving original "app" and "stores" resource keys for zero-downtime upgrades).
resource "aws_rds_cluster_instance" "db" {
  for_each             = aws_rds_cluster.db
  identifier           = "${each.value.cluster_identifier}-1"
  cluster_identifier   = each.value.id
  instance_class       = "db.serverless"
  engine               = each.value.engine
  engine_version       = each.value.engine_version
  db_subnet_group_name = aws_db_subnet_group.main.name
}

# Second serverless instance on the app cluster for Multi-AZ high availability.
resource "aws_rds_cluster_instance" "app_reader" {
  identifier           = "${aws_rds_cluster.db["app"].cluster_identifier}-2"
  cluster_identifier   = aws_rds_cluster.db["app"].id
  instance_class       = "db.serverless"
  engine               = aws_rds_cluster.db["app"].engine
  engine_version       = aws_rds_cluster.db["app"].engine_version
  db_subnet_group_name = aws_db_subnet_group.main.name
}

resource "aws_s3_bucket" "artifacts" {
  bucket        = "${local.name}-artifacts-${data.aws_caller_identity.me.account_id}"
  force_destroy = var.disposable
}

# Keeps replaced and deleted files for a while, so a database restored to an earlier time still finds its files.
resource "aws_s3_bucket_versioning" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.data.arn
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_public_access_block" "artifacts" {
  bucket                  = aws_s3_bucket.artifacts.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Backstop bucket policy: require TLS and deny object access from any IAM principal outside Conclave's data/sandbox/edge roles.
resource "aws_s3_bucket_policy" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource  = [aws_s3_bucket.artifacts.arn, "${aws_s3_bucket.artifacts.arn}/*"]
        Condition = { Bool = { "aws:SecureTransport" = "false" } }
      },
      {
        Sid       = "DenyNonConclaveObjectAccess"
        Effect    = "Deny"
        Principal = "*"
        Action    = ["s3:GetObject", "s3:GetObjectVersion", "s3:PutObject", "s3:DeleteObject", "s3:DeleteObjectVersion"]
        Resource  = "${aws_s3_bucket.artifacts.arn}/*"
        Condition = {
          ArnNotLike = {
            "aws:PrincipalArn" = [
              aws_iam_role.workload["data"].arn,
              "${aws_iam_role.workload["data"].arn}/*",
              aws_iam_role.workload["sandbox"].arn,
              "${aws_iam_role.workload["sandbox"].arn}/*",
              aws_iam_role.workload["edge"].arn,
              "${aws_iam_role.workload["edge"].arn}/*",
            ]
          }
        }
      },
      {
        Sid       = "DenyNonSandboxSnapshotAccess"
        Effect    = "Deny"
        Principal = "*"
        Action    = ["s3:GetObject", "s3:GetObjectVersion", "s3:PutObject", "s3:DeleteObject", "s3:DeleteObjectVersion", "s3:AbortMultipartUpload", "s3:PutObjectTagging"]
        Resource = [
          "${aws_s3_bucket.artifacts.arn}/sandbox-snapshots/*",
          "${aws_s3_bucket.artifacts.arn}/artifacts/sandbox-snapshots/*",
        ]
        Condition = {
          ArnNotLike = {
            "aws:PrincipalArn" = [
              aws_iam_role.workload["sandbox"].arn,
              "${aws_iam_role.workload["sandbox"].arn}/*",
            ]
          }
        }
      },
    ]
  })
}

resource "aws_s3_bucket_lifecycle_configuration" "artifacts" {
  bucket     = aws_s3_bucket.artifacts.id
  depends_on = [aws_s3_bucket_versioning.artifacts]
  # Room files, data rooms, calculators and answers point to objects under artifacts/ for as long as they exist, and
  # the database doesn't know when S3 removes one. So nothing there expires by age unless artifact_expiry_days asks for
  # it. Live sandbox-snapshots/ blobs are retained for as long as a live manifest references them, and deleted
  # explicitly by sandbox-mcp when unreferenced (GC) or when a session closes/expires.
  dynamic "rule" {
    for_each = var.artifact_expiry_days > 0 ? [var.artifact_expiry_days] : []
    content {
      id     = "expire"
      status = "Enabled"
      filter { prefix = "artifacts/" }
      expiration { days = rule.value }
    }
  }
  # Old versions of replaced and deleted files, for as long as a database can be restored to a time that used them.
  rule {
    id     = "expire-old-versions"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration { noncurrent_days = var.artifact_history_days }
    expiration { expired_object_delete_marker = true }
  }
  # Sandboxes save often, and a saved session is itself only kept for 7 days.
  rule {
    id     = "expire-old-snapshot-versions"
    status = "Enabled"
    filter { prefix = "sandbox-snapshots/" }
    noncurrent_version_expiration { noncurrent_days = min(7, var.artifact_history_days) }
  }
  rule {
    id     = "expire-old-snapshot-versions-nested"
    status = "Enabled"
    filter { prefix = "artifacts/sandbox-snapshots/" }
    noncurrent_version_expiration { noncurrent_days = min(7, var.artifact_history_days) }
  }
  rule {
    id     = "abort-artifact-multipart"
    status = "Enabled"
    filter { prefix = "artifacts/" }
    abort_incomplete_multipart_upload { days_after_initiation = 1 }
  }
  rule {
    id     = "abort-sandbox-multipart"
    status = "Enabled"
    filter { prefix = "sandbox-snapshots/" }
    abort_incomplete_multipart_upload { days_after_initiation = 1 }
  }
  rule {
    id     = "abort-sandbox-multipart-nested"
    status = "Enabled"
    filter { prefix = "artifacts/sandbox-snapshots/" }
    abort_incomplete_multipart_upload { days_after_initiation = 1 }
  }
  # Safety-net expiration only for objects explicitly tagged retired after a failed DeleteObject on a closed/GC'd session.
  rule {
    id     = "expire-retired-sandbox-snapshots"
    status = "Enabled"
    filter {
      and {
        prefix = "sandbox-snapshots/"
        tags   = { "conclave-retention" = "retired" }
      }
    }
    expiration { days = 14 }
  }
  rule {
    id     = "expire-retired-sandbox-snapshots-nested"
    status = "Enabled"
    filter {
      and {
        prefix = "artifacts/sandbox-snapshots/"
        tags   = { "conclave-retention" = "retired" }
      }
    }
    expiration { days = 14 }
  }
}

# Audit: token mints, reads and approvals exported here, write-once for seven years.
resource "aws_s3_bucket" "audit" {
  bucket              = "${local.name}-audit-${data.aws_caller_identity.me.account_id}"
  object_lock_enabled = true
  force_destroy       = var.disposable && var.audit_object_lock_mode == "GOVERNANCE"
}

resource "aws_s3_bucket_object_lock_configuration" "audit" {
  bucket = aws_s3_bucket.audit.id
  rule {
    default_retention {
      mode  = var.audit_object_lock_mode
      years = var.audit_object_lock_years
    }
  }
}

resource "aws_s3_bucket_versioning" "audit" {
  bucket = aws_s3_bucket.audit.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "audit" {
  bucket = aws_s3_bucket.audit.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.data.arn
    }
  }
}

resource "aws_s3_bucket_public_access_block" "audit" {
  bucket                  = aws_s3_bucket.audit.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_policy" "audit" {
  bucket = aws_s3_bucket.audit.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource  = [aws_s3_bucket.audit.arn, "${aws_s3_bucket.audit.arn}/*"]
        Condition = { Bool = { "aws:SecureTransport" = "false" } }
      },
    ]
  })
}

# Each agent task's Pi Durable storage.
resource "aws_efs_file_system" "harness" {
  encrypted       = true
  kms_key_id      = aws_kms_key.data.arn
  throughput_mode = "elastic"
}

resource "aws_efs_backup_policy" "harness" {
  file_system_id = aws_efs_file_system.harness.id
  backup_policy { status = "ENABLED" }
}

resource "aws_efs_mount_target" "harness" {
  count           = length(local.azs)
  file_system_id  = aws_efs_file_system.harness.id
  subnet_id       = aws_subnet.private[count.index].id
  security_groups = [aws_security_group.efs.id]
}
