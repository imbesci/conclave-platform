terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }
  }
  # State is shared and locked in S3. Its settings are in backend.hcl (see backend.example.hcl); `make tf-init` reads it.
  backend "s3" {}
}

provider "aws" {
  region = var.region
  default_tags { tags = { app = "conclave", env = var.env } }
}

data "aws_caller_identity" "me" {}
data "aws_availability_zones" "azs" { state = "available" }
