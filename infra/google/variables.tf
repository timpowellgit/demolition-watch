variable "project_id" {
  description = "Existing Google Cloud project dedicated to Demolition Watch maps."
  type        = string
}

variable "billing_account" {
  description = "Billing account id (XXXXXX-XXXXXX-XXXXXX). Leave empty to skip the budget alarm."
  type        = string
  default     = ""
}

variable "budget_usd" {
  description = "Monthly budget alarm in USD. The free tier should keep spend at zero."
  type        = number
  default     = 5
}

variable "allowed_referrers" {
  description = "Browser referrers allowed to use the key. Keep this to the real site origins."
  type        = list(string)
  default = [
    "https://demolition-watch.common-record.workers.dev/*",
    "http://localhost:8000/*",
  ]
}
