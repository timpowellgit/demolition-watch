#!/usr/bin/env python3
"""Configure the isolated free project and 1Password/GitHub secret plumbing.

Credentials travel through captured subprocess output, stdin and memory only.
The existing personal CLI sign-ins bootstrap access. Never print a subprocess
error body: a provider can include connection strings in errors.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import secrets
import ssl
import subprocess
import sys
import urllib.parse

import psycopg
from psycopg import sql

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from demolition_watch import db  # noqa: E402

PUBLIC_TABLES = (
    'source_snapshot', 'ingestion_run', 'property', 'property_address',
    'application', 'rental_building', 'permit', 'demolition_approval',
    'property_link', 'application_event', 'candidate_assessment',
)


def run(command: list[str], *, value: str | None = None) -> str:
    result = subprocess.run(command, input=value, text=True, capture_output=True, cwd=ROOT)
    if result.returncode:
        raise RuntimeError(f'{command[0]} {command[1]} failed (exit {result.returncode}); credentials were not printed')
    return result.stdout.strip()


def seed_public(source_uri: str, destination: psycopg.Connection) -> dict:
    """Keep published IDs; exclude subscriber, notification and private review data."""
    with destination.cursor() as cursor:
        cursor.execute('select count(*) from property')
        if cursor.fetchone()[0]:
            raise ValueError('Destination already has properties; refusing to seed over them')
    counts = {}
    with psycopg.connect(source_uri, options='-c default_transaction_read_only=on') as source:
        for table in PUBLIC_TABLES:
            with source.cursor() as cursor:
                cursor.execute("select column_name from information_schema.columns where table_schema='public' and table_name=%s order by ordinal_position", (table,))
                columns = [row[0] for row in cursor.fetchall()]
            selections = []
            for column in columns:
                if table == 'source_snapshot' and column == 'path':
                    selections.append(sql.SQL("'local-snapshot:' || sha256 as path"))
                elif table == 'ingestion_run' and column == 'detail':
                    selections.append(sql.SQL("'Public seed; full import required before reuse'::text as detail"))
                else:
                    selections.append(sql.Identifier(column))
            condition = sql.SQL(' where evidence_level < 3') if table == 'candidate_assessment' else sql.SQL('')
            query = sql.SQL('copy (select {} from {}{}) to stdout (format binary)').format(
                sql.SQL(',').join(selections), sql.Identifier(table), condition)
            with source.cursor().copy(query) as reader:
                with destination.cursor().copy(sql.SQL('copy {} ({}) from stdin (format binary)').format(
                    sql.Identifier(table), sql.SQL(',').join(map(sql.Identifier, columns)))) as writer:
                    for block in reader:
                        writer.write(block)
            with destination.cursor() as cursor:
                cursor.execute(sql.SQL('select count(*) from {}').format(sql.Identifier(table)))
                counts[table] = cursor.fetchone()[0]
                if 'id' in columns:
                    cursor.execute('select pg_get_serial_sequence(%s, %s)', (table, 'id'))
                    sequence = cursor.fetchone()[0]
                    if sequence:
                        cursor.execute(sql.SQL('select setval(%s, coalesce(max(id), 1), count(*) > 0) from {}').format(sql.Identifier(table)), (sequence,))
            print(f'Seeded public {table}: {counts[table]}', flush=True)
        destination.commit()
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--op-account', required=True, help='Explicit personally owned account ID')
    parser.add_argument('--contact', required=True)
    parser.add_argument('--seed-from-env', help='Name of the environment variable holding a source runtime URI')
    args = parser.parse_args()
    # Binary libpq can use a different OpenSSL CA path than this Python build.
    # Supply its trusted CA bundle while retaining verify-full and hostname checks.
    if ssl.get_default_verify_paths().cafile:
        os.environ.setdefault('SSL_CERT_FILE', ssl.get_default_verify_paths().cafile)
    if os.environ.get('OP_SERVICE_ACCOUNT_TOKEN') or os.environ.get('OP_CONNECT_TOKEN'):
        raise ValueError('Local setup requires the selected personal account, not an inherited automation token')
    manifest = json.loads((ROOT / 'infra/free-production.json').read_text())
    op = ['op', '--account', args.op_account]
    neon = ['npx', '--yes', 'neonctl@9.13.0', '--profile', 'demolition-watch']
    project = manifest['neon']
    vaults = manifest['onepassword']

    def item(vault: str, title: str) -> dict | None:
        entries = json.loads(run(op + ['item', 'list', '--vault', vault, '--format=json']))
        matches = [entry for entry in entries if entry['title'] == title]
        if len(matches) > 1:
            raise ValueError(f'Ambiguous 1Password item: {vault}/{title}')
        return json.loads(run(op + ['item', 'get', matches[0]['id'], '--format=json'])) if matches else None

    def create(vault: str, title: str, category: str, fields: list[dict]) -> dict:
        existing = item(vault, title)
        if existing:
            return existing
        payload = {'title': title, 'category': category, 'fields': fields}
        result = json.loads(run(op + ['item', 'create', '--vault', vault, '--format=json', '-'], value=json.dumps(payload)))
        print(f'Stored 1Password item: {vault}/{title}', flush=True)
        return result

    def field(record: dict, name: str) -> str:
        return next((f.get('value', '') for f in record['fields'] if f.get('label') == name), '')

    def verified_uri(uri: str) -> str:
        parsed = urllib.parse.urlsplit(uri)
        parameters = dict(urllib.parse.parse_qsl(parsed.query))
        parameters.update(sslmode='verify-full', sslrootcert='system')
        return urllib.parse.urlunsplit(parsed._replace(query=urllib.parse.urlencode(parameters)))

    def update_uri(record: dict, uri: str) -> None:
        if field(record, 'uri') != uri:
            for entry in record['fields']:
                if entry.get('label') == 'uri':
                    entry['value'] = uri
            run(op + ['item', 'edit', record['id'], '--format=json'], value=json.dumps(record))

    def database_item(vault: str, title: str, uri: str) -> dict:
        parsed = urllib.parse.urlsplit(uri)
        values = {'server': parsed.hostname, 'port': '5432', 'database': parsed.path.lstrip('/'),
                  'username': urllib.parse.unquote(parsed.username or ''),
                  'password': urllib.parse.unquote(parsed.password or ''), 'uri': uri}
        return create(vault, title, 'DATABASE', [
            {'id': key, 'label': key, 'type': 'CONCEALED' if key in ('password', 'uri') else 'STRING', 'value': value}
            for key, value in values.items()
        ])

    existing_vaults = {v['name'] for v in json.loads(run(op + ['vault', 'list', '--format=json']))}
    for vault in vaults.values():
        if vault not in existing_vaults:
            run(op + ['vault', 'create', vault])
            print(f'Created personal vault: {vault}', flush=True)

    # Only the exact separate project from the checked-in manifest is eligible.
    metadata = json.loads(run(neon + ['api', f"/projects/{project['project_id']}", '-o', 'json']))['project']
    if metadata['name'] != 'demolition-watch' or metadata['org_id'] != project['organization_id']:
        raise ValueError('Neon project identity does not match the free-production manifest')
    if metadata['default_endpoint_settings']['autoscaling_limit_max_cu'] > project['compute_units']:
        raise ValueError('Neon compute exceeds the approved small free-project configuration')
    owner = item(vaults['infra_vault'], 'neon-migrations')
    if owner:
        owner_uri = verified_uri(field(owner, 'uri'))
        update_uri(owner, owner_uri)
    else:
        response = run(neon + ['connection-string', '--project-id', project['project_id'],
            '--database-name', project['database'], '--role-name', project['migration_role'], '--ssl', 'verify-full', '-o', 'json'])
        try:
            parsed = json.loads(response)
        except json.JSONDecodeError:
            parsed = response
        owner_uri = parsed if isinstance(parsed, str) else parsed.get('uri') or parsed.get('connection_uri')
        if not owner_uri or not owner_uri.startswith('postgresql://'):
            raise ValueError('Neon did not return a PostgreSQL URI')
        owner_uri = verified_uri(owner_uri)
        database_item(vaults['infra_vault'], 'neon-migrations', owner_uri)

    runtime = item(vaults['deploy_vault'], 'neon-runtime')
    if runtime:
        runtime_uri = verified_uri(field(runtime, 'uri'))
        update_uri(runtime, runtime_uri)
        runtime_password = field(runtime, 'password')
    else:
        runtime_password = secrets.token_urlsafe(36)
        parsed = urllib.parse.urlsplit(owner_uri)
        runtime_uri = urllib.parse.urlunsplit(parsed._replace(netloc=
            f"{project['runtime_role']}:{runtime_password}@{parsed.hostname}:5432"))
        database_item(vaults['deploy_vault'], 'neon-runtime', runtime_uri)

    with psycopg.connect(owner_uri) as connection:
        with connection.cursor() as cursor:
            cursor.execute('select 1 from pg_roles where rolname=%s', (project['runtime_role'],))
            if not cursor.fetchone():
                cursor.execute(sql.SQL('create role {} login password {}').format(
                    sql.Identifier(project['runtime_role']), sql.Literal(runtime_password)))
            cursor.execute('revoke create on schema public from public')
            cursor.execute(sql.SQL('grant usage on schema public to {}').format(sql.Identifier(project['runtime_role'])))
            cursor.execute(sql.SQL('alter default privileges in schema public grant select, insert, update, delete on tables to {}').format(sql.Identifier(project['runtime_role'])))
            cursor.execute(sql.SQL('alter default privileges in schema public grant usage, select on sequences to {}').format(sql.Identifier(project['runtime_role'])))
        connection.commit()
        print(f'Applied schema migrations: {db.migrate(connection)}', flush=True)
        with connection.cursor() as cursor:
            cursor.execute(sql.SQL('grant select, insert, update, delete on all tables in schema public to {}').format(sql.Identifier(project['runtime_role'])))
            cursor.execute(sql.SQL('grant usage, select on all sequences in schema public to {}').format(sql.Identifier(project['runtime_role'])))
        connection.commit()
        if args.seed_from_env:
            seed_public(os.environ[args.seed_from_env], connection)

    token = create(vaults['deploy_vault'], 'cloudflare-worker-deploy', 'API_CREDENTIAL', [
        {'id': 'credential', 'label': 'credential', 'type': 'CONCEALED', 'value': ''},
        {'id': 'notesPlain', 'label': 'notesPlain', 'type': 'STRING', 'purpose': 'NOTES',
         'value': 'Cloudflare API token: Workers Scripts Edit, only the personal account in infra/free-production.json. No billing permissions.'},
    ])
    create(vaults['infra_vault'], 'cloudflare-token-bootstrap', 'API_CREDENTIAL', [
        {'id': 'credential', 'label': 'credential', 'type': 'CONCEALED', 'value': ''},
        {'id': 'notesPlain', 'label': 'notesPlain', 'type': 'STRING', 'purpose': 'NOTES',
         'value': 'One-time API bootstrap only: API Tokens Write plus authority for Workers Scripts Write in the declared personal account. The CI service account cannot read this vault. Never use a global API key.'},
    ])
    bootstrap = item('Personal', 'demolition-watch-github-service-account')
    if not bootstrap:
        bootstrap_token = run(op + ['service-account', 'create', 'demolition-watch-github', '--vault', vaults['deploy_vault'] + ':read_items', '--raw'])
        bootstrap = create('Personal', 'demolition-watch-github-service-account', 'API_CREDENTIAL', [
            {'id': 'credential', 'label': 'credential', 'type': 'CONCEALED', 'value': bootstrap_token},
        ])
    github = manifest['github']
    environment_path = f"repos/{github['repository']}/environments/{github['environment']}"
    run(['gh', 'api', '-X', 'PUT', environment_path, '--input', '-'], value=json.dumps({
        'deployment_branch_policy': {'protected_branches': False, 'custom_branch_policies': True},
    }))
    policies = json.loads(run(['gh', 'api', environment_path + '/deployment-branch-policies']))
    if not any(policy['name'] == 'main' and policy['type'] == 'branch'
               for policy in policies['branch_policies']):
        run(['gh', 'api', '-X', 'POST', environment_path + '/deployment-branch-policies', '--input', '-'],
            value=json.dumps({'name': 'main', 'type': 'branch'}))
    run(['gh', 'secret', 'set', 'OP_SERVICE_ACCOUNT_TOKEN', '--repo', github['repository'], '--env', github['environment']],
        value=field(bootstrap, 'credential'))
    variables = {'CLOUDFLARE_ACCOUNT_ID': manifest['cloudflare']['account_id'],
                 'SITE_URL': manifest['cloudflare']['site_url'], 'DW_CONTACT': args.contact}
    for key, value in variables.items():
        run(['gh', 'variable', 'set', key, '--repo', github['repository'], '--env', github['environment'], '--body', value])
    print('GitHub environment prepared; only the read-only 1Password service-account bootstrap is stored in GitHub.')
    print('Cloudflare deploy credential present in personal 1Password:', bool(field(token, 'credential')))
    print('Setup does not change FREE_RELEASE_ENABLED; verify a full hosted run before treating publication as healthy.')
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as error:
        # Connection failures can include a URI. Reveal the class, never the body.
        print(f'Setup stopped: {type(error).__name__}. No credential was printed.', file=sys.stderr)
        raise SystemExit(1)
