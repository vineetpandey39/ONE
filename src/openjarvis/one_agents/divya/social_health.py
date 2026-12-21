"""Read-only health for Shloka's native Meta lane; never publishes or pairs."""
from __future__ import annotations
import argparse
import json
import os
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path

CHANNEL = 'UCBT4mvZShb768lDFc6NcUvw'
SERIAL = '9fdb7f8d'
HOME = Path('E:/ONE-Suite/data/shloka-crosspost')


def _read(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def phone_probe(adb=None, runner=subprocess.run):
    adb = str(adb or os.environ.get('ONE_ANDROID_ADB', 'E:/ONE-Suite/tools/android/platform-tools/adb.exe'))
    def run(args):
        return runner([adb, *args], capture_output=True, text=True, timeout=12,
                      creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    try:
        devices = run(['devices', '-l'])
        if devices.returncode:
            return {'status': 'PROBE_FAILED', 'reason': 'ADB_DEVICES_FAILED'}
        for line in devices.stdout.splitlines():
            fields = line.split()
            if len(fields) < 2 or fields[1] != 'device':
                continue
            result = run(['-s', fields[0], 'shell', 'getprop', 'ro.serialno'])
            if result.returncode == 0 and result.stdout.strip() == SERIAL:
                return {'status': 'CONNECTED_IDENTITY_VERIFIED'}
        mdns = run(['mdns', 'services'])
        if mdns.returncode == 0 and any(
            ('adb-' + SERIAL + '-') in line and '_adb-tls-connect._tcp' in line
            for line in mdns.stdout.splitlines()
        ):
            return {'status': 'PAIRED_DEVICE_DISCOVERABLE', 'connection_verified': False}
        return {'status': 'PHONE_OFFLINE', 'reason': 'NO_MATCHING_TRANSPORT_OR_MDNS'}
    except (OSError, subprocess.SubprocessError):
        return {'status': 'PROBE_FAILED', 'reason': 'ADB_UNAVAILABLE_OR_TIMEOUT'}


def evaluate(policy, rows, phone, service):
    if policy.get('channel_id') != CHANNEL or policy.get('phone_serial') != SERIAL:
        return {'status': 'CONFIGURATION_BLOCKED', 'reason': 'SHLOKA_IDENTITY_MISMATCH'}
    platforms = {}
    for platform in ('facebook', 'instagram'):
        matching = [r for r in rows if r.get('platform') == platform]
        blockers = []
        if not policy.get('enabled'):
            blockers.append('SERVICE_DISABLED')
        if policy.get('holds', {}).get(platform):
            blockers.append('OWNER_OR_ACCOUNT_HOLD')
        if any(r.get('state') == 'BLOCKED_PLAN' for r in matching):
            blockers.append('INSPECTED_RECIPE_OR_EXCERPT_PROOF_REQUIRED')
        if any(r.get('state') == 'UNKNOWN' for r in matching):
            blockers.append('UNKNOWN_PUBLICATION_OUTCOME_REQUIRES_RECONCILIATION')
        if phone.get('status') not in {'CONNECTED_IDENTITY_VERIFIED', 'PAIRED_DEVICE_DISCOVERABLE'}:
            blockers.append(phone.get('status', 'PHONE_UNVERIFIED'))
        elif phone.get('status') == 'PAIRED_DEVICE_DISCOVERABLE':
            blockers.append('PHONE_CONNECTION_NOT_YET_VERIFIED')
        platforms[platform] = {
            'status': 'BLOCKED' if blockers else 'PREREQUISITES_AVAILABLE_NOT_PUBLICATION_VERIFIED',
            'blockers': blockers,
            'queue_states': {state: sum(r.get('state') == state for r in matching)
                             for state in sorted({str(r.get('state')) for r in matching})},
        }
    return {'schema': 'one.shloka-meta-health/v1', 'channel_id': CHANNEL,
            'status': 'ATTENTION' if any(v['blockers'] for v in platforms.values()) else 'PREREQUISITES_AVAILABLE',
            'phone': phone, 'platforms': platforms, 'enabled': bool(policy.get('enabled')),
            'last_service_at': service.get('at_ist'),
            'last_service_status': service.get('status'),
            'chat_session_required_for_service': False,
            'publication_performed': False, 'model_calls': 0}


def refresh(home=HOME, *, probe=True):
    home = Path(home)
    policy = _read(home / 'mobile-policy.json')
    service = _read(home / 'service-last-run.json')
    rows = []
    db_path = home / 'mobile.sqlite3'
    try:
        if db_path.is_file():
            with sqlite3.connect(db_path.resolve().as_uri() + '?mode=ro', uri=True, timeout=3) as db:
                db.row_factory = sqlite3.Row
                rows = [dict(r) for r in db.execute('SELECT platform,state FROM deliveries')]
    except sqlite3.Error:
        rows = service.get('queue', {}).get('deliveries', [])
    result = evaluate(policy, rows, phone_probe() if probe else {'status': 'NOT_PROBED'}, service)
    result['checked_at_utc'] = datetime.now(timezone.utc).isoformat()
    home.mkdir(parents=True, exist_ok=True)
    target = home / 'health.json'
    temp = home / 'health.pending.json'
    temp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(target)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--home', default=str(HOME))
    args = parser.parse_args()
    print(json.dumps(refresh(args.home), ensure_ascii=False))
