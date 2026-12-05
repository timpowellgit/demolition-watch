# Google Maps Embed setup

Terraform creates a browser key restricted to the project's public origins and
the [Maps Embed API](https://developers.google.com/maps/documentation/embed/usage-and-billing).
Embed, including its interactive Street View mode, has unlimited requests at
no charge. Google requires an active Cloud Billing account linked to the
project. The project enables Embed and the API Keys service.

## One-time setup

Use the personal Google account for both CLI and Terraform authentication. If
the project exists and already has billing, skip the bootstrap command. Use a
separate gcloud configuration directory if the normal CLI identity belongs to
an employer.

```bash
gcloud auth login
gcloud auth application-default login
scripts/bootstrap-google.sh demolition-watch-maps <BILLING-ACCOUNT-ID>
cd infra/google
cp terraform.tfvars.example terraform.tfvars
# Set the project ID and production referrers.
terraform init
terraform apply
terraform output -raw maps_key | gh secret set DW_GOOGLE_MAPS_KEY --env free-production --repo timpowellgit/demolition-watch
```

Keep the configuration copy in the personal 1Password deployment vault and
Terraform state private. State contains the key string.

## Using the key

The key ships in static HTML. The API restriction permits only Maps Embed.
Limit `allowed_referrers` to the production site, with localhost enabled only
while developing. Add `https://demolitionwatch.ca/*` after the domain is
registered and before switching the public site's origin.

The exporter reads `DW_GOOGLE_MAPS_KEY`. When it is set, Street View opens an
on-demand panel. Without it, the same button opens Google Maps. After a new
publication, open one mapped permit and verify that the panorama loads and
the external Google Maps link still works. For rotation, run
`terraform apply -replace=google_apikeys_key.maps`, update both configuration
copies, and publish again.
