terraform {
  required_version = ">= 1.6"
  required_providers {
    aws    = { source = "hashicorp/aws", version = "~> 5.70" }
    random = { source = "hashicorp/random", version = "~> 3.6" }
  }
  # Remote state (recommended for a team). Create the bucket once, then uncomment:
  # backend "s3" {
  #   bucket  = "nn-terraform-state-<team>"
  #   key     = "lab/terraform.tfstate"
  #   region  = "us-east-1"
  #   encrypt = true
  # }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { Project = "noisy-neighbour-scheduler", Environment = var.environment, ManagedBy = "terraform" }
  }
}
