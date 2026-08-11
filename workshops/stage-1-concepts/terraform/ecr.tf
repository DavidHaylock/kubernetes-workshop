resource "aws_ecr_repository" "api" {
  name = "api"
  force_delete = true
}
