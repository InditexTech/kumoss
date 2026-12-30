variable "location" {
  description = "Azure region."
  type        = string
  default     = "westeurope"
}

variable "environment" {
  description = "Deployment environment."
  type        = string
  default     = "dev"
}
