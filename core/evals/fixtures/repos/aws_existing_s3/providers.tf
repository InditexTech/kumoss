terraform {
  required_version = ">= 1.5.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
  # Intentional dummy credentials for offline evaluation fixtures; skip_* flags
  # disable all AWS API calls and real credentials are never used here.
  # nosemgrep: terraform.aws.security.aws-provider-static-credentials.aws-provider-static-credentials
  access_key = "mock-access-key"
  # nosemgrep: terraform.aws.security.aws-provider-static-credentials.aws-provider-static-credentials
  secret_key                  = "mock-secret-key"
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_requesting_account_id  = true
}
