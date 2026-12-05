-- Milestone 4/6: address subscriptions.
--
-- Email addresses live in their own table. No public query joins it, and the
-- confirmation token is the only thing a link needs to carry.

create table if not exists subscriber (
    id             bigserial primary key,
    email          text not null,
    property_id    bigint not null references property (id) on delete cascade,
    confirm_token  text not null unique,
    unsubscribe_token text not null unique,
    confirmed_at   timestamptz,
    unsubscribed_at timestamptz,
    created_at     timestamptz not null default now(),
    unique (email, property_id)
);
create unique index if not exists subscriber_email_property_idx
    on subscriber (lower(email), property_id);

create table if not exists notification (
    id            bigserial primary key,
    subscriber_id bigint not null references subscriber (id) on delete cascade,
    application_id bigint references application (id),
    kind          text not null,
    subject       text not null,
    body          text not null,
    dedupe_key    text not null unique,
    created_at    timestamptz not null default now(),
    sent_at       timestamptz
);
