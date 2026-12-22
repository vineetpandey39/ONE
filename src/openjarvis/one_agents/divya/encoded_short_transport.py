"""Metadata-only final mux transport and ordered AV alias identity gates."""
import math,subprocess,json
from pathlib import Path
from .core import read,write,digest,fingerprint,artifact,selected_music,Blocked


def _binding(root):
    root=Path(root);pp=root/'edit/v2/vocals-first-plan.json';plan=read(pp)
    if plan.get('local_derivative_sources') is not True:return {'applicable':False,'plan_sha256':digest(pp)},plan
    if len(plan.get('shorts',[]))!=2:raise Blocked('Two local derivative cuts required')
    paths=[pp,selected_music(root),root/'lyrics-cues.json',root/'audio/local-transcript.json',root/'edit/v2/caption-cues.json',root/'reviews/short-derivative-caption-mapping.json',root/'qa/short-tempo-transport-measurements.json',root/'qa/encoded-audio-source-binding.json',root/'audio/master.wav',root/'audio/mastering.json']
    for n,cut in enumerate(plan['shorts'],1):
        mp=artifact(root,cut['audio_edit_map']);paths += [mp,mp.parent/'audio.wav',mp.parent/'gap-edited.wav']
        for name in (f'short-0{n}-v2',f'part-{n}'):
            movie=root/'edit/unbranded'/(name+'.mp4');paths += [movie,movie.with_suffix('.subscribe.json')]
    return {'applicable':True,'files':{str(p.resolve()):digest(p) for p in paths}},plan


def _packets(path):
    command=['ffprobe','-v','error','-show_streams','-show_packets','-show_data_hash','sha256','-of','json',str(path)]
    result=json.loads(subprocess.run(command,capture_output=True,check=True,encoding='utf-8').stdout)
    fields=('index','codec_type','codec_name','profile','codec_tag_string','width','height','pix_fmt','sample_rate','channels','channel_layout','time_base','extradata_hash')
    streams=[{k:s.get(k) for k in fields} for s in result['streams'] if s.get('codec_type') in ('audio','video')]
    if {s['codec_type'] for s in streams}!={'audio','video'}:raise Blocked('Canonical alias requires both AV streams')
    ids={s['index'] for s in streams};packets=[{k:p.get(k) for k in ('stream_index','pts','dts','duration','data_hash','flags','side_data_list')} for p in result['packets'] if p['stream_index'] in ids]
    if not packets or any(not p['data_hash'] for p in packets):raise Blocked('Compressed packet hashes unavailable')
    return {'streams':streams,'packets':packets}


def _landmark(record,nominal):
    matches=[m for m in record['measurements'] if abs(m['nominal_output_time']-nominal)<=.001]
    if len(matches)!=1:raise Blocked('Unique measured transport landmark missing')
    m=matches[0];keys=('estimated_output_time','conservative_local_window_uncertainty_seconds','empirical_lag_radius_seconds','analysis_window_seconds')
    if not all(isinstance(m.get(k),(int,float)) and math.isfinite(m[k]) for k in keys) or m.get('identifiable_single_peak') is not True or m['conservative_local_window_uncertainty_seconds']<m['empirical_lag_radius_seconds']+m['analysis_window_seconds']/2:raise Blocked('Transport landmark not empirically identifiable/bounded')
    return m


def _bounds(edit,record,physical):
    samples=physical.get('continuity_samples',[])
    if not samples or any(not isinstance(s.get('output_lag_seconds'),(int,float)) or not math.isfinite(s['output_lag_seconds']) or abs(s['output_lag_seconds'])>.05 or not math.isfinite(s.get('correlation',float('nan'))) or s['correlation']<.95 for s in samples) or physical.get('unexplained_near_silent_200ms_bins')!=[]:raise Blocked('Validated final mux continuity lag required')
    lag=max(0.,max(s['output_lag_seconds'] for s in samples));rows=[]
    for i,limit in ((0,4.5),(1,8.5)):
        mark=_landmark(record,edit['transformed_cues'][i]['end']);upper=mark['estimated_output_time']+mark['conservative_local_window_uncertainty_seconds']+lag
        if upper>limit:raise Blocked('Final mux phrase completion exceeds opening limit')
        rows.append({'line_count':i+1,'measured_estimated_end':mark['estimated_output_time'],'empirical_uncertainty':mark['conservative_local_window_uncertainty_seconds'],'actual_positive_mux_lag':lag,'conservative_upper':upper,'limit':limit})
    ending=_landmark(record,edit['transformed_cues'][-1]['end']);ending_upper=ending['estimated_output_time']+ending['conservative_local_window_uncertainty_seconds']+lag
    if ending_upper>physical['duration']:raise Blocked('Final encoded duration truncates complete ending bound')
    onset=_landmark(record,edit['transformed_cues'][0]['start'])
    return {'opening':rows,'onset_estimate_with_mux_lag':onset['estimated_output_time']+lag,'whole_ending_upper':ending_upper,'complete_authored_lines':len(edit['transformed_cues'])}


def audit(root,payload=None):
    from .short_render_source import verify
    root=Path(root);binding,plan=_binding(root);target=root/'qa/encoded-short-opening-boundary-verification.json'
    if not binding['applicable']:
        result={'status':'NOT_APPLICABLE_NONLOCAL_PLAN','binding':binding,'existing_gates_waived':False};write(target,result);return result
    if target.exists():
        old=read(target)
        if old.get('status')=='FINAL_ENCODED_SHORT_TRANSPORT_AND_ALIAS_IDENTITY_PASS' and old.get('binding')==binding:return old
    physical=read(root/'qa/encoded-audio-source-binding.json');transport=read(root/'qa/short-tempo-transport-measurements.json')
    if physical.get('normal_agent_physical_audit') is not True or physical.get('source_sha256')!=digest(selected_music(root)) or len(physical.get('shorts',[]))!=2 or physical.get('master_audio_sha256')!=digest(root/'audio/master.wav') or physical.get('mastering_receipt_sha256')!=digest(root/'audio/mastering.json'):raise Blocked('Actual current physical producer receipt required')
    rows=[]
    for n,cut in enumerate(plan['shorts'],1):
        checked=verify(root,cut);edit=checked['edit'];movie=root/f'edit/unbranded/short-0{n}-v2.mp4';alias=root/f'edit/unbranded/part-{n}.mp4';mp=artifact(root,cut['audio_edit_map'])
        candidates=[p for p in physical['shorts'] if p.get('sha256')==digest(movie) and Path(p['file']).resolve()==movie.resolve()]
        if len(candidates)!=1:raise Blocked('Physical proof belongs to another encoded source')
        row=candidates[0]
        if row.get('derivative_source_sha256')!=edit['output_sha256'] or row.get('edit_map_sha256')!=digest(mp) or row.get('receipt_sha256')!=digest(movie.with_suffix('.subscribe.json')):raise Blocked('Physical derivative/CTA binding changed')
        for path in (movie,alias):
            if read(path.with_suffix('.subscribe.json')).get('master_sha256')!=digest(path):raise Blocked('Final CTA receipt hash changed')
        records=[r for r in transport['records'] if r.get('output_sha256')==edit['output_sha256'] and r.get('edit_map_sha256')==digest(mp)]
        if len(records)!=1 or records[0].get('source_reconstruction_exact_pcm') is not True or records[0].get('peak_identifiability_policy')!='single-lobe-v1' or records[0].get('source_sha256')!=digest(selected_music(root)) or records[0].get('intermediate_sha256')!=digest(mp.parent/'gap-edited.wav'):raise Blocked('Exact PCM single-lobe transport proof required')
        measured=_bounds(edit,records[0],row);original_packets=_packets(movie);alias_packets=_packets(alias)
        if original_packets!=alias_packets:raise Blocked('Canonical alias ordered audio/video payload or clocks differ')
        rows.append({'id':cut['id'],'final_sha256':digest(movie),'alias_sha256':digest(alias),'ordered_av_packet_identity_sha256':fingerprint(original_packets),'measurements':measured,'complete_section_verified':True})
    current,_=_binding(root)
    if current!=binding:raise Blocked('Final media/evidence changed during audit')
    result={'status':'FINAL_ENCODED_SHORT_TRANSPORT_AND_ALIAS_IDENTITY_PASS','binding':binding,'shorts':rows,'new_decode':False,'new_ASR':False,'audible_listening_performed':False,'phonetic_certification':False}
    write(target,result);return result


def require_current(root):
    binding,_=_binding(root)
    if not binding['applicable']:return {'status':'NOT_APPLICABLE_NONLOCAL_PLAN','existing_gates_waived':False}
    result=read(Path(root)/'qa/encoded-short-opening-boundary-verification.json')
    if result.get('status')!='FINAL_ENCODED_SHORT_TRANSPORT_AND_ALIAS_IDENTITY_PASS' or result.get('binding')!=binding:raise Blocked('Final encoded Short transport/alias proof missing or stale')
    return result
