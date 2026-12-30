variable "namespace" {
  description = "Target Kubernetes namespace."
  type        = string
  default     = "payments"
}

resource "kubernetes_namespace_v1" "app" {
  metadata {
    name = var.namespace
  }
}
