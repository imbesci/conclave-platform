# Names the VPC's own DNS resolver will look up. Every subnet can reach that resolver, whatever its routes and security
# groups say, so without this list sandbox code could send data out inside a lookup (<data>.attacker.example).
locals {
  dns_allowed_domains = distinct(concat([
    # AWS services, and the VPC's own names
    "amazonaws.com", "*.amazonaws.com", "*.api.aws", "*.ec2.internal", "*.compute.internal",
    # Registries the cluster's images come from
    "docker.io", "*.docker.io", "*.docker.com", "*.r2.cloudflarestorage.com", "public.ecr.aws", "*.cloudfront.net",
    "registry.k8s.io", "*.pkg.dev",
  ], var.dns_allowed_domains))
}

resource "aws_route53_resolver_firewall_domain_list" "allowed" {
  name    = "${local.name}-allowed"
  domains = local.dns_allowed_domains
}

resource "aws_route53_resolver_firewall_domain_list" "all" {
  name    = "${local.name}-all"
  domains = ["*"]
}

resource "aws_route53_resolver_firewall_rule_group" "main" {
  name = local.name
}

resource "aws_route53_resolver_firewall_rule" "allow" {
  name                               = "allow-listed"
  action                             = "ALLOW"
  priority                           = 100
  firewall_domain_list_id            = aws_route53_resolver_firewall_domain_list.allowed.id
  firewall_rule_group_id             = aws_route53_resolver_firewall_rule_group.main.id
  firewall_domain_redirection_action = "TRUST_REDIRECTION_DOMAIN" # a listed name may point to its owner's CDN
}

resource "aws_route53_resolver_firewall_rule" "block" {
  name                    = "block-everything-else"
  action                  = "BLOCK"
  block_response          = "NXDOMAIN"
  priority                = 200
  firewall_domain_list_id = aws_route53_resolver_firewall_domain_list.all.id
  firewall_rule_group_id  = aws_route53_resolver_firewall_rule_group.main.id
}

resource "aws_route53_resolver_firewall_rule_group_association" "main" {
  name                   = local.name
  firewall_rule_group_id = aws_route53_resolver_firewall_rule_group.main.id
  vpc_id                 = aws_vpc.main.id
  priority               = 101
  # The allow rule must exist before the block applies to the VPC.
  depends_on = [aws_route53_resolver_firewall_rule.allow, aws_route53_resolver_firewall_rule.block]
}

resource "aws_route53_resolver_firewall_config" "main" {
  resource_id        = aws_vpc.main.id
  firewall_fail_open = "DISABLED"
}
