"""Source-bound creative-agent hooks; no generic fallback or miracle promises."""
from .core import read, write, fingerprint, Blocked, selected_music, digest
VERSION='devotional-emotion-top-v1'
def binding(cut,cues):
    return fingerprint({'start':cut['start'],'end':cut['end'],'audio_edit_map_sha256':cut.get('audio_edit_map_sha256'),'output_duration':cut.get('output_duration'),'lyrics':[c['text'] for c in cues if c['end']>cut['start'] and c['start']<cut['end']]})
def validate(hooks):
    if len(hooks)!=2:raise Blocked('Two emotional hooks required')
    if len({' '.join(str(h.get('text','')).split()) for h in hooks})!=2:raise Blocked('Opening and followup hooks must differ')
    for hook,(a,b) in zip(hooks,[(0.,5.),(5.,10.)]):
        text=str(hook.get('text',''))
        lines=text.splitlines()
        if hook.get('start_offset')!=a or hook.get('end_offset')!=b or not 1<=len(lines)<=3 or any(not x.strip() or len(x)>30 for x in lines):raise Blocked('Hook needs 1-3 compact shaped lines and continuous ten-second coverage')
        if '🙏' not in text or any(x in text for x in ['PART ','यह पंक्ति क्यों खास','उत्तर अगली','सारे दुख खत्म','सारे दुःख खत्म','सारे दुख दूर हो जाएंगे','सारे दुःख दूर हो जाएँगे']):raise Blocked('Use specific devotional prayer, never template labels or guaranteed outcomes')
    return hooks

def resolve(root,cut,cues):
    key=binding(cut,cues);path=root/'review-package/devotional-emotion-hooks.json'
    package=read(path) if path.exists() else {}
    rows=package.get('shorts',[])
    row=next((r for r in rows if r.get('source_binding')==key),None)
    if package.get('policy')!=VERSION or package.get('audio_sha256')!=digest(selected_music(root)) or not row:
        write(root/('review-package/devotional-hook-generation-request-'+key[:16]+'.json'),{'policy':VERSION,'status':'CREATIVE_AGENT_REQUIRED','audio_sha256':digest(selected_music(root)),'retry_unchanged':False,'source_binding':key,'cut':{'id':cut.get('id'),'start':cut['start'],'end':cut['end']},'lyrics':[c['text'] for c in cues if c['end']>cut['start'] and c['start']<cut['end']],'instruction':'ChatGPT creative agent: write two distinct emotionally direct Hindi devotional top hooks, one at 0-5 and one at 5-10 seconds. Ground them in these exact lyrics and deity. Address the listener and develop a sincere prayer. Include 🙏, 1-3 lines, <=30 characters per line. No generic question template, guaranteed miracle, guilt, threats, forced watch-to-end promise. Save source-bound package devotional-emotion-hooks.json. Agent editorial review required, not owner confirmation.'})
        raise Blocked('Creative agent must fulfil devotional-hook-generation-request.json; no generic fallback or repeated unchanged retries')
    if not row.get('agent_reviewed') or not row.get('emotion') or not row.get('lyric_connection'):raise Blocked('Hook lacks source-specific creative review')
    return validate(row['hook_overlays'])
