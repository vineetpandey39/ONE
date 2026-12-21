"""Repair an unspoken camera-style request without weakening place/subject proof."""
import json,re,shutil
from pathlib import Path
from . import footage_geography as geo

STYLE=re.compile(r'\b(?:aerial|drone|cinematic|wide|closeup|shot|footage|view)\b',re.I)
SPOKEN=re.compile(r'\b(?:aerial|drone|overhead|bird.s.eye)\b|ऊपर से|हवाई दृश्य',re.I)

def repair_camera_styles(spec,root,manifest):
    root=Path(root);changes=[]
    for index,(row,req) in enumerate(zip(manifest.get('clips',[]),spec.get('footage_requirements',[]))):
        if row.get('visual_geography_review',{}).get('verdict') != 'rejected':continue
        subject=str(req.get('subject') or '')
        if not STYLE.search(subject) or req.get('camera_angle_essential'):continue
        line=str((spec.get('lines') or ['']*len(manifest['clips']))[index])
        designs=spec.get('design') or []
        copy=json.dumps(designs[index] if index<len(designs) else {},ensure_ascii=False)
        if SPOKEN.search(line+' '+copy):continue
        revised=' '.join(STYLE.sub('',subject).split())
        if not revised:continue
        candidate={**req,'subject':revised}
        try:
            evidence=geo.provider_evidence(Path(row['file']),candidate,Path(row['geography']['receipt']).parent)
        except (ValueError,OSError,KeyError):continue
        # Save the exact old checkpoint, including the rejection, before changing a binding.
        backup=root/'slot-repair-backups'/geo.sha(root/'spec.json')[:16]
        backup.mkdir(parents=True,exist_ok=True)
        for name in ('spec.json','footage-manifest.json'):
            if not (backup/name).exists():shutil.copy2(root/name,backup/name)
        original=dict(req);spec['footage_requirements'][index]=candidate
        row['geography']=evidence
        old_review=row.pop('visual_geography_review',None)
        changes.append({'slot':index+1,'original':original,'revised':candidate,
                        'reason':'Camera style is not stated in narration or displayed copy; same place and real subject remain mandatory.',
                        'media_sha256':row['sha256'],'original_review':old_review,'backup':str(backup)})
    if changes:
        spec.setdefault('camera_style_repairs',[]).extend(changes)
        (root/'spec.json').write_text(json.dumps({k:v for k,v in spec.items() if not callable(v)},ensure_ascii=False,indent=2),encoding='utf-8')
        (root/'footage-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    return changes
