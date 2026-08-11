output "cluster_name" {
  value       = aws_eks_cluster.demo.name
  description = "The name of the demo EKS cluster"
}

output "ecr_repository_name" {
  value       = aws_ecr_repository.api.name
  description = "The name of the api ECR repository"
}
