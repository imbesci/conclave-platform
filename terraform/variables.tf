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
  description = "IAM roles given cluster-admin through EKS access entries"
  type        = list(string)
  default     = []
}

variable "bedrock_model_arns" {
  description = "Bedrock models and inference profiles the agents and embedder may invoke"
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

variable "lb_controller_version" {
  description = "AWS Load Balancer Controller release whose published IAM policy is used; keep in step with the Helm chart"
  type        = string
  default     = "v2.13.0"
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
  description = "Delete every file under artifacts/ this many days after it was written, also when a room still uses it; 0 keeps files. Set it only when a retention rule demands it"
  type        = number
  default     = 0
}
