# Private subnets for nodes and pods, separate private subnets for Fargate sandbox executors, public subnets only for
# NAT. AWS services are reached through VPC endpoints so traffic stays in the VPC.
locals {
  azs           = slice(data.aws_availability_zones.azs.names, 0, 2)
  private_cidrs = [for i, _ in local.azs : cidrsubnet(var.vpc_cidr, 3, i)]     # 10.0.0.0/19, 10.0.32.0/19
  sandbox_cidrs = [for i, _ in local.azs : cidrsubnet(var.vpc_cidr, 3, i + 4)] # 10.0.128.0/19, 10.0.160.0/19
  public_cidrs  = [for i, _ in local.azs : cidrsubnet(var.vpc_cidr, 8, i + 240)]
  name          = "conclave-${var.env}"
}

resource "aws_vpc" "main" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = local.name }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
}

resource "aws_subnet" "public" {
  count             = length(local.azs)
  vpc_id            = aws_vpc.main.id
  cidr_block        = local.public_cidrs[count.index]
  availability_zone = local.azs[count.index]
  tags              = { Name = "${local.name}-public-${count.index}", "kubernetes.io/role/elb" = "1" }
}

resource "aws_subnet" "private" {
  count             = length(local.azs)
  vpc_id            = aws_vpc.main.id
  cidr_block        = local.private_cidrs[count.index]
  availability_zone = local.azs[count.index]
  tags              = { Name = "${local.name}-private-${count.index}", "kubernetes.io/role/internal-elb" = "1" }
}

resource "aws_subnet" "sandbox" {
  count             = length(local.azs)
  vpc_id            = aws_vpc.main.id
  cidr_block        = local.sandbox_cidrs[count.index]
  availability_zone = local.azs[count.index]
  tags              = { Name = "${local.name}-sandbox-${count.index}" }
}

resource "aws_eip" "nat" {
  domain = "vpc"
}

resource "aws_nat_gateway" "main" {
  allocation_id = aws_eip.nat.id
  subnet_id     = aws_subnet.public[0].id
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }
}

resource "aws_route_table_association" "public" {
  count          = length(local.azs)
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

# Nodes and services may reach the internet through NAT (the egress proxy needs it for allowlisted hosts).
resource "aws_route_table" "private" {
  vpc_id = aws_vpc.main.id
  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.main.id
  }
}

resource "aws_route_table_association" "private" {
  count          = length(local.azs)
  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private.id
}

# Sandbox subnets have no route out of the VPC at all. Their security group also allows nothing but the proxy.
resource "aws_route_table" "sandbox" {
  vpc_id = aws_vpc.main.id
}

resource "aws_route_table_association" "sandbox" {
  count          = length(local.azs)
  subnet_id      = aws_subnet.sandbox[count.index].id
  route_table_id = aws_route_table.sandbox.id
}

resource "aws_security_group" "endpoints" {
  name   = "${local.name}-endpoints"
  vpc_id = aws_vpc.main.id
  ingress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = local.private_cidrs
  }
}

# The two ECR endpoints have their own group. Fargate pulls executor images through the pod's network, so sandboxes must
# reach ECR, but none of the other AWS endpoints: those would carry data out past the egress proxy.
resource "aws_security_group" "ecr_endpoints" {
  name   = "${local.name}-ecr-endpoints"
  vpc_id = aws_vpc.main.id
  ingress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = local.private_cidrs
  }
  ingress {
    from_port       = 443
    to_port         = 443
    protocol        = "tcp"
    security_groups = [aws_security_group.executor.id]
  }
}

resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.main.id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.private.id]
}

# Sandbox subnets get their own S3 endpoint that only serves ECR's image layers: nothing else in S3 is reachable,
# so it can't carry data to someone else's bucket.
resource "aws_vpc_endpoint" "s3_sandbox" {
  vpc_id            = aws_vpc.main.id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.sandbox.id]
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = "*", Action = "s3:GetObject", Resource = "arn:aws:s3:::prod-${var.region}-starport-layer-bucket/*" }]
  })
}

# ECR is reachable from nodes and sandbox subnets for image pulls: full access to this account's registries plus
# read-only pulls from the official AWS EKS add-ons account (602401143452) for VPC CNI, kube-proxy, and CoreDNS (H9).
# Callers must sign in as this account. With someone else's keys, even a refused call leaves its text in their CloudTrail.
resource "aws_vpc_endpoint" "ecr" {
  for_each            = toset(["ecr.api", "ecr.dkr"])
  vpc_id              = aws_vpc.main.id
  service_name        = "com.amazonaws.${var.region}.${each.key}"
  vpc_endpoint_type   = "Interface"
  subnet_ids          = aws_subnet.private[*].id
  security_group_ids  = [aws_security_group.ecr_endpoints.id]
  private_dns_enabled = true
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "AllowOwnAccountEcr"
        Effect    = "Allow"
        Principal = "*"
        Action    = "*"
        Resource  = "*"
        Condition = { StringEquals = {
          "aws:ResourceAccount"  = data.aws_caller_identity.me.account_id
          "aws:PrincipalAccount" = data.aws_caller_identity.me.account_id
        } }
      },
      {
        Sid       = "AllowEksAddonsReadOnlyPull"
        Effect    = "Allow"
        Principal = "*"
        Action    = ["ecr:BatchCheckLayerAvailability", "ecr:GetDownloadUrlForLayer", "ecr:BatchGetImage"]
        Resource  = "arn:aws:ecr:${var.region}:602401143452:repository/*"
        Condition = { StringEquals = {
          "aws:ResourceAccount"  = "602401143452"
          "aws:PrincipalAccount" = data.aws_caller_identity.me.account_id
        } }
      },
      {
        Sid       = "AllowEcrAuthToken"
        Effect    = "Allow"
        Principal = "*"
        Action    = ["ecr:GetAuthorizationToken"]
        Resource  = "*"
        Condition = { StringEquals = { "aws:PrincipalAccount" = data.aws_caller_identity.me.account_id } }
      },
    ]
  })
}

locals {
  interface_endpoints = toset(["sts", "logs", "kms", "secretsmanager", "bedrock-runtime", "eks", "eks-auth", "elasticfilesystem", "email-smtp", "xray"])
}

data "aws_vpc_endpoint_service" "interface" {
  for_each     = local.interface_endpoints
  service_name = "com.amazonaws.${var.region}.${each.key}"
  service_type = "Interface"
}

# Only this account's credentials work through these endpoints, so a pod can't use them with keys it was handed to put
# data in another account. A few services don't take endpoint policies; AWS says which.
resource "aws_vpc_endpoint" "interface" {
  for_each            = local.interface_endpoints
  vpc_id              = aws_vpc.main.id
  service_name        = "com.amazonaws.${var.region}.${each.key}"
  vpc_endpoint_type   = "Interface"
  subnet_ids          = aws_subnet.private[*].id
  security_group_ids  = [aws_security_group.endpoints.id]
  private_dns_enabled = true
  policy = data.aws_vpc_endpoint_service.interface[each.key].vpc_endpoint_policy_supported ? jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "OwnAccountOnly"
      Effect    = "Allow"
      Principal = "*"
      Action    = "*"
      Resource  = "*"
      Condition = { StringEquals = { "aws:PrincipalAccount" = data.aws_caller_identity.me.account_id } }
    }]
  }) : null
}
