# Google Maps key (Terraform)

Creates the minimum needed for an embedded Street View panel: the two Maps
APIs, an API key locked to our referrers and those APIs only, and a budget
alarm. It does **not** create the project or attach billing — those need your
Google account once.

## Cost, honestly

| SKU | Free allowance | After |
|---|---|---|
| Embed (the iframe we use) | unlimited | free |
| Static Street View (a still image) | 10,000 events/month | $7 per 1,000 |

At this site's volume the bill is $0. The card on file is mandatory because
Google requires a billing account for any Maps project — that is the only
"purchase" involved.

## One-time setup

```bash
gcloud auth login
scripts/bootstrap-google.sh demolition-watch-maps <BILLING-ACCOUNT-ID>
cd infra/google
cp terraform.tfvars.example terraform.tfvars   # set project_id and billing_account
terraform init
terraform apply
terraform output -raw maps_key                 # never commit this
```

If you prefer the console, create the project and link billing there, then run
only the Terraform steps.

## Set a hard quota cap

Terraform restricts the key; it does not cap spend. In the Cloud console:

**Google Maps Platform → Quotas → Static Street View → set a daily cap** (500
is generous for this site). Also cap Embed if you want a hard stop, even though
it is free.

## Using the key

The key is public by design — it ships in static HTML. Two things protect it:

- `allowed_referrers` in `terraform.tfvars`, limited to the real origins.
- the API allow-list: only Embed and Static Street View can use it.

The exporter reads `DW_GOOGLE_MAPS_KEY`. When it is set, the salvage page
renders the Street View panel; when it is absent, it falls back to the plain
link. Keep the localhost referrer only while developing.

## Rotating

```bash
terraform apply -replace=google_apikeys_key.maps
```

Then update `DW_GOOGLE_MAPS_KEY` wherever the site is built.

## Deliberately not here

- No service account or JSON key: nothing server-side calls Google.
- No project creation in Terraform: a personal account may create projects
  under "No organization", and that is better done once by hand or by the
  bootstrap script than modelled as state.
- No IAM grants beyond the APIs above.
