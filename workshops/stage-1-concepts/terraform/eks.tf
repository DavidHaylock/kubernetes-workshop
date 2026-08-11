resource "aws_eks_cluster" "demo" {
  name     = "k8s-demo-cluster"
  role_arn = aws_iam_role.eks_cluster.arn

  vpc_config {
    subnet_ids = ["subnet-00000001", "subnet-00000002", "subnet-00000003"]
  }
}

data "aws_eks_cluster_auth" "demo" {
  name = aws_eks_cluster.demo.name
}

resource "time_sleep" "wait_for_cluster_ready" {
  depends_on      = [aws_eks_cluster.demo]
  create_duration = "15s"
}
