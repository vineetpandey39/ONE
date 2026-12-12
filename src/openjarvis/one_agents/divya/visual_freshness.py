"""Reject repeated visual story briefs from this channel's published missions."""
from pathlib import Path
import re
from .core import read,write,digest,Blocked


def concept(scene):
    # Canonical identity boilerplate may be shared. The final scene direction
    # must be new; exact files are checked separately.
    prompt=str(scene.get('prompt') or '').strip().casefold()
    return re.sub(r'\s+',' ',prompt.rsplit('. ',1)[-1]).strip(' .')


def audit(root,mission):
    root=Path(root)
    prior=[]
    for path in root.parent.glob('*/mission.json'):
        previous=path.parent
        if previous==root:continue
        if not any((previous/'publishing'/name).is_file() for name in
                   ('public-release-receipt.json','manual-public-upload-receipt.json')):continue
        old=read(path)
        if old.get('channel_id')!=mission.get('channel_id'):continue
        prior.extend((previous,s) for s in old.get('scenes',[]))
    concepts={concept(s) for _,s in prior if concept(s)}
    hashes={digest(p/s['image']) for p,s in prior if (p/s['image']).is_file()}
    repeated=[s.get('id',s['image']) for s in mission['scenes'] if concept(s) in concepts
              or ((root/s['image']).is_file() and digest(root/s['image']) in hashes)]
    waiver=root/'reviews/visual-freshness-exception.json'
    allowed=False
    if waiver.is_file():
        from .core import fingerprint
        value=read(waiver)
        allowed=(value.get('owner_approved') is True and value.get('mission_id')==mission['mission_id']
                 and value.get('scene_manifest_sha256')==fingerprint(mission['scenes']))
    report={'repeated_scenes':repeated,'checked_published_scenes':len(prior),
            'ok':not repeated or allowed,'owner_exception':allowed,
            'policy':'New visual story directions and source files per published song'}
    write(root/'qa/visual-freshness.json',report)
    if not report['ok']:raise Blocked('VISUAL_FRESHNESS_REQUIRED: repeated published scene concepts; create a fresh story brief')
    return report
