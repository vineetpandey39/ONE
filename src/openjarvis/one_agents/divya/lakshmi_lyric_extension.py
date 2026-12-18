"""The owner's fixed18December three-antara extension before provider spend."""
from pathlib import Path
import shutil
from .core import read,write,digest,fingerprint,Blocked

def approve(root,payload):
    root=Path(root).resolve();m=read(root/'mission.json');receipt=root/'runtime/owner-lakshmi-extension.json'
    if m.get('production_date')!='2026-12-18' or m.get('deity')!='Lakshmi' or payload.get('owner_lyrics_approved') is not True or not payload.get('authorization_reference'):raise Blocked('Exact owner-approved18DecemberLakshmi extension required')
    if receipt.exists():
        if read(receipt)['lyrics_sha256']!=fingerprint(m['lyrics']):raise Blocked('Approved extension changed')
        return read(receipt)
    draft=Path(payload['extension_draft_path']).resolve()
    if not draft.is_relative_to(root.parent.parent/'runtime/agent-daily-draft') or digest(draft)!=payload.get('extension_draft_sha256'):raise Blocked('Exact authored extension draft required')
    d=read(draft);sections=d['lyric_sections'];archive=root/'review-package/revisions/before-lakshmi-extension'
    base=m
    if len(m['lyrics'])==54 and (archive/'mission.json').is_file():
        if m['lyrics']!=[line for s in sections for line in s['lines']]:raise Blocked('Partial extension differs from authored draft')
        base=read(archive/'mission.json')
    old=base['lyric_sections']
    if fingerprint(base['lyrics'])!=payload.get('base_lyrics_sha256') or d['base_lyrics_sha256']!=payload['base_lyrics_sha256']:raise Blocked('Base lyric approval changed')
    if len(base['lyrics'])!=30 or sections[:len(old)-1]!=old[:-1] or sections[-1]!=old[-1]:raise Blocked('Existing30line sequence must be preserved')
    additions=sections[len(old)-1:-1]
    if len(additions)!=6 or any(len(s['lines'])!=4 for s in additions) or any(s['lines']!=old[0]['lines'] for s in additions[1::2]):raise Blocked('Three four-line antaras and unchanged full refrains required')
    if (root/'runtime/suno-create-request.json').exists():raise Blocked('Existing provider request; never change paid lyrics')
    resume=archive.exists();archive.mkdir(parents=True,exist_ok=True)
    for rel in ['mission.json','review-package/suno-request.json','review-package/suno-lyrics.txt','review-package/suno-styles.txt','runtime/suno-browser-task.json']:
        if not resume and (root/rel).exists():shutil.copy2(root/rel,archive/Path(rel).name)
    m.update(lyric_sections=sections,sections=[{'name':s['label'],'lines':s['lines'],'duration':35} for s in sections],lyrics=[line for s in sections for line in s['lines']],text_review='APPROVED',
        suno_style_prompt='Original Hindi Maa Lakshmi devotional bhajan, warm clear consistent male solo lead, average natural84BPM steady gentle keherwa. Harmonium, tanpura, soft tabla and light bansuri. Complete clear Hindi words with natural breathing, compact melodic phrases, no rushed syllables or excessively stretched vowels. Maintain one voice, key and musical groove throughout. Short music-only harmonium/bansuri responses between completed antaras; underlying music flows continuously. Sing every supplied occurrence in order, no extra words or adlibs. Gently resolve the final sung line, then a smooth instrumental outro and natural ending.')
    assert len(m['lyrics'])==54
    m.setdefault('scripture_sources',[])
    write(root/'mission.json',m)
    from .worker import lyrics_binding
    write(root/'reviews/lyrics.json',{'approved':True,'reviewer':'Owner','authorization_reference':payload['authorization_reference'],'binding_sha256':fingerprint(lyrics_binding(m)),'text_accuracy_checked':True,'source_rights_checked':True,'pronunciation_plan_checked':True})
    for rel in ['review-package/suno-request.json','review-package/suno-lyrics.txt','review-package/suno-styles.txt','runtime/suno-browser-task.json']:
        if (root/rel).exists():(root/rel).unlink()
    (root/'review-package/lyrics-preview.txt').write_text('\n\n'.join(s['label']+'\n'+'\n'.join(s['lines']) for s in sections),encoding='utf-8')
    result={'status':'OWNER_APPROVED_LAKSHMI_EXTENSION','lyrics_sha256':fingerprint(m['lyrics']),'line_count':54,'draft_sha256':digest(draft),'authorization_reference':payload['authorization_reference'],'new_provider_requests':0}
    write(receipt,result);return result
