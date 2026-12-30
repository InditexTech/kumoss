variable "aws_account_id" {
  description = "AWS account ID, set by the engine from the request scope."
  type        = string
}

variable "aws_region" {
  description = "AWS region for resources."
  type        = string
  default     = "eu-west-1"
}

variable "environment" {
  description = "Deployment environment."
  type        = string
  default     = "dev"
}
