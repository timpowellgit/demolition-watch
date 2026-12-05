-- Record the upstream feed version for each snapshot, so an unchanged feed is
-- not downloaded and reloaded every day.

alter table source_snapshot
    add column if not exists source_version text;
