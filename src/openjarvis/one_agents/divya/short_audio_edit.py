"""Local source-bound Short derivatives; never changes long or provider audio."""
import math, subprocess
from pathlib import Path
import numpy as np
from scipy.io import wavfile
from .core import Blocked, read, write, digest, fingerprint

def plan(lines, words, tempo, *, gap_target=.7, crossfade=.006, technical_recipe=None):
    scope = technical_recipe.get('scope') if technical_recipe else None
    high_tempo_scopes = {'dec21-mukhda1-listening-candidate', 'owner-approved-lanka-antara'}
    ceiling = 1.30 if scope in high_tempo_scopes else 1.21 if technical_recipe else 1.18
    if not 1<=tempo<=ceiling:raise Blocked('Short tempo exceeds owner technical limit')
    section_lengths = {8} if scope == 'owner-approved-lanka-antara' else {4, 6} if technical_recipe else {4}
    if len(lines) not in section_lengths or not .6<=gap_target<=.8:raise Blocked('Complete lyrical section and comfortable gap required')
    start=lines[0]['start']-.125*tempo;end=lines[-1]['end']+.25*tempo
    if technical_recipe:
        start=technical_recipe['source_start'];end=technical_recipe['source_end']
        if start>lines[0]['start']+1e-6 or end<lines[-1]['end']-1e-6:raise Blocked('Recipe cuts a measured sung phrase')
    if any(w['end']>lines[-1]['end']+1e-6 and w['start']<end-1e-6 for w in words):
        raise Blocked('Short tail includes a following measured vocal word/group')
    cuts=[]
    for left,right in zip(lines,lines[1:]):
        a,b=left['end'],right['start'];target=gap_target*tempo
        if b-a<=target+.01:continue
        # Overlap the two retained pieces by6ms, fully inside measured silence.
        removed=b-a-target-crossfade
        lo=a+(target+crossfade)/2;hi=lo+removed
        if removed<=0:continue
        if lo-crossfade<a+.1 or hi+crossfade>b-.1:raise Blocked('No safe instrumental splice margin')
        if any(w['end']>lo-crossfade and w['start']<hi+crossfade for w in words):
            raise Blocked('Gap edit intersects measured vocal word/group')
        cuts.append({'remove_start':lo,'remove_end':hi,'crossfade_seconds':crossfade})
    return {'source_start':start,'source_end':end,'tempo':tempo,'gap_target_output_seconds':gap_target,'cuts':cuts}

def spans(edit):
    result=[];cursor=edit['source_start'];out=0.;tempo=edit['tempo']
    for cut in edit['cuts']+[{'remove_start':edit['source_end'],'remove_end':edit['source_end'],'crossfade_seconds':0}]:
        stop=cut['remove_start'];duration=(stop-cursor)/tempo
        result.append({'source_start':cursor,'source_end':stop,'output_start':out,'output_end':out+duration})
        out+=duration-cut['crossfade_seconds']/tempo;cursor=cut['remove_end']
    return result

def forward(time, edit):
    found=[s for s in edit['spans'] if s['source_start']-1e-6<=time<=s['source_end']+1e-6]
    if not found:raise Blocked('Timestamp lies in removed interval')
    s=found[-1];return s['output_start']+(time-s['source_start'])/edit['tempo']

def inverse(time,edit):
    # During a6ms instrumental crossfade, visual clock chooses incoming piece.
    found=[s for s in edit['spans'] if s['output_start']-1e-6<=time<=s['output_end']+1e-6]
    if not found:raise Blocked('Output timestamp outside edit map')
    s=found[-1];return s['source_start']+(time-s['output_start'])*edit['tempo']

def episode_recipe(root,name,indices,tempo):
    path=Path(root)/'reviews/current-short-edit-technical-review.json'
    if not path.exists():raise Blocked('Exact current-episode technical edit review required')
    r=read(path)
    if Path(root).name == 'shloka-daily-2026-12-26-lanka-bhajan':
        root = Path(root)
        source = root/'audio/composition.wav'
        if (r.get('approved') is not True or r.get('owner_numeric_tempo_quote_claimed') is not True
                or not r.get('authorization_reference') or r.get('source_sha256') != digest(source)
                or r.get('cue_sha256') != digest(root/'lyrics-cues.json')
                or r.get('raw_transcript_sha256') != digest(root/'audio/local-transcript.json')
                or r.get('owner_audio_review_sha256') != digest(root/'reviews/music-and-pronunciation.json')):
            raise Blocked('Lanka owner tempo authorization or source binding changed')
        allowed = {
            'lanka-antara-02': (list(range(22, 30)), 1.30, 142.3375, 191.545, 'owner-approved-lanka-antara', 1.0),
            'lanka-mukhda-01': (list(range(6, 10)), 1.0, 58.835, 73.875, 'lanka-original-speed-mukhda', 1.30),
        }
        choice = allowed.get(name)
        if choice is None or (indices, tempo) != choice[:2]:
            raise Blocked('Different section or tempo needs its own authorization')
        expected = dict(zip(('indices', 'tempo', 'source_start', 'source_end', 'scope', 'maximum_tail_seconds'), choice))
        expected['name'] = name
        if expected not in r.get('recipes', []):
            raise Blocked('Exact Lanka cut recipe changed')
        return expected, path
    if Path(root).name=='shloka-daily-2026-12-21':
        expected='c9af88030b7fe7a4a9a508cdb48009182488bf8c97bb86fe8d17f0319460ccb7'
        if (r.get('approved') is not True or r.get('reviewer')!='Parent Codex technical editorial review'
            or r.get('owner_numeric_tempo_quote_claimed') is not False or r.get('listening_acceptance_pending') is not True
            or r.get('source_sha256')!=expected or digest(Path(root)/'audio/composition.wav')!=expected
            or r.get('cue_sha256')!=digest(Path(root)/'lyrics-cues.json')
            or r.get('raw_transcript_sha256')!=digest(Path(root)/'audio/local-transcript.json')):
            raise Blocked('Dec21 candidate review source/cue binding changed')
        recipe=next((v for v in r.get('recipes',[]) if v.get('name')==name),None)
        allowed={('antara3-candidate-v2',(20,21,22,23),1.19):('dec21-antara3-listening-candidate',(140.27125,162.32)),
                 ('antara3-candidate-v3',(20,21,22,23),1.19):('dec21-antara3-listening-candidate',(140.42,162.32)),
                 ('mukhda1-candidate-v2',(0,1,2,3),1.30):('dec21-mukhda1-listening-candidate',(13.1575,36.62))}
        choice=allowed.get((name,tuple(indices),tempo))
        if not recipe or not choice or recipe.get('indices')!=indices or recipe.get('tempo')!=tempo or recipe.get('scope')!=choice[0]:
            raise Blocked('Unreviewed Dec21 candidate recipe')
        if any(abs(float(recipe.get(k,-1))-v)>1e-6 for k,v in zip(('source_start','source_end'),choice[1])):
            raise Blocked('Dec21 candidate source window changed')
        return recipe,path
    expected='2d80e3e29c40f9bd3a886e9e3783dab48de446c9d8eb16f3d04ab164bed1c74b'
    if (Path(root).name!='shloka-daily-2026-12-18' or r.get('approved') is not True
        or r.get('reviewer')!='Parent Codex technical editorial review' or r.get('owner_numeric_tempo_quote_claimed') is not False
        or r.get('source_sha256')!=expected or digest(Path(root)/'audio/composition.wav')!=expected
        or r.get('cue_sha256')!=digest(Path(root)/'lyrics-cues.json')
        or r.get('raw_transcript_sha256')!=digest(Path(root)/'audio/local-transcript.json')):raise Blocked('Current-episode edit review source/cue binding changed')
    recipe=next((v for v in r.get('recipes',[]) if v.get('name')==name),None)
    if not recipe or recipe.get('indices')!=indices or recipe.get('tempo')!=tempo:raise Blocked('Unreviewed Short edit recipe')
    if not ((indices==[44,45,46,47] and tempo in {1.20,1.21}) or (indices==[48,49,50,51,52,53] and tempo==1.10)):raise Blocked('Technical exception cannot apply to another section')
    bounds=(240.66,260.74) if len(indices)==4 else (263.8225,292.0)
    if any(abs(float(recipe.get(k,-1))-value)>1e-6 for k,value in zip(('source_start','source_end'),bounds)):raise Blocked('Technical exception source window changed')
    return recipe,path

def create(root,name,indices,tempo,*,measured_line_overrides=None,gap_target=.7,episode_technical_review=False):
    root=Path(root);source=root/'audio/composition.wav';raw=root/'audio/local-transcript.json';cuepath=root/'lyrics-cues.json'
    t=read(raw);assert t['audio_sha256']==digest(source)
    cues=read(cuepath);lines=[dict(cues[i]) for i in indices]
    words=[dict(w) for s in t['segments'] for w in s.get('words',[])]
    for local,override in (measured_line_overrides or {}).items():
        for key,value in override.items():
            if key not in {'start','end'} or not any(abs(w[key]-value)<1e-6 for w in words):
                raise Blocked('Timing correction must equal an existing raw measured endpoint')
            lines[local][key]=value
    recipe=None;reviewpath=None
    if episode_technical_review:recipe,reviewpath=episode_recipe(root,name,indices,tempo)
    if indices!=list(range(indices[0],indices[0]+len(lines))):raise Blocked('Whole contiguous section required')
    edit=plan(lines,words,tempo,gap_target=gap_target,technical_recipe=recipe);edit['spans']=spans(edit)
    work=root/'audio/short-derivatives'/name;work.mkdir(parents=True,exist_ok=True)
    target=work/'audio.wav';receipt=work/'edit-map.json'
    if target.exists() or receipt.exists():raise Blocked('Existing derivative requires explicit reviewed revision')
    rate,pcm=wavfile.read(source);assert rate>0
    dtype=pcm.dtype;scale=float(np.iinfo(dtype).max);pcm=pcm.astype(np.float64)/scale
    pieces=[pcm[round(s['source_start']*rate):round(s['source_end']*rate)] for s in edit['spans']]
    joined=pieces[0]
    for piece,cut in zip(pieces[1:],edit['cuts']):
        n=round(cut['crossfade_seconds']*rate);fade=np.linspace(0,1,n)
        if joined.ndim>1:fade=fade[:,None]
        joined=np.concatenate((joined[:-n],joined[-n:]*(1-fade)+piece[:n]*fade,piece[n:]))
    # Six-millisecond de-click only at complete-section boundaries.
    n=round(.006*rate);fade=np.linspace(0,1,n)
    if joined.ndim>1:fade=fade[:,None]
    if lines[0]['start']>edit['source_start']:joined[:n]*=fade
    joined[-n:]*=fade[::-1]
    intermediate=work/'gap-edited.wav';wavfile.write(intermediate,rate,np.clip(joined*scale,-scale,scale).astype(dtype))
    subprocess.run(['ffmpeg','-v','error','-i',str(intermediate),'-af',f'atempo={tempo}','-c:a','pcm_s16le',str(target)],check=True)
    out_rate,out=wavfile.read(target);duration=len(out)/out_rate
    transformed=[{**line,'start':forward(line['start'],edit),'end':forward(line['end'],edit)} for line in lines]
    retained=[w for w in words if w['start']>=lines[0]['start']-1e-6 and w['end']<=lines[-1]['end']+1e-6]
    output_words=[{**w,'start':forward(w['start'],edit),'end':forward(w['end'],edit)} for w in retained]
    edit.update(source_sha256=digest(source),raw_transcript_sha256=digest(raw),canonical_cues_sha256=digest(cuepath),
        lyrics_sha256=fingerprint(read(root/'mission.json')['lyrics']),request_sha256=read(root/'runtime/suno-create-request.json')['request_sha256'],
        output_sha256=digest(target),output_duration=duration,expected_map_duration=edit['spans'][-1]['output_end'],
        authored_line_indices=indices,measured_line_overrides=measured_line_overrides or {},
        transformed_cues=transformed,transformed_measured_words=output_words,
        first_line_complete=transformed[0]['end'],two_lines_complete=transformed[1]['end'],
        output_first_word_lead=transformed[0]['start'],pitch_preserving_filter=f'atempo={tempo}',
        independent_ASR_rerun=False,raw_canonical_unchanged=True,phonetic_certified=False,
        map_precision='Piecewise measured PCM edit map. FFmpeg atempo finite-window output duration may differ; verify encoded transport before render.',
        crossfade_inverse_policy='Incoming span during instrumental-only overlap')
    if reviewpath:edit.update(episode_technical_review_sha256=digest(reviewpath),technical_recipe=recipe,default_global_tempo_ceiling_unchanged=1.18,owner_numeric_tempo_quote_claimed=recipe.get('scope')=='owner-approved-lanka-antara')
    write(receipt,edit)
    proof=work/'opening-proof.wav'
    subprocess.run(['ffmpeg','-v','error','-i',str(target),'-t','12','-c:a','pcm_s16le',str(proof)],check=True)
    return {'audio':str(target),'edit_map':str(receipt),'proof_audio':str(proof),'sha256':edit['output_sha256'],
            'first_line_complete':edit['first_line_complete'],'two_lines_complete':edit['two_lines_complete'],'output_duration':duration}
