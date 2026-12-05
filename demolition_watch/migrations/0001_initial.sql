-- Milestone 1: ingestion, raw provenance and the core entities.

create table if not exists schema_migration (
    version     integer primary key,
    name        text not null,
    applied_at  timestamptz not null default now()
);

-- One row per attempt to fetch and load a source.
create table if not exists ingestion_run (
    id            bigserial primary key,
    source        text not null,
    started_at    timestamptz not null default now(),
    finished_at   timestamptz,
    status        text not null default 'running'
                  check (status in ('running', 'succeeded', 'failed', 'skipped')),
    source_url    text,
    snapshot_id   bigint,
    rows_read     integer,
    rows_written  integer,
    detail        text
);
create index if not exists ingestion_run_source_idx
    on ingestion_run (source, started_at desc);

-- Row-level failures. Ingestion continues; these are surfaced, not swallowed.
create table if not exists ingestion_error (
    id             bigserial primary key,
    run_id         bigint not null references ingestion_run (id) on delete cascade,
    row_reference  text,
    detail         text not null,
    created_at     timestamptz not null default now()
);

-- Immutable record of each downloaded file, with its checksum.
create table if not exists source_snapshot (
    id            bigserial primary key,
    source        text not null,
    retrieved_at  timestamptz not null default now(),
    url           text not null,
    sha256        text not null,
    byte_size     bigint not null,
    row_count     integer,
    path          text not null,
    unique (source, sha256)
);

-- A property is an address (or address range) as it appears in municipal data.
create table if not exists property (
    id               bigserial primary key,
    canonical_key    text not null unique,   -- '75|MUTUAL'
    street_number    integer not null,
    street_name      text not null,
    display_address  text not null,
    latitude         numeric(9, 6),
    longitude        numeric(9, 6),
    ward_name        text,
    first_seen_at    timestamptz not null default now(),
    updated_at       timestamptz not null default now()
);
create index if not exists property_street_name_idx
    on property (street_name, street_number);

-- Every address spelling that resolves to a property. Ranges expand here.
create table if not exists property_address (
    property_id  bigint not null references property (id) on delete cascade,
    address_key  text not null unique,
    street_number integer not null,
    street_name  text not null,
    primary key (property_id, address_key)
);
create index if not exists property_address_street_idx
    on property_address (street_name, street_number);

create table if not exists application (
    id                    bigserial primary key,
    application_number    text not null unique,   -- normalised, no spaces
    folder_rsn            bigint,
    application_type      text,
    folder_type           text,
    status                text,
    status_source         text,
    submitted_at          date,
    description           text,
    ward_number           integer,
    ward_name             text,
    aic_url               text,
    parent_folder_number  text,
    source                text not null,          -- 'aic' | 'csv' | 'aic+csv'
    source_first_seen_at  timestamptz not null default now(),
    last_seen_at          timestamptz not null default now(),
    updated_at            timestamptz not null default now()
);
create index if not exists application_submitted_idx
    on application (submitted_at desc);
create index if not exists application_folder_rsn_idx
    on application (folder_rsn);
create index if not exists application_type_idx
    on application (application_type);

-- Polymorphic link between an entity and the properties it covers.
-- entity_type is constrained by convention in the ingest code:
--   'application' | 'rental_building' | 'permit' | 'demolition_approval'
create table if not exists property_link (
    entity_type  text not null,
    entity_id    bigint not null,
    property_id  bigint not null references property (id) on delete cascade,
    is_primary   boolean not null default false,
    source       text,
    primary key (entity_type, entity_id, property_id)
);
create index if not exists property_link_property_idx
    on property_link (property_id, entity_type);

-- RentSafeTO apartment building registration and the subsidized housing list.
create table if not exists rental_building (
    id             bigserial primary key,
    source         text not null,        -- 'rentsafe' | 'subsidized'
    external_id    text not null,
    site_address   text not null,
    units          integer,
    storeys        integer,
    year_built     integer,
    ward           text,
    provider_name  text,
    raw            jsonb not null,
    first_seen_at  timestamptz not null default now(),
    last_seen_at   timestamptz not null default now(),
    unique (source, external_id)
);

create table if not exists permit (
    id             bigserial primary key,
    record_hash    text not null unique,
    street_number  integer,
    street_name    text,
    full_address   text not null,
    application_date date,
    issued_date    date,
    units_lost     integer,
    units_created  integer,
    current_use    text,
    structure_type text,
    description    text,
    work           text,
    status         text,
    raw            jsonb not null,
    first_seen_at  timestamptz not null default now()
);
create index if not exists permit_address_idx
    on permit (street_name, street_number);

-- The City's approved rental demolition and replacement register.
create table if not exists demolition_approval (
    id                       bigserial primary key,
    external_id              text not null unique,
    ibms_address             text not null,
    rental_address           text,
    rh_file_number           text,
    approval_date            date,
    ward                     text,
    staff_report_url         text,
    amending_staff_report_url text,
    approval_type            text,
    units_demolished         integer,
    units_demolished_affordable integer,
    units_demolished_mid_range   integer,
    units_demolished_high_end    integer,
    units_replaced           integer,
    units_replaced_affordable    integer,
    units_replaced_mid_range     integer,
    units_replaced_high_end      integer,
    demolition_permit_issued date,
    second_demolition_permit_issued date,
    units_subject_to_permit  integer,
    raw                      jsonb not null,
    first_seen_at            timestamptz not null default now(),
    updated_at               timestamptz not null default now()
);
create index if not exists demolition_approval_date_idx
    on demolition_approval (approval_date desc);
