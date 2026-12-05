#!/usr/bin/env python3
"""Provision the declared deployment token through the API, directly into 1Password.

The one-time parent credential must be supplied through the environment from
personal 1Password. It needs API Tokens Write and authority for the declared
Worker permission. The normal Wrangler OAuth login cannot create API tokens.
No credential value is printed or written to a local file or Terraform state.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--op-account', required=True)
    parser.add_argument('--apply', action='store_true', help='Create the API token and store it directly in personal 1Password')
    args = parser.parse_args()
    spec = json.loads((ROOT / 'infra/cloudflare-deploy-token.json').read_text())
    if not args.apply:
        print(json.dumps({'action': 'create-scoped-token', **spec}, indent=2))
        return 0
    if os.environ.get('OP_SERVICE_ACCOUNT_TOKEN') or os.environ.get('OP_CONNECT_TOKEN'):
        raise ValueError('Use the explicitly selected personal 1Password session for bootstrap')
    parent = os.environ.get('CLOUDFLARE_BOOTSTRAP_API_TOKEN')
    if not parent:
        raise ValueError('Fill the personal 1Password bootstrap item; Wrangler OAuth does not authorize token creation')

    def api(path: str, payload: dict | None = None) -> dict | list:
        request = urllib.request.Request('https://api.cloudflare.com/client/v4' + path,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={'Authorization': 'Bearer ' + parent, 'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.load(response)
        if not result.get('success'):
            raise RuntimeError('Cloudflare API rejected the scoped operation')
        return result['result']

    op = ['op', '--account', args.op_account]
    record = json.loads(subprocess.run(op + ['item', 'get', 'cloudflare-worker-deploy', '--vault', 'DemolitionWatchDeploy', '--format=json'],
        capture_output=True, text=True, check=True).stdout)
    if any(field.get('label') == 'credential' and field.get('value') for field in record['fields']):
        print('Deployment credential already exists in personal 1Password; refusing to create a duplicate.')
        return 0
    permissions = api('/user/tokens/permission_groups')
    selected = [group for group in permissions if group['name'] in spec['permissions']]
    if {group['name'] for group in selected} != set(spec['permissions']):
        raise ValueError('Declared Cloudflare permission names did not match the live API')
    result = api('/user/tokens', {'name': spec['name'], 'policies': [{
        'effect': 'allow', 'permission_groups': [{'id': group['id']} for group in selected],
        'resources': {'com.cloudflare.api.account.' + spec['account_id']: '*'},
    }]})
    for field in record['fields']:
        if field.get('label') == 'credential':
            field['value'] = result['value']
    record['fields'].append({'id': 'token_id', 'label': 'token_id', 'type': 'STRING', 'value': result['id']})
    subprocess.run(op + ['item', 'edit', record['id'], '--format=json'], input=json.dumps(record),
        text=True, capture_output=True, check=True)
    print('Created the declared Worker deployment token and stored it directly in personal 1Password.')
    print('Token ID:', result['id'])
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as error:
        status = f' (HTTP {error.code})' if isinstance(error, urllib.error.HTTPError) else ''
        print(f'Token setup stopped: {type(error).__name__}{status}. No credential was printed.', file=sys.stderr)
        raise SystemExit(1)
