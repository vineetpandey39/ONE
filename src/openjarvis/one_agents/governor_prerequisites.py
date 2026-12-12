"""Deterministic prerequisite holds: routine queue polls never buy AI triage.

Only the explicitly bound Shloka native-Meta lane and disabled Shloka daily
commission are covered. Unexpected worker failures and other brands retain
the governor's normal repair path.
"""
import json
import hashlib
from pathlib import Path

BRAND='shloka_by_shloka'
LANE='shloka_meta_mobile_v1'
KNOWN_BLOCKS={'BLOCKED_PLAN','BLOCKED_HUMAN','BLOCKED_ACCOUNT','BLOCKED_RIGHTS',
              'PAUSED','QUEUED_PHONE_BUSY','BLOCKED_DEVICE'}


def object_value(value):
    if isinstance(value,dict):return value
    try:
        text=str(value or '')
        if text.startswith('[ONE trigger:'):text=text.split(']',1)[1].lstrip()
        parsed=json.loads(text)
        return parsed if isinstance(parsed,dict) else {}
    except (ValueError,TypeError):return {}


def disposition(item, root):
    payload=object_value(item.get('payload'));job=payload.get('job') or payload
    task=object_value(job.get('task') or (payload.get('trigger') or {}).get('task'))
    if task.get('brand')!=BRAND:return None
    if task.get('action') in {'music_browser_prepare','music_browser_generate','music_compose'}:
        result=object_value(job.get('result'))
        error=str(job.get('error') or result.get('blocked_reason') or '')
        if any(code in error for code in ('SUNO_ACCOUNT_REQUIRED:','SUNO_MODEL_REQUIRED:',
                                         'SUNO_PLAN_REQUIRED:','SUNO_BROWSER_REQUIRED:')):
            return {'state':'blocked','reason':'Local Suno prerequisite hold: authorized session/model/plan readiness needs changed evidence; no repeated AI repair or paid retry.'}
    if task.get('action')=='daily_commission':
        path=Path(root)/'one-company/floors/floor_12_youtube_studio/shloka_autonomy.json'
        try:enabled=json.loads(path.read_text(encoding='utf-8')).get('enabled')
        except (OSError,ValueError):return None
        if enabled is False:
            return {'state':'blocked','watch_paths':[str(path)],'reason':'Local prerequisite hold: Shloka production policy is disabled; owner/host readiness change required, no AI retry.'}
        return None
    if task.get('execution_lane')!=LANE or task.get('action') not in {'meta_crosspost_daily','meta_crosspost_status'}:
        return None
    result=object_value(job.get('result'))
    if job.get('agent_id')=='helios' and job.get('status')=='completed' and result.get('handed_to'):
        return {'state':'waiting','reason':'Local native-Meta monitor: head handoff recorded; child/outbox owns delivery, no repeated AI audit.'}
    error=str(job.get('error') or result.get('blocked_reason') or '')
    kinds={x.strip() for x in error.split(';') if x.strip()}
    if kinds and kinds<=KNOWN_BLOCKS:
        return {'state':'blocked','reason':'Local native-Meta prerequisite hold: '+', '.join(sorted(kinds))+'; wait for changed account/recipe/device evidence, no AI repair.'}
    return None


def hold(db,item,root):
    decision=disposition(item,root)
    if decision is None:return False
    db.execute('UPDATE obligations SET state=?,reason=? WHERE key=?',
               (decision['state'],decision['reason'],item['key']))
    prior=db.execute('SELECT tier,rounds FROM repair_gates WHERE key=?',(item['key'],)).fetchone()
    watched={}
    for raw in decision.get('watch_paths',[]):
        path=Path(raw)
        watched[str(path.resolve())]=hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else 'missing'
    db.execute('INSERT OR REPLACE INTO repair_gates VALUES(?,?,?,?,?,?,?)',
        (item['key'],item['fingerprint'],'hold',prior['tier'] if prior else 'light',
         prior['rounds'] if prior else 0,json.dumps(watched),decision['reason']))
    return True
