variable "region" {
  description = "AWS region (AWS Academy Learner Lab allows us-east-1 and us-west-2)"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  type    = string
  default = "lab"
}

variable "name" {
  description = "Prefix for resource names and the S3 bucket (lowercase, unique per team)"
  type        = string
  default     = "prism-lab"
}

variable "vpc_cidr" {
  type    = string
  default = "10.0.0.0/16"
}

variable "admin_cidrs" {
  description = "CIDRs allowed to reach the dashboard on 80/443 (default: everyone; narrow it for demos)"
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

# Fixed-performance instance types only: burstable T instances throttle CPU when credits run
# out, which would be measured as 'interference' and corrupt the labels.
variable "instance_types" {
  type = map(string)
  default = {
    control = "m5.large"
    loadgen = "c5.large"
    exp-1   = "m5.large"
    exp-2   = "c5.large"
  }
}

variable "k3s_version" {
  type    = string
  default = "v1.31.4+k3s1"
}

variable "db_instance_class" {
  description = "RDS class; a burstable class is fine for the database (it does not affect measurements)"
  type        = string
  default     = "db.t4g.micro"
}

variable "create_iam" {
  description = "false on AWS Academy Learner Lab (IAM roles cannot be created there: use LabInstanceProfile)"
  type        = bool
  default     = false
}

variable "instance_profile_name" {
  description = "Existing instance profile used when create_iam = false"
  type        = string
  default     = "LabInstanceProfile"
}

variable "budget_limit_usd" {
  type    = number
  default = 100
}

variable "budget_email" {
  description = "Where AWS Budgets sends the 50% / 80% alerts"
  type        = string
}

variable "admin_email" {
  type    = string
  default = "admin@example.org"
}
