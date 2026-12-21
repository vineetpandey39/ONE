"""Owner-requested recovery of a reviewed VISTA topic without replaying paid work."""
import json
from pathlib import Path
from . import footage_geography as geo,helios_repair_coordination as coordination

def resume_reviewed_topic(job_id,run_dir,manifest_sha256):
    from . import runtime
    previous=runtime.get_job(job_id)
    if not previous or previous['agent_id']!='vista' or previous['status']!='completed':
        raise ValueError('Expected the completed topic-fallback audit record')
    result=json.loads(previous.get('result') or '{}')
    if result.get('status')!='topic_fallback' or result.get('production_complete') is not False:
        raise ValueError('Only an undelivered topic fallback can be resumed')
    task=json.loads(previous['task']);root=runtime._load_vista_runner().ROOT/'runs'
    run_dir=Path(run_dir).resolve();run_dir.relative_to(root.resolve())
    if run_dir.parent!=root.resolve() or not run_dir.name.endswith('-'+task['production_spec']['slug']):
        raise ValueError('Run does not belong to the original commissioned topic')
    if (run_dir/'seo/youtube-seo-package.json').exists():raise ValueError('Existing delivery needs reconciliation, not re-enqueue')
    if geo.sha(run_dir/'footage-manifest.json')!=manifest_sha256:raise ValueError('Reviewed manifest changed')
    geo.validate_run(run_dir)
    if not runtime._job_fired_by_trigger('daily-vista-short-'+task['slot'],task['origin_job']):
        raise ValueError('Original standing-trigger authorization missing')
    with coordination.external_repair_guard(runtime._connect,previous):
        if any(r['status'] in {'running','queued','reserved'} for r in runtime.list_agent_jobs('vista',100)):
            raise ValueError('VISTA already has active work; preserve checkpoint and wait')
        with coordination.repair_dispatch(previous,manifest_sha256):
            payload={**task,'rebuild_run_dir':str(run_dir),'owner_topic_repair_of':job_id}
            return runtime.enqueue_job('vista',json.dumps(payload,ensure_ascii=False),mode='execute',tier=previous['tier'],
                dedupe_key='vista-owner-same-topic:'+job_id+':'+manifest_sha256)
