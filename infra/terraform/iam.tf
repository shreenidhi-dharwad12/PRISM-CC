# Instance profile for the nodes. On AWS Academy Learner Lab roles cannot be created, so
# the provided LabInstanceProfile is used (create_iam = false). On a normal account this
# least-privilege role is created instead: one S3 bucket, SSM Session Manager, own SSM parameters.
resource "aws_iam_role" "node" {
  count = var.create_iam ? 1 : 0
  name  = "${var.name}-node"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "ec2.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

resource "aws_iam_role_policy_attachment" "ssm_core" {
  count      = var.create_iam ? 1 : 0
  role       = aws_iam_role.node[0].name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_role_policy" "node" {
  count = var.create_iam ? 1 : 0
  name  = "${var.name}-node"
  role  = aws_iam_role.node[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["s3:ListBucket", "s3:GetBucketLocation"], Resource = aws_s3_bucket.lab.arn },
      { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"], Resource = "${aws_s3_bucket.lab.arn}/*" },
      { Effect = "Allow", Action = ["ssm:GetParameter", "ssm:GetParameters"], Resource = "arn:aws:ssm:${var.region}:*:parameter${local.ssm_prefix}/*" },
    ]
  })
}

resource "aws_iam_instance_profile" "node" {
  count = var.create_iam ? 1 : 0
  name  = "${var.name}-node"
  role  = aws_iam_role.node[0].name
}

locals {
  instance_profile = var.create_iam ? aws_iam_instance_profile.node[0].name : var.instance_profile_name
}
