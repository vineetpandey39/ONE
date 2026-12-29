"""Vocal-first devotional edits. Measured cues are evidence, not certification."""
import math
import unicodedata
from .core import Blocked, read, write, digest

POLICY = 'audio_opening_v3'
from .short_opening import opening, safe_start, rank, first_word, evidence, VERSION, gate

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
        if not 6<=len(text)<=100 or any(len(line)>30 for line in text.splitlines()) or 'PART ' in text.upper():
            raise Blocked('Retention hook copy is missing, too long, or uses a PART label')
    return hooks

def validate_cut(cut, cues, beats, duration, *, maximum_tail_seconds=1.):
    start,end=float(cut['start']),float(cut['end'])
    if not all(math.isfinite(x) for x in (start,end,duration)) or not 0<=start<end<=duration:
        raise Blocked('Invalid Short bounds')
    if not 15<=end-start<=60:
        raise Blocked('Short must span 15–60 seconds')
    selected=[c for c in cues if c['end']>start and c['start']<end]
    if not selected or any(c['start']<start-0.001 or c['end']>end+0.001 for c in selected):
        raise Blocked('Short cuts through a sung caption/phrase')
    if selected[0]['start']-start>.5:
        raise Blocked('Vocals and caption must begin within half a second')
    if end-selected[-1]['end']>maximum_tail_seconds:
        raise Blocked('Instrumental tail exceeds the allowed limit')
    if not selected[-1]['text'].rstrip().endswith(('।','॥','.','!','?')):
        raise Blocked('Short must finish a complete lyrical sentence')
    if any(b['start']-a['end']>3 for a,b in zip(selected,selected[1:])):
        raise Blocked('Long instrumental gap inside Short')
    if not beats or (not cut.get('phrase_boundary_end') and min(abs(end-b) for b in beats)>.10):
        raise Blocked('Cut must use a measured musical/complete-phrase end')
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


def _section_role(section):
    name=str(section.get('name') or section.get('label') or '').casefold()
    if any(x in name for x in ('अंतरा','antara','verse')):return 'antara'
    if any(x in name for x in ('मुखड़ा','मुखड़ा','mukhda','chorus')):return 'mukhda'
    return None

def _has_pair_roles(sections):return {'antara','mukhda'}<={_section_role(s) for s in sections or []}

def _resolved_refrain(cut,indices,cues,sections):
    """Opt-in editorial close for a sub-15s refrain followed by a repeated prayer."""
    if not cut.get("include_closing_couplet") or len(sections or [])<2:
        return False
    chorus,outro=sections[-2:]
    lines=outro.get("lines",[])
    if (_section_role(chorus)!="mukhda" or len(chorus["lines"])!=4
            or str(outro.get("name","")).casefold() not in ("समापन","outro","closing")
            or len(lines)<4 or lines[0]!=lines[2] or not lines[1].rstrip().endswith(("।","॥","!","?","."))):
        return False
    first=len(cues)-len(lines)-4
    return (first>=0 and indices==list(range(first,first+6))
            and cues[first+3]["end"]-cues[first]["start"]<15
            and cues[first+5]["end"]<=cut["end"]<=cues[first+6]["start"])


def _cut_role(cut,cues,sections):
    indices=[i for i,c in enumerate(cues) if c['end']>cut['start'] and c['start']<cut['end']];cursor=0
    if _resolved_refrain(cut,indices,cues,sections):return "mukhda"
    for section in sections or []:
        end=cursor+len(section.get('lines',[]))
        if indices==list(range(cursor,end)):return _section_role(section)
        cursor=end
    return None

def _pair_roles(cuts,cues,sections,raise_error=True):
    # Keep traditional/non-bhajan section layouts intact. Named original bhajans
    # must contain exactly one whole Antara and one whole returning Mukhda.
    ok=not _has_pair_roles(sections) or sorted([_cut_role(c,cues,sections) or '' for c in cuts])==['antara','mukhda']
    if not ok and raise_error:raise Blocked('Original bhajan Shorts require one complete Antara and one complete Mukhda, not two verses or combined sections')
    return ok

def select_cuts(cues, beats, duration, count=2, sections=None, *, opening_evidence=None, opening_gate=True, pcm=None, diagnostics=None):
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
    if opening_gate and opening_evidence is None:raise Blocked('Source-bound ASR audio opening evidence required')
    candidates=[]
    for i,first in enumerate(cues):
        if section_starts is not None and i not in section_starts:continue
        # Never start halfway through a sentence merely because a caption changed.
        if i and not cues[i-1]['text'].rstrip().endswith(('।','॥','.','!','?')):
            continue
        if opening_gate:
            try:start,start_method=safe_start(first_word(first,opening_evidence),pcm)
            except Blocked as exc:
                if diagnostics is not None:diagnostics.append({'cue_index':i,'eligible':False,'reason':str(exc)})
                continue
        else:
            starts=[b for b in beats if first['start']-1<=b<=first['start']]
            if not starts:continue
            start=max(starts);start_method='legacy structural test only'

        for j,last in enumerate(cues[i:],i):
            if section_ends is not None and j not in section_ends:continue
            next_vocal=cues[j+1]['start'] if j+1<len(cues) else duration
            ends=[b for b in beats if last['end']<=b<=min(last['end']+1,next_vocal,duration) and b-start>=15]
            if opening_gate:
                fallback=max(start+15,last['end']+.15)
                if not ends and fallback<=min(last['end']+1,next_vocal,duration):ends=[fallback]
            if not ends:continue
            cut={'start':start,'end':min(ends)}
            if opening_gate:cut.update(phrase_boundary_end=True,start_alignment=start_method)

            try:qa=validate_cut(cut,cues,beats,duration)
            except Blocked:continue
            if opening_gate:
                try:report=opening(cut,cues,opening_evidence)
                except Blocked as exc:
                    if diagnostics is not None:diagnostics.append({'cue_index':i,'eligible':False,'reason':str(exc)})
                    continue
                if diagnostics is not None:diagnostics.append({'cue_index':i,'end_cue_index':j,'cut':cut,'opening':report})
                if not report['eligible']:continue
                section_name=next((s.get('name',s.get('id','')) for s in sections or [] if first['text'] in s.get('lines',[])),'')
                cut['audio_opening']=report
                score=(*rank(report,section_name),abs((cut['end']-start)-30))
            else:score=(abs((cut['end']-start)-30),)
            candidates.append((score,start,{**cut,'qa':qa},_lyric_words(cut,cues)))
    candidates.sort(key=lambda x:(x[0],x[1]))

    def choose(offset, selected):
        if len(selected)==count:
            if count==2 and sections and not _pair_roles([x[2] for x in selected],cues,sections,raise_error=False):return None
            return selected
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
        raise Blocked('Not enough lyrically diverse, complete Antara and Mukhda sections in the approved recording; review measured same-source rest trimming or modest pitch-preserving Short-only tempo. New Short music generation is prohibited')
    chosen=[candidate[2] for candidate in selected]
    result=[]
    for i,cut in enumerate(sorted(chosen,key=lambda c:(_cut_role(c,cues,sections)!='antara',c['start']) if _has_pair_roles(sections) else (c['start'],)),1):
        item=dict(cut,id=f'short-{i:02}',
                  rationale=('Distinct whole sections, source-bound compact audio opening, safe pre-word lead' if sections else
                             'Distinct complete sentences and measured phrase boundary'))
        if sections:item['complete_lyrical_sections']=True
        item['hook_overlays']=retention_hook_copy(item,cues)
        validate_retention_hooks(item)
        result.append(item)
    return result

def validate_pair_sections(cuts,cues,sections,*,allow_final_resolution=False):
    """Derive whole-section and pair invariants again at render time."""
    if len(cuts)!=2 or not sections or [line for s in sections for line in s.get('lines',[])]!=[c['text'] for c in cues]:
        raise Blocked('Two cuts and complete authoritative section alignment required')
    boundaries={0};cursor=0
    for section in sections:
        cursor+=len(section.get('lines',[]));boundaries.add(cursor)
    for cut in cuts:
        indices=[i for i,c in enumerate(cues) if c['end']>cut['start'] and c['start']<cut['end']]
        if not indices or indices[0] not in boundaries or (indices[-1]+1 not in boundaries and not _resolved_refrain(cut,indices,cues,sections)):
            raise Blocked('Short cuts a whole lyrical section')
        if any(cues[i]['start']<cut['start']-.001 or cues[i]['end']>cut['end']+.001 for i in indices):
            raise Blocked('Short cuts a measured sung phrase')
    a,b=cuts
    if ((a['start']<b['end'] and b['start']<a['end']) or _same_lyrics(_lyric_words(a,cues),_lyric_words(b,cues))):
        raise Blocked('Short pair overlaps or repeats the same lyrics')
    roles=[_cut_role(c,cues,sections) for c in cuts]
    if allow_final_resolution is True and roles[1] is None and len(sections)>=2:
        final=sections[-1];name=str(final.get('name') or final.get('label') or '').casefold()
        is_resolution=any(x in name for x in ('समापन','samapan','closing','outro'))
        if (_section_role(sections[-2])=='mukhda' and len(sections[-2].get('lines',[]))==4
                and is_resolution and len(final.get('lines',[]))==2):
            expected=list(range(len(cues)-6,len(cues)))
            actual=[i for i,c in enumerate(cues) if c['end']>cuts[1]['start'] and c['start']<cuts[1]['end']]
            if actual==expected:roles[1]='mukhda'
    if _has_pair_roles(sections) and sorted(r or '' for r in roles)!=['antara','mukhda']:
        raise Blocked('Original bhajan Shorts require one complete Antara and one complete Mukhda, not two verses or combined sections')
    if _has_pair_roles(sections) and roles!=['antara','mukhda']:raise Blocked('Short1 must be the complete Antara; Short2 must be the complete Mukhda')
    return True


def selection_binding(root):
    from .core import fingerprint
    m=read(root/'mission.json')
    exception=root/'reviews/today-short-cadence-owner-exception.json'
    return fingerprint({'sections':m.get('sections'),'reviewed_short_windows':m.get('reviewed_short_windows'),'owner_exception_sha256':digest(exception) if exception.is_file() else None})


def plan(root, *, preview=False):
    from .render import _probe
    from .core import selected_music
    audio=selected_music(root)
    beatpath=root/'edit/v2/beat-map.json'
    beatmap=read(beatpath);cues=read(root/'edit/v2/caption-cues.json')
    if beatmap.get('source_sha256')!=digest(audio):
        raise Blocked('Beat map belongs to different audio')
    duration=float(_probe(audio)['format']['duration'])
    mission=read(root/'mission.json')
    hold=active_review(root)
    if hold and not preview:raise Blocked('Unchanged source remains on Short audio-opening review hold; no automatic retry')
    try:ev=evidence(root,audio,cues)
    except (Blocked,FileNotFoundError,KeyError,ValueError,TypeError) as exc:
        ev={'audio_sha256':digest(audio),
            'transcript_sha256':digest(root/'audio/local-transcript.json') if (root/'audio/local-transcript.json').is_file() else None,
            'diagnostic_sha256':digest(root/'qa/caption-alignment-diagnostic.json') if (root/'qa/caption-alignment-diagnostic.json').is_file() else None}
        return _review(root,beatmap,ev,[],preview,'Measured source-bound opening timing unavailable: '+str(exc))
    diagnostics=[]
    # Decode existing source read-only once. No synthesis, speed change or saved download.
    import subprocess,numpy as np
    decoded=subprocess.run(['ffmpeg','-v','error','-i',str(audio),'-f','s16le','-ar','16000','-ac','1','-'],capture_output=True,check=True).stdout
    pcm=np.frombuffer(decoded,dtype='<i2')
    windows=mission.get('reviewed_short_windows')
    if windows:
        if len(windows)!=2:return _review(root,beatmap,ev,[],preview,'Exactly two source-reviewed Short windows required')
        boundaries={0};cursor=0
        for section in mission['sections']:
            cursor+=len(section['lines']);boundaries.add(cursor)
        shorts=[]
        for number,window in enumerate(windows,1):
            cut={'id':f'short-{number:02}','start':float(window['start']),'end':float(window['end']),'phrase_boundary_end':True}
            if number==2 and window.get("include_closing_couplet") is True:
                cut["include_closing_couplet"]=True
            try:qa=validate_cut(cut,cues,beatmap['beats'],duration)
            except Blocked as exc:return _review(root,beatmap,ev,[],preview,str(exc))
            indices=[i for i,c in enumerate(cues) if c['end']>cut['start'] and c['start']<cut['end']]
            if not indices or indices[0] not in boundaries or (indices[-1]+1 not in boundaries and not _resolved_refrain(cut,indices,cues,mission['sections'])):return _review(root,beatmap,ev,[],preview,'Reviewed Short cuts a complete lyrical section')
            try:decision=gate(root,cut,cues,ev);report=decision['opening']
            except Blocked as exc:return _review(root,beatmap,ev,[],preview,str(exc))
            if not decision['allowed']:
                return _review(root,beatmap,ev,diagnostics+[{'cut':cut,'opening':report}],preview,'Reviewed manual window fails the same audio opening gate')
            cut['audio_opening']=report
            cut['audio_opening_gate']=decision
            if decision['status']=='OWNER_DIRECTED_SAME_SOURCE_CADENCE_EXCEPTION':qa.update(status=decision['status'],v3_pass_claimed=False)
            cut.update(qa=qa,complete_lyrical_sections=True,rationale='Source-reviewed complete verse and returning chorus, continuous approved song',hook_overlays=window.get('hook_overlays') or retention_hook_copy(cut,cues))
            validate_retention_hooks(cut);shorts.append(cut)
        if (shorts[0]['start']<shorts[1]['end'] and shorts[1]['start']<shorts[0]['end']) or _same_lyrics(_lyric_words(shorts[0],cues),_lyric_words(shorts[1],cues)):
            return _review(root,beatmap,ev,[],preview,'Reviewed manual windows overlap or repeat the same lyrics; two diverse sections required')
    else:
        try:shorts=select_cuts(cues,beatmap['beats'],duration,sections=mission.get('sections'),opening_evidence=ev,pcm=pcm,diagnostics=diagnostics)
        except Blocked as exc:return _review(root,beatmap,ev,diagnostics,preview,str(exc))
    from .devotional_hooks import resolve
    for cut in shorts:cut['hook_overlays']=resolve(root,cut,cues)
    try:validate_pair_sections(shorts,cues,mission.get('sections'))
    except Blocked as exc:return _review(root,beatmap,ev,diagnostics,preview,str(exc))
    result={**beatmap,'shorts':shorts,'shorts_policy':POLICY,'cue_sha256':digest(root/'edit/v2/caption-cues.json')}
    # Separate proposal: preserve published pilot source and its historic receipts.
    result.update(audio_opening_policy=VERSION,opening_policy_code_sha256=digest(__import__('pathlib').Path(__file__).with_name('short_opening.py')),opening_evidence={k:v for k,v in ev.items() if k not in {'words','occurrences'}})
    write(root/('qa/short-opening-preview.json' if preview else 'edit/v2/vocals-first-plan.json'),result)
    return {'status':'REVIEW_READY','policy':VERSION,'opening_policy_code_sha256':result['opening_policy_code_sha256'],'files':[str(root/('qa/short-opening-preview.json' if preview else 'edit/v2/vocals-first-plan.json'))],'shorts':shorts}


def _review(root,beatmap,ev,diagnostics,preview,reason):
    result={'status':'REVIEW_REQUIRED','policy':VERSION,'reason':reason,
            'source_sha256':ev['audio_sha256'],'transcript_sha256':ev['transcript_sha256'],'diagnostic_sha256':ev.get('diagnostic_sha256'),
            'selector_code_sha256':digest(__import__('pathlib').Path(__file__)),'selection_sha256':selection_binding(root),
            'cue_sha256':digest(root/'edit/v2/caption-cues.json'),
            'opening_policy_code_sha256':digest(__import__('pathlib').Path(__file__).with_name('short_opening.py')),
            'candidates':diagnostics,'retry_unchanged_source':False,
            'recommendation':'Use the same approved continuous Suno recording: one complete Antara then one complete Mukhda. Review only measured instrumental rest trimming and modest pitch-preserving Short-only tempo if required; no new Short music or BPM pilot, and never alter the Long song.',
            'automatic_generation_authorized':False,'long_form_unchanged':True}
    write(root/('qa/short-opening-preview.json' if preview else 'qa/short-opening-review.json'),result)
    if not preview:raise Blocked('Short opening v3 requires source review; unchanged-source retries forbidden. See qa/short-opening-review.json')
    return result


def active_review(root):
    """Source/code-bound terminal review; changing source or policy invalidates it."""
    from pathlib import Path
    from .core import selected_music
    root=Path(root);path=root/'qa/short-opening-review.json'
    if not path.is_file():return None
    hold=read(path)
    if (hold.get('policy')==VERSION and hold.get('source_sha256')==digest(selected_music(root))
        and hold.get('cue_sha256')==digest(root/'edit/v2/caption-cues.json')
        and hold.get('transcript_sha256')==(digest(root/'audio/local-transcript.json') if (root/'audio/local-transcript.json').is_file() else None)
        and hold.get('diagnostic_sha256')==(digest(root/'qa/caption-alignment-diagnostic.json') if (root/'qa/caption-alignment-diagnostic.json').is_file() else None)
        and hold.get('selection_sha256')==selection_binding(root)
        and hold.get('selector_code_sha256')==digest(Path(__file__))
        and hold.get('opening_policy_code_sha256')==digest(Path(__file__).with_name('short_opening.py'))):return hold
    return None
