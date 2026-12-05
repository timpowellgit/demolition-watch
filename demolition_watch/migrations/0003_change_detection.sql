-- Milestone 2: change detection.
--
-- Every observed change to an application becomes an append-only event, with
-- the previous and new value. Absence from a source is never treated as a
-- withdrawal: nothing is deleted and no status is inferred from a missing row.

create table if not exists application_event (
    id              bigserial primary key,
    application_id  bigint not null references application (id),
    run_id          bigint references ingestion_run (id),
    event_type      text not null,
    field           text,
    old_value       jsonb,
    new_value       jsonb,
    source          text not null,
    detected_at     timestamptz not null default now(),
    -- one event of a kind per application per ingestion run
    unique (application_id, event_type, run_id)
);
create index if not exists application_event_recent_idx
    on application_event (detected_at desc);
create index if not exists application_event_application_idx
    on application_event (application_id, detected_at desc);

drop trigger if exists application_event_append_only on application_event;
create trigger application_event_append_only
  before update or delete on application_event
  for each row execute function forbid_mutation();

-- Records which run first saw an approval, so "new approvals" is answerable
-- without trusting the register's own dates.
alter table demolition_approval
    add column if not exists first_seen_run_id bigint references ingestion_run (id);
