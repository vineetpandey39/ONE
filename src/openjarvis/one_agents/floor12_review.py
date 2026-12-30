"""Queue a plan only, from a Floor 12 dashboard selection."""
import json
import sys


def queue(data, enqueue):
    brands = {'YATRA':'sonia_travel_vlogs','VISTA':'sonia_travel_vlogs','Planexium':'planexium',
              'Shloka':'shloka_by_shloka','Origin to Ovation':'origin_to_ovation'}
    task = dict(brand=brands[data['lane']], lane=data['lane'], production=data['key'],
                criteria=data['names'], instruction='Plan only. For each selected strategy specify missing evidence, '
                'responsible agent, minimal rerun from saved assets, and output checks. No execution, spend or publication.')
    return {'id': enqueue('helios', json.dumps(task), mode='plan')['id']}


if __name__ == '__main__':
    from openjarvis.one_agents import runtime
    import secrets

    def local(agent, task, mode):
        if agent != 'helios' or mode != 'plan' or runtime.AGENTS[agent].get('seat') == 'worker':
            raise ValueError('HELIOS local plans only')
        job = dict(floor_id='12',id='helios-review-'+secrets.token_hex(12),agent_id=agent,task=task,mode=mode,tier='fast')
        if runtime._govern(job) is not None:
            raise RuntimeError('Review declined by governance')
        try:
            report = runtime._local_plan(job)
        finally:
            runtime.floors_bridge.audit(agent_id=agent, floor_id='12', job_id=job['id'],
                correlation_id=job['id'], action='plan', approval_level='A0',
                status='completed' if 'report' in locals() else 'failed')
        print(json.dumps(dict(id=job['id'],content=report['content'][:4000])))
        return job

    queue(json.load(sys.stdin), local)
