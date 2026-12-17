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
    for row in cut.get('portrait_visuals',[]):
        if row.get('image_sha256')!=digest(artifact(root,row['image'])):raise Blocked('Portrait source changed')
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

def prepare(root,payload):
    from .render import cards_module,_probe
    from .shorts_policy import validate_pair_sections,validate_cut,validate_retention_hooks
    from .core import fingerprint
    from .revision_v2 import Revision
    import cv2
    root=Path(root)
    from .release_quality import require_no_hold
    require_no_hold(root)
    if payload.get('technical_derivatives_authorized') is not True:raise Blocked('Explicit local derivative technical authorization required')
    if payload.get('source_sha256')!=digest(selected_music(root)):raise Blocked('Local derivative authorization source changed')
    hooks=read(root/'review-package/original-ganesh-bhajan/ares-cut-hooks.json')['shorts']
    names=['antara3-v2','mukhda2-v2'];visuals=[['scene-16.png','scene-18.png','scene-22.png'],['scene-09.png','scene-06.png','scene-13.png']]
    shorts=[];proofs=[];evidence_rows=[]
    canonical=read(root/'lyrics-cues.json');beatmap=read(root/'edit/v2/beat-map.json')
    for n,(name,pictures) in enumerate(zip(names,visuals),1):
        mp=root/f'audio/short-derivatives/{name}/edit-map.json';e=read(mp)
        cut={'id':f'short-0{n}','start':e['source_start'],'end':e['source_end'],'audio_edit_map':str(mp.relative_to(root)),'audio_edit_map_sha256':digest(mp),'canonical_input_cues_path':'lineage/captions-before-timing-correction/lyrics-cues.json','phrase_boundary_end':True,'complete_lyrical_sections':True,'hook_overlays':hooks[n-1]['hook_overlays'],'output_duration':e['output_duration'],'pitch_preserving_tempo':e['tempo']}
        starts=[0,5,10];ends=[5,10,e['output_duration']]
        cut['portrait_visuals']=[{'image':'images-ganesh-v1/'+file,'image_sha256':digest(root/'images-ganesh-v1'/file),'start_offset':a,'end_offset':b} for file,a,b in zip(pictures,starts,ends)]
        for row in cut['portrait_visuals']:
            if row['image'] not in [s['image'] for s in read(root/'mission.json')['scenes']]:raise Blocked('Unapproved portrait source')
        from .devotional_hooks import resolve
        cut['hook_overlays']=resolve(root,cut,canonical)
        v=verify(root,cut);validate_cut(cut,canonical,beatmap['beats'],float(_probe(selected_music(root))['format']['duration']))
        validate_retention_hooks(cut);cut['audio_opening_gate']={'allowed':True,'status':'SOURCE_BOUND_LOCAL_DERIVATIVE_'+VERSION,'opening':v['opening'],'transport_evidence_sha256':v['transport_evidence_sha256'],'caption_mapping_sha256':v['caption_mapping_sha256'],'raw_source_alone_v3_pass_claimed':False,'new_owner_derivative_listening_claim':False}
        cut['qa']={'policy':VERSION,'status':'LOCAL_DERIVATIVE_OPENING_ELIGIBLE','human_pronunciation_review':'OWNER_APPROVED_ORIGINAL_ONLY','motion_review':'PENDING_ENCODED_PROOFS','source_audio_changed_for_long':False}
        shorts.append(cut);evidence_rows.append(cut['audio_opening_gate'])
    validate_pair_sections(shorts,canonical,read(root/'mission.json')['sections'])
    write(root/'edit/v2/caption-cues.json',canonical)
    result={**beatmap,'shorts':shorts,'shorts_policy':VERSION,'cue_sha256':digest(root/'edit/v2/caption-cues.json'),'local_derivative_sources':True,'source_sha256':digest(selected_music(root)),'raw_source_opening_policy_pass_claimed':False}
    write(root/'edit/v2/vocals-first-plan.json',result)
    atlas_path=root/'edit/v2/caption-atlas.json';atlas=read(atlas_path);texts={x['text'] for x in atlas}
    with cards_module(read(root/'config.json')).CardRenderer() as renderer:
        from .devotional_hooks import build_atlas
        build_atlas(root,shorts,renderer.page,atlas)
    write(atlas_path,atlas)
    motion=Revision(root,'');out=root/'qa/derived-short-layout-proofs';out.mkdir(exist_ok=True)
    for cut in shorts:
        v=verify(root,cut);motion.active_short={**cut,'_render_edit':v['edit']}
        for offset in (.2,2,7,12.15,cut['output_duration']-.1):
            p=out/f'{cut["id"]}-{offset:.3f}.jpg';cv2.imwrite(str(p),motion.portrait(source_time(offset,v['edit']),output_offset=offset));proofs.append({'short':cut['id'],'output_offset':offset,'source_time':source_time(offset,v['edit']),'path':str(p),'sha256':digest(p)})
    receipt={'status':'TWO_SOURCE_BOUND_LOCAL_SHORT_DERIVATIVES_READY','plan_sha256':digest(root/'edit/v2/vocals-first-plan.json'),'cue_sha256':digest(root/'lyrics-cues.json'),'source_sha256':digest(selected_music(root)),'opening_evidence':evidence_rows,'proofs':proofs,'global_policy_unchanged':True,'long_audio_unchanged':True,'owner_derivative_listening_claim':False,'uploaded':False,'published':False}
    write(root/'qa/derived-short-render-admission.json',receipt);return receipt


def require_admission(root,plan):
    root=Path(root);receipt=read(root/'qa/derived-short-render-admission.json')
    if receipt.get('plan_sha256')!=digest(root/'edit/v2/vocals-first-plan.json') or receipt.get('source_sha256')!=digest(selected_music(root)):
        raise Blocked('Local Short visual/source admission is stale')
    for cut in plan['shorts']:verify(root,cut)


def validate_plan(root):
    """Normal QA checks the actual selected source clock, never inventing an opening pass."""
    from .shorts_policy import validate_pair_sections,validate_cut
    root=Path(root);plan=read(root/'edit/v2/vocals-first-plan.json');audio=selected_music(root)
    if plan.get('source_sha256')!=digest(audio):raise Blocked('Current source-bound Short plan required')
    cues=read(root/'edit/v2/caption-cues.json')
    if plan.get('cue_sha256')!=digest(root/'edit/v2/caption-cues.json'):raise Blocked('Short caption plan changed')
    validate_pair_sections(plan['shorts'],cues,read(root/'mission.json')['sections'])
    rows=[]
    if plan.get('local_derivative_sources') is True:
        require_admission(root,plan)
        for cut in plan['shorts']:
            result=verify(root,cut);rows.append({'id':cut['id'],'opening':result['opening'],'audio_sha256':digest(result['audio_path']),'complete_section':True})
    else:
        from .short_opening import evidence,opening
        from .render import _probe
        ev=evidence(root,audio,cues);duration=float(_probe(audio)['format']['duration'])
        for cut in plan['shorts']:
            qa=validate_cut(cut,cues,plan['beats'],duration);decision=opening(cut,cues,ev)
            if not decision['eligible']:raise Blocked('Raw Short fails strict unchanged opening policy')
            rows.append({'id':cut['id'],'opening':decision,'audio_sha256':digest(audio),'complete_section':True,'qa':qa})
    return {'status':'PASS','policy':VERSION,'local_derivative_sources':plan.get('local_derivative_sources') is True,'long_audio_unchanged':True,'cuts':rows,'independent_phonetic_certification':False}
