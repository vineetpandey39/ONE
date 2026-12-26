"""Measured ASR groups and shaped transparent gold-marker tiles; no invented subword times."""
import unicodedata
from difflib import SequenceMatcher
from html import escape
from .core import read,write,digest,Blocked
from .shorts_lyrics import BASE_GLYPH_CSS,ACTIVE_GLYPH_CSS,LYRIC_STYLE_VERSION

def norm(s):return ''.join(c for c in unicodedata.normalize('NFC',s) if unicodedata.category(c)[0] in 'LMN')

def align_groups(text,observed):
    words=text.split();n=len(words);m=len(observed);memo={}
    def solve(i,j):
        if i==n and j==m:return (0,[])
        if (i,j) in memo:return memo[i,j]
        choices=[]
        if i<n:
            score,tail=solve(i+1,j);choices.append((score-.9,tail))
        if j<m:
            score,tail=solve(i,j+1);choices.append((score-.5,tail))
        for a in range(1,min(3,n-i)+1):
            for b in range(1,min(3,m-j)+1):
                similarity=SequenceMatcher(None,norm(''.join(words[i:i+a])),norm(''.join(w['word'] for w in observed[j:j+b]))).ratio()
                if similarity<.45:continue
                score,tail=solve(i+a,j+b)
                row={'indices':list(range(i,i+a)),'start':float(observed[j]['start']),'end':float(observed[j+b-1]['end']),
                     'observed':' '.join(w['word'] for w in observed[j:j+b]),'similarity':round(similarity,3),
                     'internal_boundaries':'unresolved_group' if a>1 else 'single_authored_word'}
                choices.append((score+similarity*a-.04*(a+b-2),[row,*tail]))
        answer=max(choices,key=lambda item:item[0]) if choices else (-10,[]);memo[i,j]=answer;return answer
    return solve(0,0)[1]

def marker_markup(text,indices,*,role="long"):
    if role not in ("long","short"):raise ValueError("Unknown lyric tile role")
    spans=' '.join('<span class="word '+('active' if i in indices else '')+'">'+escape(w)+'</span>' for i,w in enumerate(text.split()))
    return ('<html lang="hi"><meta charset="utf-8"><style>*{box-sizing:border-box}html,body{margin:0;background:transparent}#tile{width:1440px;height:180px;display:flex;gap:8px;align-items:center;justify-content:center;font:900 99px/1.4 "Nirmala UI";color:#fff6db;white-space:nowrap;BASE_GLYPH_CSS}.word{display:inline-block;padding:0 9px;border-radius:12px}.active{background:#f7ce64;color:#08121f;ACTIVE_GLYPH_CSSbox-shadow:0 0 0 2px #ffe4a599}</style><div id="tile">'+spans+'</div></html>').replace('font:900 99px','font:900 99px' if role=='short' else 'font:800 88px').replace('color:#08121f','color:#08121f' if role=='short' else 'color:#14233b').replace('BASE_GLYPH_CSS',BASE_GLYPH_CSS if role=='short' else 'text-shadow:0 3px 5px #071627,0 0 3px #071627;').replace('ACTIVE_GLYPH_CSS',ACTIVE_GLYPH_CSS if role=='short' else 'text-shadow:none;')


def fit_marker_line(tile):
    # Fit the authored line before rasterizing any active-word variant.
    return tile.evaluate('''tile => {
        const base = parseFloat(getComputedStyle(tile).fontSize);
        const inner = tile.getBoundingClientRect();
        const fits = () => [...tile.children].every(word => {
            const bounds = word.getBoundingClientRect();
            return bounds.left >= inner.left + 12 && bounds.right <= inner.right - 12;
        });
        for (let size = base; size >= 56; size -= 2) {
            tile.style.fontSize = size + 'px';
            if (fits()) return true;
        }
        return false;
    }''')

def activate_prepared(root):
    """Enable the real consumer only after every existing measured tile is fresh."""
    from pathlib import Path
    from .core import selected_music,artifact
    root=Path(root);atlas=read(root/'edit/v2/word-marker-atlas.json');cues=read(root/'lyrics-cues.json')
    expected={'audio_sha256':digest(selected_music(root)),'master_sha256':digest(root/'audio/master.wav'),'cue_sha256':digest(root/'lyrics-cues.json'),'transcript_sha256':digest(root/'audio/local-transcript.json')}
    if atlas.get('status')!='MEASURED_WORD_MARKER_READY' or any(atlas.get(k)!=v for k,v in expected.items()):raise Blocked('Measured word-marker source binding stale')
    if len(atlas.get('cues',[]))!=len(cues) or not atlas.get('tiles'):raise Blocked('Complete measured marker cues/tiles required')
    for actual,cue in zip(atlas['cues'],cues):
        if any(actual.get(k)!=cue.get(k) for k in ('text','start','end')):raise Blocked('Marker cue order or clock changed')
    for tile in atlas['tiles']:
        for filekey,hashkey in [('file','sha256'),('short_file','short_sha256')]:
            if not tile.get(filekey) or digest(artifact(root,tile[filekey]))!=tile.get(hashkey):raise Blocked('Measured marker glyph tile changed')
    mission=read(root/'mission.json');mission['word_highlighter_required']=True;write(root/'mission.json',mission)
    result={'status':'MEASURED_WORD_MARKER_CONSUMER_ENABLED','atlas_sha256':digest(root/'edit/v2/word-marker-atlas.json'),'cue_sha256':expected['cue_sha256'],'word_highlighter_required':True,'tiles':len(atlas['tiles']),'new_provider_requests':0}
    write(root/'qa/word-marker-consumer-admission.json',result);return result

def prepare(root,payload=None):
    if (payload or {}).get("activate_existing_bound_atlas") is True:return activate_prepared(root)
    from .render import cards_module
    m=read(root/'mission.json');source=read(root/'audio/local-transcript.json');cues=read(root/'lyrics-cues.json')
    from .core import selected_music
    audio=selected_music(root)
    if source['audio_sha256']!=digest(audio):raise Blocked('Word transcript audio changed')
    raw=[w for s in source['segments'] for w in s.get('words',[]) if norm(w['word'])]
    effective=None
    diag=root/'qa/caption-alignment-diagnostic.json'
    if diag.is_file() and read(diag).get('effective_word_timing_path'):
        from .short_opening import evidence
        effective=evidence(root,audio,cues)['effective_rows']
    rows=[];variants={}
    for occurrence,cue in enumerate(cues):
        observed=[w for w in raw if float(w['end'])>cue['start']+.005 and float(w['start'])<cue['end']-.005]
        groups=([dict(g) for g in effective[occurrence]['word_groups']] if effective else align_groups(cue['text'],observed))
        for g in groups:
            g['start']=max(cue['start'],g['start']);g['end']=min(cue['end'],g['end'])
            g['key']=cue['text']+'::'+','.join(map(str,g['indices']))
            variants[g['key']]=(cue['text'],g['indices'])
        key=cue['text']+'::base';variants[key]=(cue['text'],[])
        rows.append({**cue,'groups':groups,'base_key':key,'unresolved_authored_indices':sorted(set(range(len(cue['text'].split())))-{i for g in groups for i in g['indices']})})
    tiles=[]
    with cards_module(read(root/'config.json')).CardRenderer() as renderer:
        p=renderer.page
        for number,(key,(text,indices)) in enumerate(variants.items()):
            entry={'key':key}
            for role,suffix in (('long',''),('short','-short')):
                p.set_content(marker_markup(text,indices,role=role));p.evaluate('document.fonts.ready')
                tile=p.locator('#tile')
                if not fit_marker_line(tile):raise Blocked('Gold marker line cannot fit at the minimum readable size')
                path=root/f'edit/v2/word-marker-atlas/{number:03}{suffix}.png';path.parent.mkdir(parents=True,exist_ok=True)
                p.locator('#tile').screenshot(path=str(path),omit_background=True)
                entry.update({'file' if role=='long' else 'short_file':str(path.relative_to(root)), 'sha256' if role=='long' else 'short_sha256':digest(path)})
            tiles.append(entry)
    result={'status':'MEASURED_WORD_MARKER_READY','audio_sha256':source['audio_sha256'],'master_sha256':digest(root/'audio/master.wav'),
        'transcript_sha256':digest(root/'audio/local-transcript.json'),'cue_sha256':digest(root/'lyrics-cues.json'),
        'timing_source':read(diag)['status'] if effective else 'actual local ASR word/group boundaries, no proportional interpolation','pronunciation_certification':False,
        'unresolved_policy':'Group merged ASR tokens together; unmatched authored words retain base text without fabricated marker times',
        'short_lyric_style_version':LYRIC_STYLE_VERSION,'cues':rows,'tiles':tiles,'transparent_background':True,'gold_marker':True,'black_panel':False}
    write(root/'edit/v2/word-marker-atlas.json',result);activate_prepared(root)
    return {'status':result['status'],'consumer_enabled':True,'lines':len(rows),'tiles':len(tiles),
        'unmatched_words':sum(len(r['unresolved_authored_indices']) for r in rows),'new_provider_requests':0}
