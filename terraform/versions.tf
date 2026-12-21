terraform {
  required_version = ">= 1.6"
  required_providers {
    aws  = { source = "hashicorp/aws", version = "~> 6.0" }
    http = { source = "hashicorp/http", version = "~> 3.4" }
  }
  # Configure a remote backend per environment, e.g.:
  # backend "s3" { bucket = "acme-tfstate", key = "conclave/prod.tfstate", region = "us-east-1", use_lockfile = true }
}

provider "aws" {
  region = var.region
  default_tags { tags = { app = "conclave", env = var.env } }
}

data "aws_caller_identity" "me" {}
data "aws_availability_zones" "azs" { state = "available" }
