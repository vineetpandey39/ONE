"""Registered, source-bound local derivative preparation; no provider calls."""
from pathlib import Path
from .core import read, write, digest, fingerprint, Blocked, artifact


def validate(root, payload):
    root=Path(root)
    files={'source_sha256':root/'audio/composition.wav','cue_sha256':root/'lyrics-cues.json',
           'raw_transcript_sha256':root/'audio/local-transcript.json','owner_audio_review_sha256':root/'reviews/music-and-pronunciation.json'}
    if any(payload.get(k)!=digest(p) for k,p in files.items()):raise Blocked('Derivative source/review binding changed')
    m=read(root/'mission.json')
    if payload.get('lyrics_sha256')!=fingerprint(m['lyrics']):raise Blocked('Derivative lyrics changed')
    review=read(files['owner_audio_review_sha256']);timing=read(root/'qa/music-timing-review.json')
    if review.get('approved') is not True or timing.get('cue_sha256')!=payload['cue_sha256'] or timing.get('audio_sha256')!=payload['source_sha256'] or timing.get('raw_transcript_sha256')!=payload['raw_transcript_sha256'] or timing.get('owner_audio_review_sha256')!=payload['owner_audio_review_sha256'] or not timing.get('automatic_render_allowed'):
        raise Blocked('Owner audio or adopted timing review missing')
    sections=[];offset=0
    for section in m['lyric_sections']:
        ids=list(range(offset,offset+len(section['lines'])));offset+=len(ids)
        sections.append(ids)
    indices=payload.get('indices')
    tempo=payload.get('tempo',0);name=payload.get('name','')
    technical_review=payload.get('episode_technical_review') is True
    if indices not in sections or (not technical_review and len(indices)!=4):
        raise Blocked('Exact complete mission section required')
    if technical_review:
        from .short_audio_edit import episode_recipe
        episode_recipe(root,name,indices,tempo)
    ceiling=1.30 if technical_review else 1.18
    if not 1<=tempo<=ceiling or not name or Path(name).name!=name or name in ('.','..') or '/' in name or '\\' in name:raise Blocked('Unsafe name or tempo outside default bounds')
    if payload.get('gap_target',.7)<.6 or payload.get('gap_target',.7)>.8:raise Blocked('Unsafe gap target')
    return files


def create(root,payload):
    from .short_audio_edit import create as derive
    root=Path(root);files=validate(root,payload);before={str(p):digest(p) for p in files.values()}
    mapping_rows=[];mapping_review=None
    if payload.get('prefix_mapping_review_path'):
        path=artifact(root,payload['prefix_mapping_review_path']);mapping_review=read(path)
        if mapping_review.get('approved') is not True or not mapping_review.get('authorization_reference') or any(mapping_review.get(k)!=payload[k] for k in ('source_sha256','cue_sha256','raw_transcript_sha256','lyrics_sha256')):
            raise Blocked('Technical prefix review source changed')
        raw=read(files['raw_transcript_sha256']);words=[w for s in raw['segments'] for w in s.get('words',[])]
        cues=read(files['cue_sha256'])
        for row in mapping_review.get('mappings',[]):
            if row['cue_index']!=payload['indices'][0]:continue
            word=row['measured_word']
            if word not in words or abs(word['start']-cues[row['cue_index']]['start'])>1e-6 or not cues[row['cue_index']]['text'].startswith(row['authored_prefix']):raise Blocked('Prefix mapping is not an exact measured first word')
            mapping_rows.append(row)
    work=root/'audio/short-derivatives'/payload['name'];receipt=work/'edit-map.json'
    if receipt.exists():
        e=read(receipt)
        if any(e.get(k)!=payload[v] for k,v in [('source_sha256','source_sha256'),('canonical_cues_sha256','cue_sha256'),('raw_transcript_sha256','raw_transcript_sha256'),('authored_line_indices','indices'),('tempo','tempo')]) or digest(work/'audio.wav')!=e['output_sha256']:raise Blocked('Existing derivative differs; explicit new revision required')
        result={'audio':str(work/'audio.wav'),'edit_map':str(receipt),'sha256':e['output_sha256'],'reused':True}
    else:result=derive(root,payload['name'],payload['indices'],payload['tempo'],gap_target=payload.get('gap_target',.7),
                       episode_technical_review=payload.get('episode_technical_review') is True)
    if any(digest(Path(p))!=h for p,h in before.items()):raise Blocked('Immutable source changed during derivative preparation')
    mp=root/'reviews/short-derivative-caption-mapping.json'
    current=read(mp) if mp.exists() else {}
    binding={'source_sha256':payload['source_sha256'],'raw_transcript_sha256':payload['raw_transcript_sha256'],'canonical_cue_sha256':payload['cue_sha256']}
    if current and any(current.get(k)!=v for k,v in binding.items()):raise Blocked('Existing caption mapping source changed')
    rows=[x for x in current.get('mappings',[]) if x['cue_index']!=payload['indices'][0]]
    rows += [{**row,'edit_map_sha256':digest(receipt),'derivative_sha256':result['sha256'],'technical_review_path':payload['prefix_mapping_review_path'],'technical_review_sha256':digest(path)} for row in mapping_rows]
    write(mp,{**binding,'approved':True,'review_kind':'SOURCE_BOUND_TECHNICAL_CAPTION_ASSOCIATION','independent_phonetic_certification':False,'mappings':rows})
    report={'status':'LOCAL_DERIVATIVE_CREATED_WAVEFORM_TRANSPORT_REVIEW_REQUIRED','result':result,'source_unchanged':True,'payload_sha256':fingerprint(payload),'independent_ASR_rerun':False,'phonetic_certified':False,'physical_onset_verified':False}
    write(work/'agent-preparation.json',report)
    return report
