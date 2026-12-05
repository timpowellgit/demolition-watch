output "project_id" {
  value = var.project_id
}

output "maps_key" {
  value       = google_apikeys_key.maps.key_string
  description = "Set as DW_GOOGLE_MAPS_KEY for the exporter. Never commit it."
  sensitive   = true
}

output "key_resource" {
  value = google_apikeys_key.maps.id
}
