"""Queue admission for shared YouTube seats; runs inside BEGIN IMMEDIATE.

Serialize a seat across brands, and a Shloka mission across its specialist
seats. Unrelated agents/missions remain eligible rather than starving behind
the first busy queue row. This is admission, not provider/browser ownership.
"""
import json

def segregate_task(agent_id,task):
    """Fail before queueing if a shared handler has no Shloka adapter yet."""
    try:payload=json.loads(task)
    except (ValueError,TypeError):payload={}
    if not isinstance(payload,dict):payload={}
    shloka=payload.get('brand')=='shloka_by_shloka'
    if agent_id in {'naad','raag','alankaar'} and not shloka:
        raise ValueError('Dedicated Shloka seat cannot accept another brand')
    if not shloka:return task
    if agent_id not in {'helios','naad','raag','alankaar','ares','lyra','echo'}:
        raise ValueError('Shloka adapter not wired for this shared seat; refusing cross-channel fallback')
    from openjarvis.one_agents.divya.floor12 import bound_payload
    return json.dumps(bound_payload({'task':task}),ensure_ascii=False)

def predicate(agents):
    seats=sorted(k for k,v in agents.items() if str(v.get('floor_id'))=='12' or k=='ares')
    if any(not s.replace('_','').isalnum() for s in seats):
        raise ValueError('Invalid registered agent ID')
    ids=','.join("'"+s+"'" for s in seats)
    # JSON is guarded for ordinary prose tasks. Roots are canonicalized by
    # Shloka before enqueueing; normalization also covers Windows separators.
    def root(alias):
        return f"lower(replace(json_extract(CASE WHEN json_valid({alias}.task) THEN {alias}.task ELSE '{{}}' END,'$.root'),char(92),'/'))"
    def brand(alias):
        return f"json_extract(CASE WHEN json_valid({alias}.task) THEN {alias}.task ELSE '{{}}' END,'$.brand')"
    def field(alias, key):
        return f"json_extract(CASE WHEN json_valid({alias}.task) THEN {alias}.task ELSE '{{}}' END,'$.{key}')"
    def checkpoint(alias):
        return f"coalesce(nullif({field(alias, 'checkpoint')},''),nullif({field(alias, 'preproduction_job')},''),'')"
    # Stock acquisition owns the provider/browser; rendering consumes sealed
    # local receipts. Allow one of each for different Sonia productions only.
    # Same-stage, same-checkpoint, unknown and other-channel work stay serialized.
    pair = (f"jobs.agent_id='yatra' AND {brand('jobs')}='sonia_travel_vlogs' "
            f"AND {brand('active_seat')}='sonia_travel_vlogs' "
            f"AND (({field('jobs','stage')}='render' AND {field('active_seat','stage')}='visuals') "
            f"OR ({field('jobs','stage')}='visuals' AND {field('active_seat','stage')}='render')) "
            f"AND {checkpoint('jobs')}!='' AND {checkpoint('active_seat')}!='' "
            f"AND {checkpoint('jobs')}!={checkpoint('active_seat')}")
    return (f"(jobs.agent_id NOT IN ({ids}) OR NOT EXISTS (SELECT 1 FROM jobs active_seat "
            f"WHERE active_seat.status='running' AND active_seat.agent_id=jobs.agent_id "
            f"AND NOT coalesce(({pair}),0))) "
            f"AND (coalesce({brand('jobs')},'')!='shloka_by_shloka' OR NOT EXISTS ("
            "SELECT 1 FROM jobs active_mission WHERE active_mission.status='running' "
            f"AND {root('active_mission')}={root('jobs')}))")


def install_trigger(db, agents):
    """Keep the legacy database guard consistent with atomic claim admission."""
    name = "shloka_youtube_seat_admission_v1"
    sql = (f"CREATE TRIGGER {name} BEFORE UPDATE OF status ON jobs "
           "WHEN NEW.status='running' AND OLD.status!='running' AND NOT ("
           + predicate(agents).replace('jobs.', 'NEW.')
           + ") BEGIN SELECT RAISE(IGNORE); END")
    previous = db.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?", (name,)).fetchone()
    if previous and previous[0] == sql:
        return False
    db.execute(f"DROP TRIGGER IF EXISTS {name}")
    db.execute(sql)
    return True
