terraform {
  required_version = ">= 1.6"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
}

provider "google" {
  project = var.project_id
}

provider "google" {
  alias                 = "key_management"
  project               = var.project_id
  billing_project       = var.project_id
  user_project_override = true
}
