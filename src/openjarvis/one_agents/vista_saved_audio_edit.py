"""Validate an owner-approved shorter edit made only from existing paid audio."""
import json,hashlib
from pathlib import Path

def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def validate(root):
    root=Path(root).resolve();doc=json.loads((root/'owner-audio-edit.json').read_text(encoding='utf-8'))
    spec=json.loads((root/'spec.json').read_text(encoding='utf-8'))
    if doc.get('new_narration_allowed') is not False or not doc.get('owner_approved'):
        raise ValueError('Saved-audio edit needs explicit owner scope and no new narration')
    source=Path(doc['source_run']).resolve()
    if source.parent!=root.parent:raise ValueError('Saved-audio source must be a sibling VISTA checkpoint')
    if digest(source/'spec.json')!=doc['source_spec_sha256']:raise ValueError('Original script changed')
    original=json.loads((source/'spec.json').read_text(encoding='utf-8'))
    count=int(doc['retained_count'])
    if not 1<=count<len(original['lines']) or spec.get('lines')!=original['lines'][:count]:
        raise ValueError('Shortened narration must preserve complete existing spoken lines')
    if spec.get('owner_audio_edit') is not True:raise ValueError('Shortened spec missing owner edit binding')
    for index in range(count):
        name=f'segment-{index+1:02d}.mp3'
        expected=doc['audio_sha256'][name]
        if digest(source/'narration'/name)!=expected or digest(root/'narration'/name)!=expected:
            raise ValueError('Paid narration changed or is missing')
    return {'ok':True,'clips':count,'no_new_narration':True,'source':str(source)}
