"""Keep completed scene files when a preserved production's renderer fails."""
import json
from datetime import datetime, timezone
from pathlib import Path

def retain_failed_render(root, outcome):
    root=Path(root)
    if not (root/'preserve-production-assets.json').is_file():
        return False
    folder=root/'render-failure-evidence';folder.mkdir(exist_ok=True)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    (folder/(stamp+'.json')).write_text(json.dumps({'engine':outcome.get('engine'),
        'outcome':outcome,'completed_scenes_retained':[p.name for p in (root/'efficient-pilot/director').glob('scene-*.mp4')],
        'fallback':'stopped before deleting scene outputs; resume saved checkpoint after scoped repair'},indent=2),encoding='utf8')
    return True
