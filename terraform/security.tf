# Executors: no inbound (except kubelet from control plane), outbound only to the egress proxy and image pull endpoints.
# Fargate doesn't enforce NetworkPolicy, so this security group is the wall.
resource "aws_security_group" "executor" {
  name        = "${local.name}-sandbox-executor"
  description = "Sandbox executors: egress proxy only"
  vpc_id      = aws_vpc.main.id
}

resource "aws_security_group" "egress_proxy" {
  name        = "${local.name}-egress-proxy"
  description = "Envoy egress proxy for sandbox executors"
  vpc_id      = aws_vpc.main.id
}

resource "aws_vpc_security_group_egress_rule" "executor_to_proxy" {
  security_group_id            = aws_security_group.executor.id
  referenced_security_group_id = aws_security_group.egress_proxy.id
  ip_protocol                  = "tcp"
  from_port                    = 3128
  to_port                      = 3128
}

resource "aws_vpc_security_group_egress_rule" "executor_to_ecr" {
  security_group_id            = aws_security_group.executor.id
  referenced_security_group_id = aws_security_group.ecr_endpoints.id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

resource "aws_vpc_security_group_egress_rule" "executor_to_layers" {
  security_group_id = aws_security_group.executor.id
  prefix_list_id    = aws_vpc_endpoint.s3_sandbox.prefix_list_id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

# Kubelet traffic (exec, logs) from the control plane reaches Fargate pods through the cluster security group.
resource "aws_vpc_security_group_ingress_rule" "executor_from_cluster" {
  security_group_id            = aws_security_group.executor.id
  referenced_security_group_id = aws_eks_cluster.main.vpc_config[0].cluster_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = 10250
  to_port                      = 10250
}

# Fargate pods with custom security groups must allow TCP 443 to the EKS control plane (H10).
resource "aws_vpc_security_group_egress_rule" "executor_to_cluster_api" {
  security_group_id            = aws_security_group.executor.id
  referenced_security_group_id = aws_eks_cluster.main.vpc_config[0].cluster_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

resource "aws_vpc_security_group_ingress_rule" "cluster_api_from_executor" {
  security_group_id            = aws_eks_cluster.main.vpc_config[0].cluster_security_group_id
  referenced_security_group_id = aws_security_group.executor.id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

resource "aws_vpc_security_group_ingress_rule" "proxy_from_executor" {
  security_group_id            = aws_security_group.egress_proxy.id
  referenced_security_group_id = aws_security_group.executor.id
  ip_protocol                  = "tcp"
  from_port                    = 3128
  to_port                      = 3128
}

# Allow kubelet readiness probes from the EC2 nodes into the branch ENI of conclave-egress-proxy.
resource "aws_vpc_security_group_ingress_rule" "proxy_health_from_nodes" {
  security_group_id            = aws_security_group.egress_proxy.id
  referenced_security_group_id = aws_eks_cluster.main.vpc_config[0].cluster_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = 3128
  to_port                      = 3128
}

resource "aws_vpc_security_group_egress_rule" "proxy_out" {
  security_group_id = aws_security_group.egress_proxy.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_vpc_security_group_egress_rule" "proxy_dns_udp" {
  security_group_id = aws_security_group.egress_proxy.id
  cidr_ipv4         = var.vpc_cidr
  ip_protocol       = "udp"
  from_port         = 53
  to_port           = 53
}

resource "aws_vpc_security_group_egress_rule" "proxy_dns_tcp" {
  security_group_id = aws_security_group.egress_proxy.id
  cidr_ipv4         = var.vpc_cidr
  ip_protocol       = "tcp"
  from_port         = 53
  to_port           = 53
}

# Allow Envoy egress proxy pods to query CoreDNS inside the cluster security group (M30).
resource "aws_vpc_security_group_ingress_rule" "cluster_dns_udp_from_proxy" {
  security_group_id            = aws_eks_cluster.main.vpc_config[0].cluster_security_group_id
  referenced_security_group_id = aws_security_group.egress_proxy.id
  ip_protocol                  = "udp"
  from_port                    = 53
  to_port                      = 53
}

resource "aws_vpc_security_group_ingress_rule" "cluster_dns_tcp_from_proxy" {
  security_group_id            = aws_eks_cluster.main.vpc_config[0].cluster_security_group_id
  referenced_security_group_id = aws_security_group.egress_proxy.id
  ip_protocol                  = "tcp"
  from_port                    = 53
  to_port                      = 53
}

resource "aws_security_group" "rds" {
  name   = "${local.name}-rds"
  vpc_id = aws_vpc.main.id
  ingress {
    from_port   = 5432
    to_port     = 5432
    protocol    = "tcp"
    cidr_blocks = local.private_cidrs # nodes and pods; never the sandbox subnets
  }
}

resource "aws_security_group" "efs" {
  name   = "${local.name}-efs"
  vpc_id = aws_vpc.main.id
  ingress {
    from_port   = 2049
    to_port     = 2049
    protocol    = "tcp"
    cidr_blocks = local.private_cidrs
  }
}
