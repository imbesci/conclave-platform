# Container logs go to CloudWatch: service logs, sign-in failures, and the egress proxy's record of every outbound
# attempt. Without this they live only on the node and go when it is replaced.
resource "aws_cloudwatch_log_group" "containers" {
  for_each          = toset(["application", "dataplane", "host", "performance"])
  name              = "/aws/containerinsights/${local.name}/${each.key}"
  retention_in_days = var.log_retention_days
}

resource "aws_iam_role" "logs" {
  name = "${local.name}-logs"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "pods.eks.amazonaws.com" }, Action = ["sts:AssumeRole", "sts:TagSession"] }]
  })
}

resource "aws_iam_role_policy_attachment" "logs" {
  role       = aws_iam_role.logs.name
  policy_arn = "arn:aws:iam::aws:policy/CloudWatchAgentServerPolicy"
}

resource "aws_eks_pod_identity_association" "logs" {
  cluster_name    = aws_eks_cluster.main.name
  namespace       = "amazon-cloudwatch"
  service_account = "cloudwatch-agent"
  role_arn        = aws_iam_role.logs.arn
}

resource "aws_eks_addon" "logs" {
  cluster_name = aws_eks_cluster.main.name
  addon_name   = "amazon-cloudwatch-observability"
  # Logs and node metrics only. Left on, the add-on would also change every pod to add its own tracing.
  configuration_values = jsonencode({
    containerLogs = { enabled = true }
    manager       = { applicationSignals = { autoMonitor = { monitorAllServices = false } } }
  })
  depends_on = [
    aws_eks_addon.addons, aws_eks_pod_identity_association.logs, aws_iam_role_policy_attachment.logs,
    aws_cloudwatch_log_group.containers,
  ]
}
