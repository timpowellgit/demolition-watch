-- Multi-city support. Existing rows stay Toronto by default.

alter table property drop constraint if exists property_canonical_key_key;
alter table property add column if not exists municipality text not null default 'toronto';
create unique index if not exists property_municipality_key
    on property (municipality, canonical_key);

alter table property_address drop constraint if exists property_address_address_key_key;
alter table property_address add column if not exists municipality text not null default 'toronto';
create unique index if not exists property_address_municipality_key
    on property_address (municipality, address_key);

alter table application add column if not exists municipality text not null default 'toronto';
create index if not exists application_municipality_idx on application (municipality);
