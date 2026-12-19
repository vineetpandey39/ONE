"""Preserve completed scenes before changing renderer engines."""
import json,shutil
from datetime import datetime, timezone
from pathlib import Path

def retain_failed_render(root, outcome):
    root=Path(root);stop=(root/'preserve-production-assets.json').is_file()
    folder=root/'render-failure-evidence';folder.mkdir(parents=True,exist_ok=True)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    retained=[];rendered=root/'efficient-pilot/director'
    if stop:
        retained=[p.name for p in rendered.glob('scene-*.mp4')]
    else:
        kind={'motion_v3':'v3','motion_v2':'v2'}.get(outcome.get('engine'))
        if kind:
            archive=folder/stamp;archive.mkdir()
            for marker in rendered.glob('scene-*.'+kind+'.json'):
                clip=marker.with_suffix('').with_suffix('.mp4')
                if clip.is_file():
                    shutil.copy2(clip,archive/clip.name);shutil.copy2(marker,archive/marker.name)
                    retained.append(clip.name)
    (folder/(stamp+'.json')).write_text(json.dumps({'engine':outcome.get('engine'),
        'outcome':outcome,'completed_scenes_retained':retained,
        'fallback':'stopped with original scenes in place' if stop else 'allowed after archiving engine outputs'},indent=2),encoding='utf8')
    return stop
