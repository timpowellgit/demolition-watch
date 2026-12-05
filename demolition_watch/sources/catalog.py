"""Verified public datasets. Endpoint details live in docs/data-sources.md.

Do not add a source here unless it is publicly accessible, needs no
authentication, and is permitted by its robots.txt or licence.
"""

from __future__ import annotations

from dataclasses import dataclass

LICENCE = "Open Government Licence – Toronto"


@dataclass(frozen=True)
class Dataset:
    key: str
    title: str
    url: str
    licence: str = LICENCE
    note: str = ""


AIC_LAYER = (
    "https://services3.arcgis.com/b9WvedVPoizGfvfD/ArcGIS/rest/services/"
    "COTGEO_IBMS_AIC_POINT/FeatureServer/0/query"
)

AIC_FIELDS = (
    "FOLDERRSN",
    "PROPERTYRSN",
    "FULL_ADDRESS",
    "FOLDERTYPE_DESC",
    "STATUS_DESC",
    "SUBMIT_DATE",
    "FOLDERDESCRIPTION",
    "AIC_URL",
    "APPLICATION_TYPE",
    "APPLICATION_NUMBER",
    "WARD_NAME",
    "LATITUDE",
    "LONGITUDE",
    "LAST_MODIFIED_DATE",
)

# CKAN datastore resource ids, verified 2026-12-04.
CKAN_RESOURCES = {
    "development_applications": "8907d8ed-c515-4ce9-b674-9f8c6eefcf0d",
    "rentsafe_buildings": "3ad76a8c-0518-4df2-b94e-8c747d62f8c1",
    "rental_demolition_approvals": "3ad8e86d-f166-4279-85e8-69b752248c16",
    "subsidized_housing": "449a5cf0-af7d-43cc-bff9-4330008f1bd4",
}

# Building permits: two datasets, filtered to residential multi-unit types.
PERMIT_RESOURCES = {
    "active": "6d0229af-bc54-46de-9c2b-26759b01dd05",
    "cleared": "a96c0ba4-3026-402b-b09d-5b1268b8f810",
}
PERMIT_STRUCTURE_TYPES = ("Apartment Building", "Multiple Unit Building")
PERMIT_FIELDS = (
    "STREET_NUM",
    "STREET_NAME",
    "STREET_TYPE",
    "STREET_DIRECTION",
    "APPLICATION_DATE",
    "ISSUED_DATE",
    "DWELLING_UNITS_LOST",
    "DWELLING_UNITS_CREATED",
    "CURRENT_USE",
    "STRUCTURE_TYPE",
    "DESCRIPTION",
    "WORK",
    "STATUS",
)

# CKAN package slugs, used only to ask the City when a dataset last changed.
PACKAGE_SLUGS = {
    "development_applications": "development-applications",
    "rentsafe_buildings": "apartment-building-registration",
    "rental_demolition_approvals": "demolition-and-replacement-of-rental-housing-units",
    "subsidized_housing": "subsidized-housing-listings",
}
PERMIT_PACKAGES = ("building-permits-active-permits", "building-permits-cleared-permits")

DATASETS = {
    "aic_applications": Dataset(
        key="aic_applications",
        title="Application Information Centre (live layer)",
        url=AIC_LAYER,
        note="One row per property per application folder. Same-day freshness.",
    ),
    "development_applications": Dataset(
        key="development_applications",
        title="Development Applications",
        url="https://open.toronto.ca/dataset/development-applications/",
        note="Historical backfill from 2008. About four weeks behind the live layer.",
    ),
    "rentsafe_buildings": Dataset(
        key="rentsafe_buildings",
        title="Apartment Building Registration (RentSafeTO)",
        url="https://open.toronto.ca/dataset/apartment-building-registration/",
        note="Registered rental buildings, 3+ storeys and 10+ units.",
    ),
    "multi_unit_permits": Dataset(
        key="multi_unit_permits",
        title="Building Permits (active and cleared)",
        url="https://open.toronto.ca/dataset/building-permits-active-permits/",
        note="Filtered to Apartment Building and Multiple Unit Building.",
    ),
    "rental_demolition_approvals": Dataset(
        key="rental_demolition_approvals",
        title="Demolition and Replacement of Rental Housing Units",
        url="https://open.toronto.ca/dataset/demolition-and-replacement-of-rental-housing-units/",
        note="Approved projects only. Historical backbone for Level 3.",
    ),
    "subsidized_housing": Dataset(
        key="subsidized_housing",
        title="Subsidized Housing Listings",
        url="https://open.toronto.ca/dataset/subsidized-housing-listings/",
        note="Supplementary tenure signal for social and affordable housing.",
    ),
}

DATASET_ORDER = (
    "aic_applications",
    "development_applications",
    "rentsafe_buildings",
    "multi_unit_permits",
    "rental_demolition_approvals",
    "subsidized_housing",
)
