"""Source-bound ASR opening heuristics; not phonetic or audience certification."""
import math,re,unicodedata
from pathlib import Path
from .core import Blocked,read,digest

VERSION='audio_opening_v3'
LIMITS={'lead_target':.125,'lead_min':.10,'lead_max':.15,
        'first_line_complete':4.5,'two_lines_complete':8.5,
        'early_window':10.,'early_gap':1.1,'early_coverage':.65}

def norm(text):
    return ''.join(c for c in unicodedata.normalize('NFC',str(text)) if unicodedata.category(c)[0] in 'LMN')

def evidence(root,audio,cues):
    """Never accept a transcript merely because it exists next to a song."""
    root=Path(root);path=root/'audio/local-transcript.json';diagnostic=root/'qa/caption-alignment-diagnostic.json'
    t=read(path);d=read(diagnostic);sha=digest(audio)
    if t.get('audio_sha256')!=sha or d.get('audio_sha256')!=sha or d.get('transcript_sha256')!=digest(path):
        raise Blocked('Audio opening needs source-bound measured word timing and alignment diagnostic')
    occurrences=d.get('occurrences',[])
    if len(occurrences)!=len(cues) or any(norm(o.get('expected'))!=norm(c['text']) for o,c in zip(occurrences,cues)):
        raise Blocked('Opening alignment diagnostic does not match every authoritative caption')
    prior=0.
    for o,c in zip(occurrences,cues):
        a,b=float(c['start']),float(c['end'])
        da,db=float(o['start']),float(o['end'])
        if (not all(math.isfinite(x) for x in (a,b,da,db)) or not prior<=a<b
            or abs(a-da)>.020 or abs(b-db)>.020):
            raise Blocked('Caption timing differs from source-bound alignment diagnostic')
        prior=b
    words=[dict(w) for s in t.get('segments',[]) for w in s.get('words',[]) if norm(w.get('word',''))]
    validate_words(words)
    return {'audio_sha256':sha,'transcript_sha256':digest(path),'diagnostic_sha256':digest(diagnostic),
            'words':words,'occurrences':occurrences,'timing_precision':'ASR phrase/group intervals; not verified phoneme boundaries'}

def validate_words(words):
    if not words:raise Blocked('Measured ASR word/group timestamps required for Short opening')
    previous=0.
    for w in words:
        try:a,b=float(w['start']),float(w['end'])
        except (KeyError,ValueError,TypeError):raise Blocked('Invalid measured ASR word interval')
        if not all(math.isfinite(x) for x in (a,b)) or a<0 or b<=a or a<previous-.05:
            raise Blocked('Invalid or overlapping measured ASR word intervals')
        previous=b

def first_word(cue,ev):
    matches=[w for w in ev['words'] if abs(float(w['start'])-float(cue['start']))<=.08]
    if not matches:raise Blocked('First caption onset is not an independently measured ASR word/group onset')
    word=matches[0]
    if not norm(cue['text']).startswith(norm(word['word'])):
        raise Blocked('First measured word/group does not align with authoritative lyric')
    return float(word['start'])

def safe_start(onset,pcm=None,rate=16000):
    """Keep100–150ms before ASR onset, never snap forward into first word.

    An optional decoded source waveform permits a nearby zero crossing. This
    protects against click transients, but ASR onset itself remains uncertain.
    """
    start=max(0.,onset-LIMITS['lead_target']);method='125ms pre-ASR-word padding'
    if pcm is not None and onset>=LIMITS['lead_max']:
        lo=max(1,round((onset-LIMITS['lead_max'])*rate));hi=min(len(pcm),round((onset-LIMITS['lead_min'])*rate))
        crossings=[i/rate for i in range(lo,hi) if (pcm[i-1]<=0<pcm[i]) or (pcm[i-1]>=0>pcm[i])]
        if crossings:start=min(crossings,key=lambda t:abs(t-start));method='source zero crossing inside100–150ms pre-ASR-word window'
    return round(start,6),method

def opening(cut,cues,ev):
    validate_words(ev['words'])
    selected=[(i,c) for i,c in enumerate(cues) if c['end']>cut['start'] and c['start']<cut['end']]
    if len(selected)<2:raise Blocked('Audio opening needs at least two complete measured lyric lines')
    i,first=selected[0];onset=first_word(first,ev)
    for index,_ in selected[:2]:
        occurrence=ev['occurrences'][index]
        similarity=float(occurrence.get('character_similarity',0))
        if not math.isfinite(similarity) or similarity<.80:
            raise Blocked('Opening line alignment is too uncertain; timing/listening review required')
    start=float(cut['start']);lead=onset-start
    end=min(start+LIMITS['early_window'],float(cut['end']))
    intervals=sorted((max(start,float(w['start'])),min(end,float(w['end']))) for w in ev['words'] if w['end']>start and w['start']<end)
    cursor=start;covered=0.;gap=0.
    for a,b in intervals:
        gap=max(gap,max(0.,a-cursor));covered+=max(0.,b-max(cursor,a));cursor=max(cursor,b)
    gap=max(gap,end-cursor)
    first_complete=float(first['end'])-start;two_complete=float(selected[1][1]['end'])-start
    density=covered/max(end-start,.001)
    reasons=[]
    if lead<-.001 or lead>LIMITS['lead_max']+.001 or (onset>=.10 and lead<LIMITS['lead_min']-.001):reasons.append('unsafe_or_padded_vocal_entry')
    if first_complete>LIMITS['first_line_complete']:reasons.append('slow_first_line_completion')
    if two_complete>LIMITS['two_lines_complete']:reasons.append('slow_two_line_completion')
    if gap>LIMITS['early_gap']:reasons.append('long_early_vocal_gap')
    if density<LIMITS['early_coverage']:reasons.append('low_early_vocal_coverage')
    return {'policy':VERSION,'eligible':not reasons,'reasons':reasons,'first_vocal_seconds':round(lead,4),
            'first_line_complete_seconds':round(first_complete,4),'two_lines_complete_seconds':round(two_complete,4),
            'early_max_gap_seconds':round(gap,4),'early_asr_coverage':round(density,4),
            'longest_early_asr_group_seconds':round(max((b-a for a,b in intervals),default=0),4),
            'audio_sha256':ev['audio_sha256'],'transcript_sha256':ev['transcript_sha256'],
            'precision':ev.get('timing_precision','ASR group intervals, not phonetic accuracy'),
            'heuristic_only':True,'actual_audio_opening_listening_review':'PENDING'}

def rank(report,section_name=''):
    """Compact cadence precedes chorus label and proximity to30seconds."""
    chorus=any(s in str(section_name).casefold() for s in ('chorus','mukhda','मुखड़ा','मुखड़ा'))
    return (report['two_lines_complete_seconds']+report['early_max_gap_seconds']*2,
            report['first_line_complete_seconds'],-report['early_asr_coverage'],0 if chorus else 1)
