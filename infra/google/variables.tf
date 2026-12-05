variable "project_id" {
  description = "Existing Google Cloud project dedicated to Demolition Watch maps."
  type        = string
}

variable "allowed_referrers" {
  description = "Browser referrers allowed to use the key. Keep this to the real site origins."
  type        = list(string)
  default = [
    "https://demolitionwatch.ca/*",
    "https://demolition-watch.common-record.workers.dev/*",
  ]
}
