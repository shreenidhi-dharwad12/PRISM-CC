output "region" { value = var.region }
output "dashboard_ip" {
  description = "Point your DNS name (e.g. prism.example.org) at this Elastic IP"
  value       = aws_eip.control.public_ip
}
output "control_instance_id" { value = aws_instance.control.id }
output "agent_instance_ids" { value = { for k, v in aws_instance.agent : k => v.id } }
output "db_endpoint" { value = aws_db_instance.pg.address }
output "bucket_name" { value = aws_s3_bucket.lab.bucket }
output "ssm_prefix" { value = local.ssm_prefix }
output "connect" {
  value = "aws ssm start-session --target ${aws_instance.control.id} --region ${var.region}"
}
