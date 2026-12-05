#!/usr/bin/env bash
# One-time Google Cloud setup for the maps key, before Terraform.
#
# Usage: scripts/bootstrap-google.sh <project-id> [billing-account-id]
#
# Creates the project if missing, links billing when given, and enables the
# APIs Terraform needs. Idempotent where gcloud allows it.
set -euo pipefail

project_id="${1:-}"
billing_account="${2:-}"
if [ -z "$project_id" ]; then
  echo "usage: $0 <project-id> [billing-account-id]" >&2
  exit 2
fi
if ! command -v gcloud > /dev/null; then
  echo "gcloud is required: https://cloud.google.com/sdk/docs/install" >&2
  exit 2
fi

if gcloud projects describe "$project_id" > /dev/null 2>&1; then
  echo "project exists: $project_id"
else
  gcloud projects create "$project_id" --name="Demolition Watch"
fi

if [ -n "$billing_account" ]; then
  gcloud beta billing projects link "$project_id" --billing-account="$billing_account"
else
  echo "no billing account given; link one before using the API:"
  echo "  gcloud beta billing projects link $project_id --billing-account=XXXXXX-XXXXXX-XXXXXX"
fi

gcloud services enable \
  apikeys.googleapis.com \
  billingbudgets.googleapis.com \
  maps-embed-backend.googleapis.com \
  street-view-image-backend.googleapis.com \
  --project "$project_id"

echo "ready. next: cd infra/google && terraform init && terraform apply"
