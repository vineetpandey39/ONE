"""Verify locally edited Short sources without changing the original-song policy."""
from pathlib import Path
from difflib import SequenceMatcher
import math
from .core import read,write,digest,fingerprint,artifact,selected_music,Blocked
from .short_audio_edit import inverse,spans,forward
from .short_opening import opening,norm,VERSION


def verify(root,cut):
    root=Path(root);mp=artifact(root,cut['audio_edit_map']);edit=read(mp);audio=mp.parent/'audio.wav'
    rawpath=root/'audio/local-transcript.json';source=selected_music(root)
    cuepath=artifact(root,cut.get('canonical_input_cues_path','lyrics-cues.json'))
    if edit['source_sha256']!=digest(source) or edit['raw_transcript_sha256']!=digest(rawpath) or edit['canonical_cues_sha256']!=digest(cuepath) or edit['lyrics_sha256']!=fingerprint(read(root/'mission.json')['lyrics']):raise Blocked('Local Short source evidence changed')
    if edit['output_sha256']!=digest(audio) or cut.get('audio_edit_map_sha256')!=digest(mp):raise Blocked('Local Short derivative changed')
    if not 1<=edit['tempo']<=1.18:raise Blocked('Local Short tempo exceeds technical authorization')
    canonical=read(cuepath);indices=edit['authored_line_indices'];sections=read(root/'mission.json')['sections'];boundaries=[];cursor=0
    for section in sections:
        boundaries.append(list(range(cursor,cursor+len(section['lines']))));cursor+=len(section['lines'])
    if indices not in boundaries or len(indices)!=4:raise Blocked('Local Short must preserve one complete four-line section')
    if abs(cut['start']-edit['source_start'])>.00001 or abs(cut['end']-edit['source_end'])>.00001:raise Blocked('Local Short source cut changed')
    raw=read(rawpath);words=[w for s in raw['segments'] for w in s.get('words',[])]
    for c in edit['cuts']:
        if c['crossfade_seconds']>.01 or c['remove_end']<=c['remove_start'] or any(w['end']>c['remove_start']-c['crossfade_seconds'] and w['start']<c['remove_end']+c['crossfade_seconds'] for w in words):raise Blocked('Local edit intersects measured vocals')
    rebuilt=spans(edit)
    if len(rebuilt)!=len(edit['spans']) or any(abs(a[k]-b[k])>.000001 for a,b in zip(rebuilt,edit['spans']) for k in a):raise Blocked('Local edit map changed')
    lines=[dict(canonical[i]) for i in indices]
    for key,value in edit.get('measured_line_overrides',{}).items():
        for field,number in value.items():
            if field not in {'start','end'} or not any(abs(w[field]-number)<.000001 for w in words):raise Blocked('Unmeasured source-clock override')
            lines[int(key)][field]=number
    transformed=[{**line,'start':forward(line['start'],edit),'end':forward(line['end'],edit)} for line in lines]
    if transformed!=edit['transformed_cues']:raise Blocked('Derived captions do not match exact edit clock')
    observed=[w for w in words if w['start']>=lines[0]['start']-.000001 and w['end']<=lines[-1]['end']+.000001]
    derived=[{**w,'start':forward(w['start'],edit),'end':forward(w['end'],edit)} for w in observed]
    if derived!=edit['transformed_measured_words']:raise Blocked('Derived words changed or lost measured groups')
    mappingpath=root/'reviews/short-derivative-caption-mapping.json';mapping=read(mappingpath)
    if not mapping.get('approved') or mapping.get('source_sha256')!=digest(source) or mapping.get('raw_transcript_sha256')!=digest(rawpath) or mapping.get('canonical_cue_sha256')!=digest(cuepath):raise Blocked('Per-recording technical caption mapping changed')
    mapped=[]
    for row in mapping.get('mappings',[]):
        if row['cue_index']!=indices[0]:continue
        if row['edit_map_sha256']!=digest(mp) or row['derivative_sha256']!=digest(audio):raise Blocked('Caption mapping belongs to another derivative')
        w=row['measured_word'];matches=[i for i,x in enumerate(observed) if x==w]
        if len(matches)!=1 or not norm(lines[0]['text']).startswith(norm(row['authored_prefix'])):raise Blocked('Caption mapping not bound to actual first measured group')
        derived[matches[0]]={**derived[matches[0]],'word':row['authored_prefix'],'original_observed':w['word']};mapped.append(row)
    occurrences=[]
    for line in lines:
        text=' '.join(w['word'] for w in observed if w['end']>line['start']+.005 and w['start']<line['end']-.005)
        occurrences.append({'character_similarity':SequenceMatcher(None,norm(line['text']),norm(text)).ratio()})
    ev={'words':derived,'occurrences':occurrences,'audio_sha256':digest(audio),'transcript_sha256':digest(rawpath),'timing_precision':'Piecewise measured original ASR clock plus pitch-preserving tempo; source-bound manual first-name orthography mapping; not independent new ASR/phonetic verification'}
    local={'start':0.,'end':edit['output_duration']};decision=opening(local,transformed,ev)
    if not decision['eligible']:raise Blocked('Edited Short still fails unchanged opening policy: '+str(decision['reasons']))
    transport=read(root/'qa/short-tempo-transport-measurements.json');records=[x for x in transport['records'] if x['output_sha256']==digest(audio) and x['edit_map_sha256']==digest(mp)]
    if len(records)!=1:raise Blocked('Actual post-tempo transport evidence missing')
    marks=records[0]['measurements'];pair=min(marks,key=lambda x:abs(x['nominal_output_time']-transformed[1]['end']))
    if abs(pair['nominal_output_time']-transformed[1]['end'])>.001 or pair['estimated_output_time']+pair['conservative_local_window_uncertainty_seconds']>8.5:raise Blocked('Actual transformed two-line payoff exceeds opening limit')
    return {'audio_path':audio,'edit':edit,'opening':decision,'technical_caption_mappings':mapped,'transport_evidence_sha256':digest(root/'qa/short-tempo-transport-measurements.json'),'caption_mapping_sha256':digest(mappingpath),'source_cues':lines}


def source_time(offset,edit):
    return inverse(min(max(0,float(offset)),edit['spans'][-1]['output_end']),edit)
