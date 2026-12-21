"""Source-bound creative-agent hooks; no generic fallback or miracle promises."""
from .core import read, write, fingerprint, Blocked, selected_music, digest
VERSION='devotional-emotion-top-v1'
HOOK_STYLE={'version':'electric-yellow-black-outline-v4','keyword_color':'#FFFF00','keyword_font_weight':900,'keyword_glyph_stroke_px':1.2,'keyword_shadow':'3px 0 #000,-3px 0 #000,0 3px #000,0 -3px #000,3px 3px #000,-3px 3px #000,3px -3px #000,-3px -3px #000,0 5px 1px #000','keyword_background':'none','keyword_text_decoration':'none','layout':'fullbleed_scene_local_top','forbidden':['underline','marker_bar','bordered_panel','inset','blur_matte']}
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
        request_path=root/('review-package/devotional-hook-generation-request-'+key[:16]+'.json')
        write(request_path,{'policy':VERSION,'status':'CREATIVE_AGENT_REQUIRED','audio_sha256':digest(selected_music(root)),'retry_unchanged':False,'source_binding':key,'cut':{'id':cut.get('id'),'start':cut['start'],'end':cut['end']},'lyrics':[c['text'] for c in cues if c['end']>cut['start'] and c['start']<cut['end']],'style':HOOK_STYLE,'approved_scene_candidates':read(root/'mission.json').get('scenes',[]),'layout_contract':{'fullbleed_scene':{'image':'approved mission relative image path','image_sha256':'current file SHA256','center_x':0.5},'scene_layouts':[{'start_offset':'same as hook','end_offset':'same as hook','atlas_text':'exact complete hook text','y':'35-300, actual safe scenery above crown','width':'800-1000'}],'emphasis_words':'specific exact substrings of hook text','review':'Agent must inspect native full-height 9:16 crop across duration; crown/face cannot overlap top text. Select another approved headroom scene if necessary; no inset, blur matte or padding.'},'instruction':'ChatGPT creative agent: write two distinct emotionally direct Hindi devotional top hooks, one at 0-5 and one at 5-10 seconds. Ground them in these exact lyrics and deity. Address the listener and develop a sincere prayer. Include 🙏, 1-3 lines, <=30 characters per line. No generic question template, guaranteed miracle, guilt, threats, forced watch-to-end promise. Save source-bound package devotional-emotion-hooks.json. Agent editorial review required, not owner confirmation.'})
        from .hook_creative_provider import generate_hooks
        package=generate_hooks(root,cut,cues,request_path)
        row=next((r for r in package.get('shorts',[]) if r.get('source_binding')==key),None)
        if package.get('policy')!=VERSION or package.get('audio_sha256')!=digest(selected_music(root)) or not row:
            raise Blocked('Creative provider returned no current source-bound hook row; no generic fallback')
    if not row.get('agent_reviewed') or not row.get('emotion') or not row.get('lyric_connection'):raise Blocked('Hook lacks source-specific creative review')
    hooks=validate(row['hook_overlays'])
    mission=read(root/'mission.json');approved={s['image'] for s in mission.get('scenes',[])}
    from .core import artifact
    for hook in hooks:
        shot=hook.get('fullbleed_scene') or {}
        image=shot.get('image')
        if image not in approved or shot.get('image_sha256')!=digest(artifact(root,image)):
            raise Blocked('Creative hook requires a current approved headroom scene')
        layout=hook.get('scene_layouts') or []
        if not layout or layout[0].get('start_offset')!=hook['start_offset'] or layout[-1].get('end_offset')!=hook['end_offset']:
            raise Blocked('Agent must review full-bleed hook placement throughout its duration')
        previous=hook['start_offset']
        for item in layout:
            if item.get('start_offset')!=previous or item.get('end_offset',0)<=previous or item.get('atlas_text')!=hook['text'] or not 35<=item.get('y',0)<=300 or not 800<=item.get('width',0)<=1000:
                raise Blocked('Invalid top-hook layout; review real headroom instead of shrinking art')
            previous=item['end_offset']
    return hooks


def hook_tile_spec(hook):
    """Safe shaped markup and collision-free identity shared by every agent path."""
    import html,re
    text=hook['text']
    keywords=hook.get('emphasis_words') or [w for w in ('दूरी','प्रार्थना','मिठास','उलझनों','राह') if w in text]
    if not keywords or any(not isinstance(w,str) or not w or w not in text for w in keywords):
        raise Blocked('Creative agent must select real hook words for electric-yellow emphasis')
    pattern=re.compile('|'.join(re.escape(w) for w in sorted(set(keywords),key=len,reverse=True)))
    bits=[];cursor=0
    for match in pattern.finditer(text):
        bits.extend((html.escape(text[cursor:match.start()]),'<mark>'+html.escape(match.group())+'</mark>'));cursor=match.end()
    bits.append(html.escape(text[cursor:]))
    style=HOOK_STYLE
    css=('html,body{margin:0;background:transparent}#tile{width:1100px;height:'+str(110 if len(text.splitlines())==1 else 110*len(text.splitlines()))+'px;text-align:center;font:900 86px/1.2 "Nirmala UI";color:#fff7e3;-webkit-text-stroke:1px #241100;text-shadow:0 4px 4px #000;white-space:pre-line}'
         +'mark{color:'+style['keyword_color']+';background:'+style['keyword_background']+';text-decoration:'+style['keyword_text_decoration']+';font-weight:'+str(style['keyword_font_weight'])+';-webkit-text-stroke:'+str(style['keyword_glyph_stroke_px'])+'px '+style['keyword_color']+';text-shadow:'+style['keyword_shadow']+';}')
    key=fingerprint({'text':text,'keywords':keywords,'style':style,'css':css})
    return {'text':text,'html':'<html lang="hi"><meta charset="utf-8"><style>'+css+'</style><div id="tile">'+''.join(bits)+'</div></html>',
            'file':'edit/v2/caption-atlas/hook-'+key+'.png','style_sha256':fingerprint(style),'style_version':style['version']}


def build_atlas(root,shorts,page,atlas):
    """One real editorial repair on shaped overflow; fixed fonts/style, no truncation."""
    cues=read(root/'edit/v2/caption-cues.json')
    for cut in shorts:
        hooks=resolve(root,cut,cues)
        for attempt in range(2):
            specs=[];measurements=[]
            for hook in hooks:
                spec=hook_tile_spec(hook)
                page.set_content(spec['html']);page.evaluate('document.fonts.ready')
                measured=page.locator('#tile').evaluate('(el)=>({scrollWidth:el.scrollWidth,clientWidth:el.clientWidth,scrollHeight:el.scrollHeight,clientHeight:el.clientHeight,overflow:el.scrollWidth>el.clientWidth || el.scrollHeight>el.clientHeight})')
                measurements.append({'text':hook['text'],**measured});specs.append(spec)
            if any(x['overflow'] for x in measurements):
                if attempt:raise Blocked('REVIEW_REQUIRED: single editorial repair still overflows; no further provider request')
                from .hook_creative_provider import repair_shaped_overflow
                hooks=repair_shaped_overflow(root,cut,cues,hooks,measurements)
                cut['hook_overlays']=hooks
                continue
            for spec in specs:
                path=root/spec['file'];path.parent.mkdir(parents=True,exist_ok=True)
                page.set_content(spec['html']);page.evaluate('document.fonts.ready')
                page.locator('#tile').screenshot(path=str(path),omit_background=True)
                atlas[:]=[row for row in atlas if row['text']!=spec['text']]
                atlas.append({k:v for k,v in spec.items() if k!='html'} | {'sha256':digest(path),'renderer':'Chromium complex-script shaping'})
            break
    return atlas
