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
    from openjarvis.one_agents.runtime import enqueue_job
    print(json.dumps(queue(json.load(sys.stdin), enqueue_job)))
