# sg-cluster: every node; members may talk to each other freely (k3s API 6443, kubelet 10250,
# flannel VXLAN 8472/udp, node-exporter 9100). Nothing is open to the internet here.
resource "aws_security_group" "cluster" {
  name        = "${var.name}-cluster"
  description = "k3s nodes"
  vpc_id      = aws_vpc.main.id
  ingress {
    description = "all traffic between cluster members"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    self        = true
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# sg-web: control node only - HTTP (redirected) and HTTPS for the dashboard and API.
# No port 22 anywhere: administration goes through SSM Session Manager.
resource "aws_security_group" "web" {
  name        = "${var.name}-web"
  description = "dashboard ingress on the control node"
  vpc_id      = aws_vpc.main.id
  ingress {
    description = "HTTP (ACME challenge and redirect)"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = var.admin_cidrs
  }
  ingress {
    description = "HTTPS"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = var.admin_cidrs
  }
}

# sg-db: PostgreSQL only from the cluster nodes
resource "aws_security_group" "db" {
  name        = "${var.name}-db"
  description = "RDS PostgreSQL"
  vpc_id      = aws_vpc.main.id
  ingress {
    description     = "PostgreSQL from cluster"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.cluster.id]
  }
}
