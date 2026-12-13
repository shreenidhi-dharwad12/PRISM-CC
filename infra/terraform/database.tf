resource "aws_db_subnet_group" "db" {
  name       = "${var.name}-db"
  subnet_ids = aws_subnet.db[*].id
}

resource "aws_db_parameter_group" "pg" {
  name   = "${var.name}-pg16"
  family = "postgres16"
  parameter {
    name  = "rds.force_ssl"
    value = "1" # reject unencrypted connections
  }
}

resource "aws_db_instance" "pg" {
  identifier                 = "${var.name}-pg"
  engine                     = "postgres"
  engine_version             = "16"
  instance_class             = var.db_instance_class
  allocated_storage          = 20
  storage_type               = "gp3"
  storage_encrypted          = true
  db_name                    = "prism"
  username                   = "prism"
  password                   = random_password.db.result
  db_subnet_group_name       = aws_db_subnet_group.db.name
  vpc_security_group_ids     = [aws_security_group.db.id]
  parameter_group_name       = aws_db_parameter_group.pg.name
  publicly_accessible        = false
  multi_az                   = false # single-AZ keeps cost low; backups cover recovery
  backup_retention_period    = 7
  auto_minor_version_upgrade = true
  deletion_protection        = false # set true during the demo week
  skip_final_snapshot        = true
}
