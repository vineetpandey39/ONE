"""Vocal-first devotional edits. Measured cues are evidence, not certification."""
import math
import unicodedata
from .core import Blocked, read, write, digest

POLICY = 'vocals_first_retention_hooks_v2'

HOOK_RULES = (
    (('क्रोध','कड़वे बोल'), ('क्रोध कैसे शांत हो?', 'वाणी में प्रेम जगाएँ')),
    (('आज का काम','मेहनत','लगन'), ('हिम्मत कहाँ से आए?', 'सच्ची लगन का बल')),
    (('साहस','भय','डर','निर्भय'), ('साहस कैसे जागे?', 'मन का साहस जगाएँ')),
    (('सेवा','समर्पण'), ('भक्ति का असली बल?', 'सेवा का भाव जगाएँ')),
    (('भोर','शुभ कर्म'), ('दिन शुभ कैसे बने?', 'उत्तर अगली पंक्ति में')),
    (('आस','सुबह','किरण'), ('मन में आस कैसे जागे?', 'सुबह की यह प्रार्थना सुनें')),
    (('मंगल के दाता','प्रथम पुकार'), ('हर शुरुआत शुभ कैसे हो?', 'गणपति का संदेश सुनें')),
    (('विघ्न',), ('विघ्न कैसे दूर हों?', 'उत्तर अगली पंक्ति में')),
    (('संकट',), ('संकट कैसे दूर हों?', 'उत्तर अगली पंक्ति में')),
    (('बुद्धि','विवेक','ज्ञान'), ('बुद्धि कैसे जागे?', 'उत्तर इसी पंक्ति में')),
    (('परमात्मा','परमेश्वर','पारब्रह्म'), ('परमात्मा कहाँ हैं?', 'उत्तर इसी पंक्ति में')),
    (('शरण',), ('सच्ची शरण किसकी?', 'उत्तर ध्यान से सुनें')),
    (('करुणा','कृपा'), ('कृपा किसे मिलती है?', 'अगली पंक्ति ध्यान से')),
    (('दुख','दीनबन्धु','दुखहर्ता'), ('दुख कौन हरता है?', 'उत्तर इसी प्रार्थना में')),
)

def retention_hook_copy(cut, cues):
    """Create two truthful curiosity beats from words actually inside the cut."""
    inside=' '.join(c['text'] for c in cues
                    if float(c['end'])>float(cut['start']) and float(c['start'])<float(cut['end']))
    matches=[]
    for rule_index,(needles,hooks) in enumerate(HOOK_RULES):
        positions=[inside.find(word) for word in needles if word in inside]
        if positions:matches.append((min(positions),rule_index,hooks))
    pair=min(matches,key=lambda item:(item[0],item[1]))[2] if matches else (
        'यह पंक्ति क्यों खास है?', 'अगले शब्द ध्यान से सुनें')
    if pair[0]=='साहस कैसे जागे?' and {'राम','नाम'}<=_lyric_words(cut,cues):
        pair=(pair[0], 'राम नाम का सहारा')
    return [
        {'text':pair[0],'start_offset':0.0,'end_offset':5.0,'role':'curiosity'},
        {'text':pair[1],'start_offset':5.0,'end_offset':10.0,'role':'payoff_bridge'},
    ]

def validate_retention_hooks(cut):
    hooks=cut.get('hook_overlays') or []
    if len(hooks)!=2:
        raise Blocked('Every Short requires exactly two retention hook overlays')
    expected=[(0.0,5.0),(5.0,10.0)]
    for hook,(start,end) in zip(hooks,expected):
        text=str(hook.get('text') or '').strip()
        if (float(hook.get('start_offset',-1)),float(hook.get('end_offset',-1)))!=(start,end):
            raise Blocked('Retention hooks must cover the first ten seconds without a gap')
        if not 6<=len(text)<=32 or 'PART ' in text.upper():
            raise Blocked('Retention hook copy is missing, too long, or uses a PART label')
    return hooks

def validate_cut(cut, cues, beats, duration):
    start,end=float(cut['start']),float(cut['end'])
    if not all(math.isfinite(x) for x in (start,end,duration)) or not 0<=start<end<=duration:
        raise Blocked('Invalid Short bounds')
    if not 15<=end-start<=60:
        raise Blocked('Short must span 15–60 seconds')
    selected=[c for c in cues if c['end']>start and c['start']<end]
    if not selected or any(c['start']<start-0.001 or c['end']>end+0.001 for c in selected):
        raise Blocked('Short cuts through a sung caption/phrase')
    if selected[0]['start']-start>1:
        raise Blocked('Vocals and caption must begin within one second')
    if end-selected[-1]['end']>1:
        raise Blocked('Instrumental tail exceeds one second')
    if not selected[-1]['text'].rstrip().endswith(('।','॥','.','!','?')):
        raise Blocked('Short must finish a complete lyrical sentence')
    if any(b['start']-a['end']>3 for a,b in zip(selected,selected[1:])):
        raise Blocked('Long instrumental gap inside Short')
    if not beats or min(abs(start-b) for b in beats)>.10 or min(abs(end-b) for b in beats)>.10:
        raise Blocked('Cut must use measured beat boundaries')
    return {'policy':POLICY,'status':'PASS','first_vocal_seconds':round(selected[0]['start']-start,3),
            'tail_seconds':round(end-selected[-1]['end'],3),'caption_count':len(selected),
            'human_pronunciation_review':'PENDING','motion_review':'PENDING'}

def _lyric_words(cut, cues):
    # Keep Indic vowel marks; Python's \w would discard them. Punctuation,
    # whitespace and refrain repetition must not disguise the same lyric set.
    text=' '.join(c['text'] for c in cues if c['end']>cut['start'] and c['start']<cut['end'])
    normalized=unicodedata.normalize('NFC',text).casefold()
    return frozenset(''.join(ch if unicodedata.category(ch)[0] in 'LMN' else ' '
                             for ch in normalized).split())


def _same_lyrics(first, second):
    # Also reject a chorus padded with a small amount of new material.
    return not first or not second or len(first & second)/min(len(first),len(second))>=0.8


def select_cuts(cues, beats, duration, count=2, sections=None):
    if not cues or not beats:
        raise Blocked('Measured sung cues and beat map required')
    if any(not math.isfinite(float(c[k])) for c in cues for k in ('start','end')):
        raise Blocked('Non-finite cue timing')
    if any(c['end']<=c['start'] for c in cues) or any(a['end']>b['start'] for a,b in zip(cues,cues[1:])):
        raise Blocked('Cues must be ordered and non-overlapping')
    beats=sorted(set(float(b) for b in beats if math.isfinite(float(b)) and 0<=b<=duration))
    section_starts=section_ends=None
    if sections:
        if [line for s in sections for line in s.get('lines',[])] != [c['text'] for c in cues]:
            raise Blocked('Complete-section Shorts require measured cues for every authored line in order')
        section_starts=set();section_ends=set();cursor=0
        for section in sections:
            if not section.get('lines'):continue
            section_starts.add(cursor);cursor+=len(section['lines']);section_ends.add(cursor-1)
    candidates=[]
    for i,first in enumerate(cues):
        if section_starts is not None and i not in section_starts:continue
        # Never start halfway through a sentence merely because a caption changed.
        if i and not cues[i-1]['text'].rstrip().endswith(('।','॥','.','!','?')):
            continue
        starts=[b for b in beats if first['start']-1<=b<=first['start']]
        if not starts:continue
        start=max(starts)
        for j,last in enumerate(cues[i:],i):
            if section_ends is not None and j not in section_ends:continue
            ends=[b for b in beats if last['end']<=b<=last['end']+1]
            if not ends:continue
            cut={'start':start,'end':min(ends)}
            try:qa=validate_cut(cut,cues,beats,duration)
            except Blocked:continue
            candidates.append((abs((cut['end']-start)-30),start,{**cut,'qa':qa},_lyric_words(cut,cues)))
    candidates.sort(key=lambda x:(x[0],x[1]))

    def choose(offset, selected):
        if len(selected)==count:return selected
        for index in range(offset,len(candidates)):
            candidate=candidates[index]
            cut,words=candidate[2:]
            if any((cut['start']<s[2]['end'] and s[2]['start']<cut['end'])
                   or _same_lyrics(words,s[3]) for s in selected):continue
            found=choose(index+1,[*selected,candidate])
            if found is not None:return found
        return None

    selected=choose(0,[])
    if selected is None:
        raise Blocked('Not enough lyrically diverse, complete, non-overlapping vocal-first phrases; review timing manually')
    chosen=[candidate[2] for candidate in selected]
    result=[]
    for i,cut in enumerate(sorted(chosen,key=lambda c:c['start']),1):
        item=dict(cut,id=f'short-{i:02}',
                  rationale=('Distinct lyric sets, complete lyrical sections, measured beats' if sections else
                             'Distinct lyric sets, complete sung sentences, vocal entry under one second, measured beats'))
        if sections:item['complete_lyrical_sections']=True
        item['hook_overlays']=retention_hook_copy(item,cues)
        validate_retention_hooks(item)
        result.append(item)
    return result

def plan(root):
    from .render import _probe
    from .core import selected_music
    audio=selected_music(root)
    beatpath=root/'edit/v2/beat-map.json'
    beatmap=read(beatpath);cues=read(root/'edit/v2/caption-cues.json')
    if beatmap.get('source_sha256')!=digest(audio):
        raise Blocked('Beat map belongs to different audio')
    duration=float(_probe(audio)['format']['duration'])
    mission=read(root/'mission.json')
    windows=mission.get('reviewed_short_windows')
    if windows:
        if len(windows)!=2:raise Blocked('Exactly two source-reviewed Short windows required')
        boundaries={0};cursor=0
        for section in mission['sections']:
            cursor+=len(section['lines']);boundaries.add(cursor)
        shorts=[]
        for number,window in enumerate(windows,1):
            cut={'id':f'short-{number:02}','start':float(window['start']),'end':float(window['end'])}
            qa=validate_cut(cut,cues,beatmap['beats'],duration)
            indices=[i for i,c in enumerate(cues) if c['end']>cut['start'] and c['start']<cut['end']]
            if not indices or indices[0] not in boundaries or indices[-1]+1 not in boundaries:raise Blocked('Reviewed Short cuts a complete lyrical section')
            cut.update(qa=qa,complete_lyrical_sections=True,rationale='Source-reviewed complete verse and returning chorus, continuous approved song',hook_overlays=window.get('hook_overlays') or retention_hook_copy(cut,cues))
            validate_retention_hooks(cut);shorts.append(cut)
    else:
        shorts=select_cuts(cues,beatmap['beats'],duration,sections=mission.get('sections'))
    result={**beatmap,'shorts':shorts,'shorts_policy':POLICY,'cue_sha256':digest(root/'edit/v2/caption-cues.json')}
    # Separate proposal: preserve published pilot source and its historic receipts.
    write(root/'edit/v2/vocals-first-plan.json',result)
    return {'status':'REVIEW_READY','files':[str(root/'edit/v2/vocals-first-plan.json')],'shorts':shorts}
