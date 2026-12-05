-- Milestone 5: reviewed documentary evidence.
--
-- Level 3 cannot exist without a stored document and a named reviewer. The
-- constraint below is the database's version of that rule, not just the
-- application's.

create table if not exists document_evidence (
    id              bigserial primary key,
    application_id  bigint not null references application (id),
    document_url    text not null,
    retrieved_at    timestamptz not null,
    title           text not null,
    sha256          text not null unique,
    stored_path     text not null,
    text_path       text,
    reviewer        text not null,
    units_existing  integer check (units_existing >= 0),
    units_demolished integer check (units_demolished >= 0),
    units_replaced  integer check (units_replaced >= 0),
    affordability   text,
    extraction      jsonb not null default '{}'::jsonb,
    created_at      timestamptz not null default now()
);

create table if not exists review_record (
    id              bigserial primary key,
    application_id  bigint not null references application (id),
    assessment_id   bigint references candidate_assessment (id),
    document_evidence_id bigint references document_evidence (id),
    decision        text not null check (decision in ('confirmed', 'rejected', 'needs-more')),
    reviewer        text not null,
    note            text,
    -- reviewer-confirmed values, kept separate from the machine's extraction
    values          jsonb not null default '{}'::jsonb,
    created_at      timestamptz not null default now()
);
create index if not exists review_record_application_idx
    on review_record (application_id, created_at desc);

drop trigger if exists document_evidence_append_only on document_evidence;
create trigger document_evidence_append_only
  before update or delete on document_evidence
  for each row execute function forbid_mutation();

drop trigger if exists review_record_append_only on review_record;
create trigger review_record_append_only
  before update or delete on review_record
  for each row execute function forbid_mutation();

alter table candidate_assessment
    add column if not exists document_evidence_id bigint references document_evidence (id);

alter table candidate_assessment
    drop constraint if exists level_three_requires_document;
alter table candidate_assessment
    add constraint level_three_requires_document
    check (evidence_level < 3 or document_evidence_id is not null);
