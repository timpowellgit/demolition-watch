locals {
  services = [
    "apikeys.googleapis.com",
    "billingbudgets.googleapis.com",
    "maps-embed-backend.googleapis.com",
    "street-view-image-backend.googleapis.com",
  ]
}

resource "google_project_service" "maps" {
  for_each           = toset(local.services)
  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

# The key is public by design: it ships in the static site. Referrer
# restrictions and the API allow-list are the controls, plus the quota cap set
# in the console (see README).
resource "google_apikeys_key" "maps" {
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

    api_targets {
      service = "street-view-image-backend.googleapis.com"
    }
  }
}

resource "google_billing_budget" "maps" {
  count = var.billing_account == "" ? 0 : 1

  billing_account = var.billing_account
  display_name    = "Demolition Watch maps"

  amount {
    specified_amount {
      currency_code = "USD"
      units         = var.budget_usd
    }
  }

  budget_filter {
    projects = ["projects/${var.project_id}"]
  }

  threshold_rules {
    threshold_percent = 0.5
  }

  threshold_rules {
    threshold_percent = 0.9
  }
}
