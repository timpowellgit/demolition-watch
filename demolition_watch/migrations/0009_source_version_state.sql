-- The upstream version that was actually loaded, kept separately because
-- source_snapshot is append-only and identical bytes may already exist.

create table if not exists source_version (
    source       text primary key,
    version      text not null,
    checked_at   timestamptz not null default now()
);
