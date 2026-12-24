# One role per workload, bound to its Kubernetes service account with EKS Pod Identity. Each gets only what it uses:
# rds-db:connect for its own database user, the artifact bucket, Bedrock, KMS signing/encryption, or X-Ray.
locals {
  db_user_arn = { for k, c in aws_rds_cluster.db : k => "arn:aws:rds-db:${var.region}:${data.aws_caller_identity.me.account_id}:dbuser:${c.cluster_resource_id}" }
  artifacts   = aws_s3_bucket.artifacts.arn
  audit       = aws_s3_bucket.audit.arn

  workloads = {
    core = {
      namespace = "core", service_account = "conclave-core"
      statements = concat([
        { Effect = "Allow", Action = ["rds-db:connect"], Resource = ["${local.db_user_arn.app}/conclave_core"] },
        { Effect = "Allow", Action = ["kms:Sign", "kms:GetPublicKey"], Resource = [aws_kms_key.broker.arn] },
        { Effect = "Allow", Action = ["s3:PutObject", "s3:GetObject"], Resource = ["${local.audit}/*"] },
        { Effect = "Allow", Action = ["s3:ListBucket"], Resource = [local.audit] },
        { Effect = "Allow", Action = ["kms:GenerateDataKey", "kms:Decrypt"], Resource = [aws_kms_key.data.arn] },
      ], var.email_identity_arn == "" ? [] : [{ Effect = "Allow", Action = ["ses:SendEmail", "ses:SendRawEmail"], Resource = [var.email_identity_arn] }])
    }
    data = {
      namespace = "data", service_account = "conclave-data"
      statements = concat([
        { Effect = "Allow", Action = ["rds-db:connect"], Resource = ["${local.db_user_arn.stores}/conclave_mcp_reader", "${local.db_user_arn.stores}/conclave_actions_writer"] },
        # Without it S3 answers "forbidden" instead of "not found" for a missing object, and a lost file looks like an outage.
        { Effect = "Allow", Action = ["s3:ListBucket"], Resource = [local.artifacts] },
        { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject", "s3:AbortMultipartUpload"], Resource = ["${local.artifacts}/artifacts/*"] },
        { Effect = "Allow", Action = ["bedrock:InvokeModel"], Resource = var.bedrock_model_arns },
        { Effect = "Allow", Action = ["kms:GenerateDataKey", "kms:Decrypt"], Resource = [aws_kms_key.data.arn] },
      ], var.email_identity_arn == "" ? [] : [{ Effect = "Allow", Action = ["ses:SendEmail"], Resource = [var.email_identity_arn] }])
    }
    sandbox = {
      namespace = "sandbox", service_account = "conclave-sandbox-mcp"
      statements = [
        { Effect = "Allow", Action = ["rds-db:connect"], Resource = ["${local.db_user_arn.app}/conclave_sandbox_mcp"] },
        # Without it S3 answers "forbidden" instead of "not found" for a missing object, and a lost file looks like an outage.
        { Effect = "Allow", Action = ["s3:ListBucket"], Resource = [local.artifacts] },
        { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = ["${local.artifacts}/artifacts/*"] },
        { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload", "s3:PutObjectTagging"], Resource = ["${local.artifacts}/sandbox-snapshots/*", "${local.artifacts}/artifacts/sandbox-snapshots/*"] },
        { Effect = "Allow", Action = ["kms:GenerateDataKey", "kms:Decrypt"], Resource = [aws_kms_key.data.arn] },
      ]
    }
    agents = {
      namespace = "agents", service_account = "conclave-agents-worker"
      statements = [
        { Effect = "Allow", Action = ["rds-db:connect"], Resource = ["${local.db_user_arn.app}/conclave_agents"] },
        { Effect = "Allow", Action = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"], Resource = var.bedrock_model_arns },
        { Effect = "Allow", Action = ["kms:GenerateDataKey", "kms:Decrypt"], Resource = [aws_kms_key.data.arn] },
      ]
    }
    agents-api = {
      namespace = "agents", service_account = "conclave-agents-api"
      statements = [
        { Effect = "Allow", Action = ["rds-db:connect"], Resource = ["${local.db_user_arn.app}/conclave_agents"] },
        { Effect = "Allow", Action = ["kms:GenerateDataKey", "kms:Decrypt"], Resource = [aws_kms_key.data.arn] },
      ]
    }
    edge = {
      namespace = "edge", service_account = "conclave-edge-api"
      statements = [
        # Without it S3 answers "forbidden" instead of "not found" for a missing object, and a lost file looks like an outage.
        { Effect = "Allow", Action = ["s3:ListBucket"], Resource = [local.artifacts] },
        { Effect = "Allow", Action = ["s3:GetObject"], Resource = ["${local.artifacts}/artifacts/*"] },
        { Effect = "Allow", Action = ["s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload"], Resource = ["${local.artifacts}/artifacts/*/uploads/*"] },
        { Effect = "Allow", Action = ["kms:GenerateDataKey", "kms:Decrypt"], Resource = [aws_kms_key.data.arn] },
      ]
    }
    otel = {
      namespace = "observability", service_account = "otel-collector"
      statements = [
        { Effect = "Allow", Action = ["xray:PutTraceSegments", "xray:PutTelemetryRecords", "xray:GetSamplingRules", "xray:GetSamplingTargets"], Resource = ["*"] },
      ]
    }
  }
}

resource "aws_iam_role" "workload" {
  for_each = local.workloads
  name     = "${local.name}-${each.key}"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "pods.eks.amazonaws.com" }, Action = ["sts:AssumeRole", "sts:TagSession"] }]
  })
}

resource "aws_iam_role_policy" "workload" {
  for_each = local.workloads
  role     = aws_iam_role.workload[each.key].id
  policy   = jsonencode({ Version = "2012-10-17", Statement = each.value.statements })
}

resource "aws_eks_pod_identity_association" "workload" {
  for_each        = local.workloads
  cluster_name    = aws_eks_cluster.main.name
  namespace       = each.value.namespace
  service_account = each.value.service_account
  role_arn        = aws_iam_role.workload[each.key].arn
}

# EFS CSI driver controller needs IAM permissions to provision and mount EFS access points for conclave-harness.
resource "aws_iam_role" "efs_csi" {
  name = "${local.name}-efs-csi"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "pods.eks.amazonaws.com" }, Action = ["sts:AssumeRole", "sts:TagSession"] }]
  })
}

resource "aws_iam_role_policy_attachment" "efs_csi" {
  role       = aws_iam_role.efs_csi.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonEFSCSIDriverPolicy"
}

resource "aws_eks_pod_identity_association" "efs_csi" {
  cluster_name    = aws_eks_cluster.main.name
  namespace       = "kube-system"
  service_account = "efs-csi-controller-sa"
  role_arn        = aws_iam_role.efs_csi.arn
}

# The AWS Load Balancer Controller, for the edge's ALB.
resource "aws_iam_role" "lb_controller" {
  name = "${local.name}-lb-controller"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "pods.eks.amazonaws.com" }, Action = ["sts:AssumeRole", "sts:TagSession"] }]
  })
}

# The controller's own published policy for the pinned release: writes are limited to resources it tagged for this
# cluster (elbv2.k8s.aws/cluster), unlike ELB full access.
data "http" "lb_controller_policy" {
  url = "https://raw.githubusercontent.com/kubernetes-sigs/aws-load-balancer-controller/${var.lb_controller_version}/docs/install/iam_policy.json"
  lifecycle {
    postcondition {
      condition     = self.status_code == 200 && can(jsondecode(self.response_body).Statement)
      error_message = "Couldn't fetch the load balancer controller's IAM policy for ${var.lb_controller_version}."
    }
  }
}

resource "aws_iam_policy" "lb_controller" {
  name   = "${local.name}-lb-controller"
  policy = data.http.lb_controller_policy.response_body
}

resource "aws_iam_role_policy_attachment" "lb_controller" {
  role       = aws_iam_role.lb_controller.name
  policy_arn = aws_iam_policy.lb_controller.arn
}

resource "aws_eks_pod_identity_association" "lb_controller" {
  cluster_name    = aws_eks_cluster.main.name
  namespace       = "kube-system"
  service_account = "aws-load-balancer-controller"
  role_arn        = aws_iam_role.lb_controller.arn
}
