"""Dashboard projection: saved browser proof and API authority are independent."""
from datetime import datetime,timezone

def social_projection(value,now=None):
    now=datetime.now(timezone.utc).timestamp() if now is None else now
    result=dict(value)
    try:age=now-datetime.fromisoformat(value['checked_at_utc'].replace('Z','+00:00')).timestamp()
    except (KeyError,ValueError,TypeError):age=float('inf')
    result['stale']=age>1800
    if result['stale']:result['status']='UNVERIFIED_STALE'
    return result

def project(data,now=None):
    now=datetime.now(timezone.utc).timestamp() if now is None else now
    rows=[];counts={}
    for original in data.get('sessions',[]) or []:
        row=dict(original)
        try:age=now-datetime.fromisoformat(row['checked_at'].replace('Z','+00:00')).timestamp()
        except (KeyError,ValueError,TypeError):age=float('inf')
        row['stale']=age>36*3600
        if row['stale']:
            row['last_verified_state']=row.get('state');row['state']='unclear';row['login_status']='UNVERIFIED_STALE'
        health=dict(row.get('api_auth_health') or {})
        if health.get('status')=='API_AUTH_READY' and now-health.get('checked_at_epoch',0)>300:
            health['status']='API_AUTH_UNVERIFIED';health['stale']=True
        if health:row['api_auth_health']=health
        counts[row.get('state','unclear')]=counts.get(row.get('state','unclear'),0)+1
        rows.append(row)
    return {'updated_at':data.get('updated_at'),'sessions':rows,'counts':counts}
