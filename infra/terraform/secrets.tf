# Generated secrets, stored as SSM SecureString parameters (never in the repository).
resource "random_password" "db" {
  length  = 32
  special = false
}
resource "random_password" "jwt" {
  length  = 64
  special = false
}
resource "random_password" "admin" {
  length  = 20
  special = false
}
resource "random_password" "k3s_token" {
  length  = 48
  special = false
}

locals {
  ssm_prefix = "/${var.name}"
  params = {
    db_password    = random_password.db.result
    jwt_secret     = random_password.jwt.result
    admin_password = random_password.admin.result
    admin_email    = var.admin_email
    k3s_token      = random_password.k3s_token.result
  }
}

resource "aws_ssm_parameter" "p" {
  for_each = local.params
  name     = "${local.ssm_prefix}/${each.key}"
  type     = "SecureString"
  value    = each.value
}
