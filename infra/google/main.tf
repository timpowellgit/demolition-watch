locals {
  services = [
    "apikeys.googleapis.com",
    "maps-embed-backend.googleapis.com",
  ]
}

resource "google_project_service" "maps" {
  for_each           = toset(local.services)
  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

# The key ships in the static site. Referrer and API restrictions limit it to
# the site's origins and the free Embed API.
resource "google_apikeys_key" "maps" {
  provider     = google.key_management
  project      = var.project_id
  name         = "demolition-watch-maps"
  display_name = "Demolition Watch maps"

  depends_on = [google_project_service.maps]

  restrictions {
    browser_key_restrictions {
      allowed_referrers = var.allowed_referrers
    }

    api_targets {
      service = "maps-embed-backend.googleapis.com"
    }
  }
}
