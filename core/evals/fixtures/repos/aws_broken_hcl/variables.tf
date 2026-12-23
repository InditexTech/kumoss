variable "aws_account_id" {
  description = "AWS account ID, set by the engine from the request scope."
  type        = string
}

variable "environment" {
  description = "Deployment environment."
  type        = string
  default     = "dev"
}
