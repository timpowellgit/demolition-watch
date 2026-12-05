-- Milestone 1 hardening: make the provenance log append-only.
--
-- Download snapshots and ingestion errors are evidence. If either can be
-- edited after the fact, the answer to "where did this record come from" is
-- no longer trustworthy. Matches the append-only pattern used in
-- common-record's request_event and audit_event tables.

create or replace function forbid_mutation() returns trigger as $$
begin
  raise exception '% on % is not permitted: this table is append-only',
    tg_op, tg_table_name;
end;
$$ language plpgsql;

drop trigger if exists source_snapshot_append_only on source_snapshot;
create trigger source_snapshot_append_only
  before update or delete on source_snapshot
  for each row execute function forbid_mutation();

drop trigger if exists ingestion_error_append_only on ingestion_error;
create trigger ingestion_error_append_only
  before update or delete on ingestion_error
  for each row execute function forbid_mutation();
