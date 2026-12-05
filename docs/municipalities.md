# Candidate municipalities

Toronto is the only city fully wired. Everything below was checked against
public endpoints on 2026-12-05. "Layer found" means a machine-readable ArcGIS
service exists; it does not mean the fields are usable until inspected.

| Municipality | Source found | What it looks like | Status |
|---|---|---|---|
| **Caledon** | [Dev_Apps_New](https://utility.arcgis.com/usrsvcs/servers/9ed3043721984296886c28f5ef4fb164/rest/services/AGOL/Dev_Apps_New/MapServer/0) | Address, ward, website, folder id, and unit counts by type (detached, semi, townhouse, apartment, total) | **Verified usable** |
| **Oakville** | [Planning_and_Development_Applications](https://services5.arcgis.com/QJebCdoMf4PF8fJP/arcgis/rest/services/Planning_and_Development_Applications/FeatureServer) | Feature service, fields not yet inspected | Layer found |
| **Brampton** | [Planning_Land_Use_Development](https://services3.arcgis.com/rl7ACuZkiFsmDA2g/arcgis/rest/services/Planning_Land_Use_Development/FeatureServer/6) | Separate layers per application type (OPA/ZBA, subdivision, consent, development permit). Archived "retired" layers exist alongside | Layer found, needs layer-by-layer mapping |
| **Kingston** | [PlanningApplications_FGDB](https://api.cityofkingston.ca/gis_unfed/rest/services/Planning/PlanningApplications_FGDB/MapServer/0) | Municipal ArcGIS server, fields not yet inspected | Layer found |
| **Mississauga** | [Active Development Applications](https://services6.arcgis.com/hM5ymMLbxIyWTjn2/arcgis/rest/services/Growth_Management_%E2%80%93_Active_Development_Applications/FeatureServer/0) | Application number, ISO submission date, status, address, description, proposed use, residential units, ward, coordinates | **Wired** |
| **Ottawa** | [Open Ottawa](https://open.ottawa.ca/) | ArcGIS Hub with GeoJSON and feature-service endpoints | Unknown whether applications are published |
| **Markham** | MappiT viewer | Dashboard over data that may not be public as a service | Unknown |
| **Vaughan, Richmond Hill, Hamilton, London, Waterloo region** | Not checked | — | Unchecked |

## What an adapter has to provide

Each city needs to answer the same five questions. If it cannot, that city is
not ready.

1. **Applications** — a stable id, an address, a submission date, a status, a
   type and a description, from a public machine-readable source.
2. **Properties** — or enough address data to build them with the existing
   normaliser.
3. **Rental evidence** — either a registry (RentSafeTO has no equivalent
   outside Toronto), a permit feed, or nothing. This changes recall, not the
   evidence-level rules.
4. **Approvals** — an equivalent of the rental demolition register, for
   measuring recall and for Level 3 history.
5. **Terms** — an open licence that permits redistribution with attribution.

## Recommended order

1. **Caledon** — one layer, clean fields, small volume. Proves the adapter
   pattern with the least ambiguity. Includes unit counts Toronto lacks.
2. **Oakville or Kingston** — a second single-layer city, to make sure the
   adapter interface is not accidentally Caledon-shaped.
3. **Brampton** — many layers per application type, so it tests whether the
   adapter can normalise several feeds into one application model.
4. **Mississauga, Ottawa** — larger, and worth doing once the interface is
   stable.

## Honest caveats

- Recall measured against Toronto's 174 approvals does **not** transfer. Each
  city needs its own ground truth, and most will have none, so evidence levels
  will be weaker and must be described as such.
- Without a rental registry, Level 2 will lean on permits and description text,
  which means more false positives in cities with lots of redevelopment.
- The static export currently assumes one city in the title, the sitemap and
  the about page. Multi-city needs a city dimension in the URL and the copy.

## Salvage sources outside Toronto

The brick-salvage tracker reads demolition permits, not planning applications.
Toronto publishes these through CKAN; other cities publish them differently.

| City | Source | Shape | Status |
|---|---|---|---|
| Hamilton | [Building and Demolition Permits 2017 to present](https://services.arcgis.com/rYz782eMbySr2srL/arcgis/rest/services/Building_and_Demolition_Permits_2017_to_Present/FeatureServer/6) | Table: permit number, address, work class, dates, status, description. No coordinates. **Newest row is December 2023.** | Adapter written, disabled until the feed updates |
| Brampton | Building_Permits layer | Fields not yet mapped for demolition work | Candidate |
| **Mississauga** | [Issued Building Permits](https://services6.arcgis.com/hM5ymMLbxIyWTjn2/arcgis/rest/services/Issued_Building_Permits/FeatureServer/0) | `DEMO = 'Y'`, address, description, dates, coordinates, units, ward. Current to October 2026. | **Wired** |
| **Oakville** | [Issued Building Permits](https://services5.arcgis.com/QJebCdoMf4PF8fJP/arcgis/rest/services/Issued_Building_Permits/FeatureServer/0) | `Worktype = 'Demolition'`, structured address, issue date, status, subtype, coordinates. Current. | **Wired** |
| Kingston | Building permits layer exists, but its metadata endpoint returns no fields | Not usable as published | Blocked |

Hamilton's date fields reject server-side comparisons, so the adapter fetches
demolition rows newest-first and stops once a page falls outside the window.
Its records carry no latitude or longitude, so they appear in the list and not
on the map.

The feed itself is the blocker: its newest permit is 2023-12-20, so a rolling
12-month tracker would only ever show nothing. The mapping and tests are kept,
and the refresh call is commented out with that reason, so nobody re-discovers
this the hard way.
