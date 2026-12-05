-- The City's two application feeds disagree about what "application type"
-- means: AIC sends a coarse label ("Community planning") while the historical
-- CSV sends the code ("OZ", "SA", "CD"). The code is the reliable signal, and
-- it is embedded in the application number.

alter table application add column if not exists application_code text;

update application
set application_code = substring(application_number from '([A-Z]+)$')
where application_code is null;

create index if not exists application_code_idx on application (application_code);
