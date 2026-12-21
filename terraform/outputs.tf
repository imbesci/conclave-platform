# Everything the cluster install (cluster/values/*.yaml) needs.
output "cluster_name" { value = aws_eks_cluster.main.name }
output "vpc_id" { value = aws_vpc.main.id }
output "ecr_registry" { value = "${data.aws_caller_identity.me.account_id}.dkr.ecr.${var.region}.amazonaws.com" }
output "ecr_repositories" { value = { for k, r in aws_ecr_repository.conclave : k => r.repository_url } }
output "app_db_endpoint" { value = aws_rds_cluster.db["app"].endpoint }
output "stores_db_endpoint" { value = aws_rds_cluster.db["stores"].endpoint }
output "temporal_db_endpoint" { value = aws_rds_cluster.db["temporal"].endpoint }
output "db_admin_secrets" { value = { for k, c in aws_rds_cluster.db : k => c.master_user_secret[0].secret_arn } }
output "artifact_bucket" { value = aws_s3_bucket.artifacts.bucket }
output "audit_bucket" { value = aws_s3_bucket.audit.bucket }
output "broker_kms_key_id" { value = aws_kms_key.broker.key_id }
output "data_kms_key_id" { value = aws_kms_key.data.key_id }
output "harness_efs_id" { value = aws_efs_file_system.harness.id }
output "executor_security_group" { value = aws_security_group.executor.id }
output "egress_proxy_security_group" { value = aws_security_group.egress_proxy.id }
output "sandbox_subnet_cidrs" { value = aws_subnet.sandbox[*].cidr_block }
