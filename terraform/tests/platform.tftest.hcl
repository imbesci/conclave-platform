# Checks on what Terraform would build, with AWS faked: `terraform test` needs no account and changes nothing.
mock_provider "aws" {
  mock_data "aws_caller_identity" { defaults = { account_id = "111122223333" } }
  mock_data "aws_availability_zones" { defaults = { names = ["us-east-1a", "us-east-1b"] } }
  mock_data "aws_vpc_endpoint_service" { defaults = { vpc_endpoint_policy_supported = true } }
  mock_resource "aws_iam_role" { defaults = { arn = "arn:aws:iam::111122223333:role/mock" } }
  mock_resource "aws_iam_policy" { defaults = { arn = "arn:aws:iam::111122223333:policy/mock" } }
  mock_resource "aws_kms_key" { defaults = { arn = "arn:aws:kms:us-east-1:111122223333:key/mock" } }
  mock_resource "aws_s3_bucket" { defaults = { arn = "arn:aws:s3:::mock" } }
  mock_resource "aws_launch_template" { defaults = { id = "lt-0123456789abcdef0", latest_version = 1 } }
  mock_resource "aws_rds_cluster" { defaults = { master_user_secret = [{ secret_arn = "arn:aws:secretsmanager:us-east-1:111122223333:secret:mock", kms_key_id = "mock", secret_status = "active" }] } }
  mock_resource "aws_eks_cluster" { defaults = { vpc_config = { cluster_security_group_id = "sg-cluster" } } }
}

variables {
  admin_role_arns = ["arn:aws:iam::111122223333:role/admin"]
}

run "sandboxes_reach_only_the_proxy_and_image_pulls" {
  command = apply
  assert {
    condition     = aws_vpc_security_group_egress_rule.executor_to_ecr.referenced_security_group_id == aws_security_group.ecr_endpoints.id
    error_message = "The sandbox's way to image pulls must lead to the ECR endpoints only."
  }
  assert {
    condition     = alltrue([for rule in aws_security_group.endpoints.ingress : length(coalesce(rule.security_groups, [])) == 0 && toset(rule.cidr_blocks) == toset(local.private_cidrs)])
    error_message = "The other AWS endpoints must admit nodes and pods only, never sandboxes."
  }
  assert {
    condition     = alltrue([for e in aws_vpc_endpoint.interface : e.security_group_ids == toset([aws_security_group.endpoints.id])])
    error_message = "Only ECR may share the group sandboxes can reach."
  }
}

run "endpoints_refuse_other_accounts" {
  command = apply
  assert {
    condition = alltrue(flatten([
      for e in concat(values(aws_vpc_endpoint.interface), values(aws_vpc_endpoint.ecr)) : [
        for s in jsondecode(e.policy).Statement : s.Condition.StringEquals["aws:PrincipalAccount"] == "111122223333"
      ]
    ]))
    error_message = "Every endpoint must refuse credentials from another account."
  }
}

run "lookups_outside_the_list_get_no_answer" {
  command = apply
  variables { dns_allowed_domains = ["login.example.com"] }
  assert {
    condition     = contains(aws_route53_resolver_firewall_domain_list.allowed.domains, "login.example.com") && !contains(aws_route53_resolver_firewall_domain_list.allowed.domains, "*")
    error_message = "The allowed names are the base list plus dns_allowed_domains."
  }
  assert {
    condition = (
      aws_route53_resolver_firewall_rule.block.action == "BLOCK"
      && aws_route53_resolver_firewall_domain_list.all.domains == toset(["*"])
      && aws_route53_resolver_firewall_rule.allow.priority < aws_route53_resolver_firewall_rule.block.priority
      && aws_route53_resolver_firewall_config.main.firewall_fail_open == "DISABLED"
    )
    error_message = "Everything not listed must be blocked, also when the firewall has trouble."
  }
}

run "production_keeps_its_data" {
  command = apply
  assert {
    condition     = alltrue([for c in aws_rds_cluster.db : !c.skip_final_snapshot && c.final_snapshot_identifier != null && c.db_cluster_parameter_group_name == aws_rds_cluster_parameter_group.db.name])
    error_message = "Databases keep a last snapshot and use the settings that demand TLS."
  }
  assert {
    condition     = !aws_s3_bucket.artifacts.force_destroy && !aws_s3_bucket.audit.force_destroy
    error_message = "Buckets with files must not be deletable by default."
  }
  assert {
    condition     = aws_s3_bucket_versioning.artifacts.versioning_configuration[0].status == "Enabled" && aws_efs_backup_policy.harness.backup_policy[0].status == "ENABLED"
    error_message = "Files need a second copy."
  }
  assert {
    condition     = alltrue([for r in aws_ecr_repository.conclave : r.image_tag_mutability == "IMMUTABLE" && !r.force_delete])
    error_message = "An image tag must name one build."
  }
}

run "disposable_can_be_destroyed" {
  command = apply
  variables {
    disposable             = true
    audit_object_lock_mode = "GOVERNANCE"
  }
  assert {
    condition     = alltrue([for c in aws_rds_cluster.db : c.skip_final_snapshot]) && aws_s3_bucket.artifacts.force_destroy && aws_s3_bucket.audit.force_destroy && alltrue([for r in aws_ecr_repository.conclave : r.force_delete])
    error_message = "A disposable environment must come down in one step."
  }
}

run "disposable_never_empties_a_compliance_audit_bucket" {
  command = apply
  variables { disposable = true }
  assert {
    condition     = !aws_s3_bucket.audit.force_destroy
    error_message = "A COMPLIANCE audit bucket is never emptied."
  }
}

run "an_admin_role_is_needed" {
  command = plan
  variables { admin_role_arns = [] }
  expect_failures = [var.admin_role_arns]
}

run "a_session_arn_is_not_an_admin_role" {
  command = plan
  variables { admin_role_arns = ["arn:aws:sts::111122223333:assumed-role/admin/me"] }
  expect_failures = [var.admin_role_arns]
}
