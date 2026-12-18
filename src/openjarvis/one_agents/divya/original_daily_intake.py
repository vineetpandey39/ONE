"""No-spend intake of an exact RAAG-authored daily original lyric draft."""
from pathlib import Path
from datetime import date,datetime
from zoneinfo import ZoneInfo
from .core import read,write,digest,fingerprint,Blocked

def prepare(payload,*,policy_path=None,today=None):
    from .autonomy import load_policy
    from .daily import create_daily_mission
    from .songwriting import commission_fields,validate_original_song
    from .suno_music import request
    p=load_policy(policy_path);day=date.fromisoformat(payload['production_date']);root=Path(payload['root']).resolve()
    if (payload.get('manual_preproduction_authorized') is not True or day!=(today or datetime.now(ZoneInfo('Asia/Kolkata')).date())
        or payload.get('channel_id')!=p['channel_id'] or root!=Path(p['output_root']).resolve()/('shloka-daily-'+day.isoformat())):raise Blocked('Exact today/channel/no-spend daily scope required')
    draftpath=Path(payload['draft_path']).resolve()
    if not draftpath.is_relative_to(root.parent.parent/'runtime/agent-daily-draft') or digest(draftpath)!=payload.get('draft_sha256'):raise Blocked('Exact agent-authored draft source/hash required')
    draft=read(draftpath)
    if draft['deity']!=payload['deity']:raise Blocked('Draft deity differs from selected topic')
    if (root/'mission.json').exists():
        existing=read(root/'runtime/original-lyric-intake.json')
        if existing['draft_sha256']!=digest(draftpath):raise Blocked('Existing mission differs; preserve current run')
        return existing
    m={};sections=draft.get('lyric_sections') or [{'label':s['name'],'lines':s['lines']} for s in draft['sections']]
    m.update(title=draft['title'],display_title=draft['display_title'],deity=draft['deity'],composition_type='original_bhajan',
        text_origin='Original Hindi devotional lyrics authored by RAAG; not a scripture quotation',lyrics=[x for s in sections for x in s['lines']],lyric_sections=sections,
        sections=[{'name':s['label'],'lines':s['lines'],'duration':35} for s in sections],songwriting_review=draft['songwriting_review'],
        songwriting=commission_fields(addressee='माँ लक्ष्मी',central_emotion=draft['songwriting']['main_emotion'],main_idea=draft['display_title'],emotional_arc=[x.strip() for x in draft['songwriting']['arc'].split(';')],hook_lines=sections[0]['lines']),
        music_provider='suno',music_model='v6',text_review='PENDING',pronunciation_review='PENDING',public_publish_authorized=False,upload_authorized=False,
        suno_style_prompt='Original Hindi Maa Lakshmi devotional bhajan, natural clear average-paced singing,84 BPM gentle keherwa. Warm expressive solo voice, harmonium, tanpura, soft tabla, bansuri. Sing every supplied word in order with complete phrases, no ad-libs. Brief music-only pauses between completed antaras; smooth resolved ending. Production directions are not sung lyrics.')
    audit=validate_original_song(m)
    create_daily_mission(root,day=day,deity=draft['deity'])
    base=read(root/'mission.json');base.update(m);m=base;write(root/'mission.json',m)
    write(root/'review-package/music-request.json',request(m))
    preview='\n\n'.join(s['label']+'\n'+'\n'.join(s['lines']) for s in sections)
    (root/'review-package/lyrics-preview.txt').write_text(preview,encoding='utf-8')
    write(root/'review-package/commission.json',{'lyrics_review':'PENDING','paid_attempts_authorized':0,'maximum_suno_credits':0,'automatic_paid_retry':False,'publish':False})
    result={'status':'LYRICS_REVIEW_PENDING','root':str(root),'mission_id':m['mission_id'],'lyrics_sha256':fingerprint(m['lyrics']),'draft_sha256':digest(draftpath),'draft_author':'RAAG','structure_audit':audit,'new_provider_requests':0,'lyrics_preview':str(root/'review-package/lyrics-preview.txt')}
    write(root/'runtime/original-lyric-intake.json',result);return result
