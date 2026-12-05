-- Milestone 3: candidate assessment.
--
-- One current assessment per application, with the signals and sources that
-- produced it. Re-assessment supersedes rather than edits, so the history of
-- what we believed and when is preserved.
--
-- The immutability trigger follows common-record's versioned filing-route
-- pattern: a row may only change by being retired.

create table if not exists candidate_assessment (
    id              bigserial primary key,
    application_id  bigint not null references application (id),
    evidence_level  smallint not null check (evidence_level between 1 and 3),
    classification  text not null,
    reason          text not null,
    signals         jsonb not null,
    source_refs     jsonb not null,
    input_hash      text not null,
    is_current      boolean not null default true,
    assessed_at     timestamptz not null default now(),
    unique (application_id, input_hash)
);

create unique index if not exists one_current_assessment_per_application
    on candidate_assessment (application_id) where is_current;

create index if not exists candidate_assessment_level_idx
    on candidate_assessment (evidence_level, is_current);

create or replace function protect_assessment_version() returns trigger as $$
begin
  if tg_op = 'DELETE' then
    raise exception 'assessments cannot be deleted';
  end if;
  if old.is_current and not new.is_current
     and (to_jsonb(old) - 'is_current') = (to_jsonb(new) - 'is_current') then
    return new;
  end if;
  raise exception 'assessments are immutable except for supersession';
end;
$$ language plpgsql;

drop trigger if exists candidate_assessment_preserve_versions on candidate_assessment;
create trigger candidate_assessment_preserve_versions
  before update or delete on candidate_assessment
  for each row execute function protect_assessment_version();
