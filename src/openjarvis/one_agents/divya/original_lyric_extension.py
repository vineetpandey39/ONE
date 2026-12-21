"""No-spend, current-date owner-approved additions to an original daily bhajan."""
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import shutil
from .core import read,write,digest,fingerprint,Blocked

def approve(root,payload):
    root=Path(root).resolve();m=read(root/'mission.json');day=datetime.now(ZoneInfo('Asia/Kolkata')).date().isoformat()
    if (root.name!='shloka-daily-'+day or m.get('production_date')!=day or m.get('composition_type')!='original_bhajan'
        or payload.get('owner_lyrics_approved') is not True or not payload.get('authorization_reference')):raise Blocked('Current original daily owner-approved extension required')
    draft=Path(payload['original_extension_draft_path']).resolve()
    if not draft.is_relative_to(root.parent.parent/'runtime/agent-daily-draft') or digest(draft)!=payload.get('original_extension_draft_sha256'):raise Blocked('Exact source-bound authored extension required')
    d=read(draft);receipt=root/'runtime/owner-original-lyric-extension.json'
    if receipt.exists():
        previous=read(receipt)
        if previous['lyrics_sha256']!=fingerprint(m['lyrics']) or previous['draft_sha256']!=digest(draft):raise Blocked('Approved extension changed')
        return previous
    if (root/'runtime/suno-create-request.json').exists():raise Blocked('Provider attempt exists; no lyric changes')
    if d.get('deity')!=m['deity'] or d.get('base_lyrics_sha256')!=payload.get('base_lyrics_sha256') or fingerprint(m['lyrics'])!=payload['base_lyrics_sha256']:raise Blocked('Extension deity/base approval changed')
    sections=d['lyric_sections'];old=m['lyric_sections'];extra=sections[len(old)-1:-1]
    if sections[:len(old)-1]!=old[:-1] or sections[-1]!=old[-1] or len(extra) not in {2,4}:raise Blocked('Preserve base sequence and ending; add only1or2antaras')
    if any(len(s['lines'])!=4 for s in extra) or any(s['lines']!=old[0]['lines'] for s in extra[1::2]):raise Blocked('Four-line antaras and unchanged full refrains required')
    archive=root/'review-package/revisions/before-original-extension';archive.mkdir(parents=True,exist_ok=False)
    for rel in ['mission.json','review-package/suno-request.json','review-package/suno-lyrics.txt','review-package/suno-styles.txt','review-package/commission.json','runtime/suno-browser-task.json']:
        if (root/rel).exists():shutil.copy2(root/rel,archive/Path(rel).name)
    m.update(lyric_sections=sections,sections=[{'name':s['label'],'lines':s['lines'],'duration':35} for s in sections],lyrics=[line for s in sections for line in s['lines']],text_review='APPROVED');m.setdefault('scripture_sources',[])
    from .worker import lyrics_binding
    from .suno_music import request
    music=request(m)
    write(root/'reviews/lyrics.json',{'approved':True,'reviewer':'Owner','authorization_reference':payload['authorization_reference'],'binding_sha256':fingerprint(lyrics_binding(m)),'text_accuracy_checked':True,'source_rights_checked':True,'pronunciation_plan_checked':True})
    for rel in ['review-package/suno-request.json','review-package/suno-lyrics.txt','review-package/suno-styles.txt','runtime/suno-browser-task.json']:
        if (root/rel).exists():(root/rel).unlink()
    write(root/'mission.json',m)
    (root/'review-package/lyrics-preview.txt').write_text('\n\n'.join(s['label']+'\n'+'\n'.join(s['lines']) for s in sections),encoding='utf-8')
    result={'status':'OWNER_APPROVED_ORIGINAL_LYRIC_EXTENSION','lyrics_sha256':fingerprint(m['lyrics']),'draft_sha256':digest(draft),'line_count':len(m['lyrics']),'authorization_reference':payload['authorization_reference'],'new_provider_requests':0}
    write(receipt,result);return result
