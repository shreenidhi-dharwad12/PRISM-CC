data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"] # Canonical
  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
}

locals {
  roles = {
    control = "control"
    loadgen = "loadgen"
    exp-1   = "experiment"
    exp-2   = "experiment"
  }
}

resource "aws_instance" "control" {
  ami                    = data.aws_ami.ubuntu.id
  instance_type          = var.instance_types["control"]
  subnet_id              = aws_subnet.public.id
  vpc_security_group_ids = [aws_security_group.cluster.id, aws_security_group.web.id]
  iam_instance_profile   = local.instance_profile
  user_data = templatefile("${path.module}/templates/k3s-server.sh.tpl", {
    k3s_version   = var.k3s_version, token = random_password.k3s_token.result, node_name = "control",
    instance_type = var.instance_types["control"]
  })
  metadata_options {
    http_tokens = "required" # IMDSv2 only
  }
  root_block_device {
    volume_size = 40
    volume_type = "gp3"
    encrypted   = true
  }
  tags = { Name = "${var.name}-control", "prism.lab/role" = "control" }
}

resource "aws_instance" "agent" {
  for_each               = { for k, v in local.roles : k => v if k != "control" }
  ami                    = data.aws_ami.ubuntu.id
  instance_type          = var.instance_types[each.key]
  subnet_id              = aws_subnet.public.id
  vpc_security_group_ids = [aws_security_group.cluster.id]
  iam_instance_profile   = local.instance_profile
  user_data = templatefile("${path.module}/templates/k3s-agent.sh.tpl", {
    k3s_version = var.k3s_version, token = random_password.k3s_token.result, server_ip = aws_instance.control.private_ip,
    node_name   = each.key, role = each.value, instance_type = var.instance_types[each.key]
  })
  metadata_options {
    http_tokens = "required"
  }
  root_block_device {
    volume_size = 30
    volume_type = "gp3"
    encrypted   = true
  }
  tags = { Name = "${var.name}-${each.key}", "prism.lab/role" = each.value }
}

resource "aws_eip" "control" {
  instance = aws_instance.control.id
  domain   = "vpc"
  tags     = { Name = "${var.name}-control" }
}
