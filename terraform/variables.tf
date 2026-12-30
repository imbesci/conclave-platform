variable "region" {
  type    = string
  default = "us-east-1"
}

variable "env" {
  type    = string
  default = "poc"
}

variable "vpc_cidr" {
  type    = string
  default = "10.0.0.0/16"
}

variable "kubernetes_version" {
  type    = string
  default = "1.34"
}

variable "admin_role_arns" {
  description = "IAM roles (or users) given cluster-admin through EKS access entries; nobody else gets in, not even whoever runs Terraform"
  type        = list(string)
  validation {
    condition = length(var.admin_role_arns) > 0 && alltrue([
      for arn in var.admin_role_arns : can(regex("^arn:aws[a-z-]*:iam::[0-9]{12}:(role|user)/.+$", arn))
    ])
    error_message = "Give at least one IAM role ARN like arn:aws:iam::<ACCOUNT_ID>:role/<ROLE>. An sts assumed-role ARN doesn't work here."
  }
}

variable "bedrock_model_arns" {
  description = "ARNs of the Bedrock models and inference profiles the agents and embedder may invoke. A model enabled in Admin, Platform has to be covered here too. For an inference profile, list the profile and its foundation model."
  type        = list(string)
  default = [
    "arn:aws:bedrock:*::foundation-model/anthropic.*",
    "arn:aws:bedrock:*:*:inference-profile/us.anthropic.*",
    "arn:aws:bedrock:*::foundation-model/amazon.titan-embed-text-v2:0",
  ]
}

variable "email_identity_arn" {
  description = "SES identity the actions relay sends from (empty disables SES permissions)"
  type        = string
  default     = ""
}

variable "dns_allowed_domains" {
  description = "Names the VPC may look up besides AWS and the image registries: the identity provider, the model provider, the CRM, chat, mail and push services in use, and every host in the sandbox chart's egress.allowed. \"*.x.com\" covers subdomains, \"x.com\" only itself. Everything else gets no answer"
  type        = list(string)
  default     = []
}

variable "log_retention_days" {
  description = "Days CloudWatch keeps container logs, among them the egress proxy's record of outbound attempts"
  type        = number
  default     = 90
}

variable "disposable" {
  description = "Test environments only: `terraform destroy` also deletes the files, images and databases, with no final snapshot. Apply it before destroying"
  type        = bool
  default     = false
}

variable "eks_public_access_cidrs" {
  description = "Optional CIDR allowlist (e.g. [\"1.2.3.4/32\"]) to enable public EKS API access for test environments; empty keeps the API private-only"
  type        = list(string)
  default     = []
}

variable "rds_deletion_protection" {
  description = "Enable Aurora deletion protection (set false only in disposable test environments)"
  type        = bool
  default     = true
}

variable "rds_min_capacity" {
  description = "Minimum Aurora Serverless v2 ACUs for production clusters (avoids 0.5-ACU cold scale-up stalls; disposable envs stay at 0.5)"
  type        = number
  default     = 2.0
  validation {
    condition     = var.rds_min_capacity >= 0.5 && var.rds_min_capacity <= 128
    error_message = "rds_min_capacity must be between 0.5 and 128 ACU."
  }
}

variable "rds_max_capacity" {
  description = "Maximum Aurora Serverless v2 ACUs per cluster"
  type        = number
  default     = 16.0
  validation {
    condition     = var.rds_max_capacity >= 1 && var.rds_max_capacity <= 128
    error_message = "rds_max_capacity must be between 1 and 128 ACU."
  }
}

variable "audit_object_lock_mode" {
  description = "S3 Object Lock retention mode for the audit bucket: COMPLIANCE (production, undeletable) or GOVERNANCE (disposable test environments)"
  type        = string
  default     = "COMPLIANCE"
}

variable "audit_object_lock_years" {
  description = "S3 Object Lock retention period in years for the audit bucket"
  type        = number
  default     = 7
}

variable "artifact_expiry_days" {
  description = "Delete every file under artifacts/ this many days after it was written, also when a room still uses it; 0 keeps files. Set it only when a retention rule demands it. The deleted file stays recoverable for artifact_history_days more"
  type        = number
  default     = 0
}

variable "artifact_history_days" {
  description = "Days a replaced or deleted file stays recoverable; keep it longer than the 14 days a database can be restored to"
  type        = number
  default     = 30
  validation {
    condition     = var.artifact_history_days >= 1
    error_message = "Use 1 day or more."
  }
}
