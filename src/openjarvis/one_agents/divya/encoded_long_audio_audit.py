"""Generic sealed Long source/clock/bell measurements; never listening certification."""
import math
from pathlib import Path
from .core import read,write,digest,fingerprint,selected_music,Blocked
from .encoded_audio_audit import pcm,probe,inspect,compare,segment,validate_measurements,RATE

VERSION='shloka-encoded-long-audio-v1'

def audit(root,payload=None):
    root=Path(root);payload=payload or {};m=read(root/'mission.json')
    if m.get('brand')!='shloka_by_shloka' or m.get('channel_id')!='UCBT4mvZShb768lDFc6NcUvw':raise Blocked('Exact Shloka Long channel required')
    source=selected_music(root);master=root/'audio/master.wav';movie=root/'edit/unbranded/master.mp4'
    if source.suffix.lower()!='.wav':raise Blocked('Native approved WAV Long source required')
    from .native_wav import validate
    validate(source)
    expected=digest(movie)
    if payload.get('master_sha256',expected)!=expected:raise Blocked('Requested final Long hash changed')
    from .publishing import require_subscribe_cta
    require_subscribe_cta(movie)
    reportpath=root/'qa/encoded-long-audio-source-binding.json';receipt=root/'edit/unbranded/subscribe-overlay-report.json'
    schedule=read(receipt);mastering=root/'audio/mastering.json';cuepath=root/'edit/v2/caption-cues.json';beatpath=root/'edit/v2/beat-map.json'
    native_sha=digest(source)
    if read(mastering).get('source_sha256')!=native_sha or read(beatpath).get('source_sha256')!=native_sha:raise Blocked('Mastering/Long plan belongs to another source')
    cues=read(cuepath)
    if [c.get('text') for c in cues]!=m['lyrics']:raise Blocked('Long captions differ from approved authored lyrics')
    duration=float(schedule['duration_seconds']);offset=float(schedule['bell_click_offset_seconds'])
    if not math.isfinite(duration) or duration<=0 or not math.isfinite(offset) or offset<=0:raise Blocked('Invalid Long CTA clock')
    starts=[float(x['start']) for x in schedule['placements']]
    if len(starts)!=3 or starts!=sorted(set(starts)) or any(not math.isfinite(t) or not 0<=t<t+offset+.95<=duration for t in starts):raise Blocked('Three valid complete bell windows required')
    if [float(x) for x in schedule.get('cue_seconds',[])]!=starts:raise Blocked('Long click/CTA plan clock differs')
    prior=0.
    for cue in cues:
        a,b=float(cue['start']),float(cue['end'])
        if not all(math.isfinite(v) for v in (a,b)) or not prior<=a<b<=duration:raise Blocked('Long caption clock invalid')
        prior=b
    bell=root/'edit/unbranded/subscribe/subscribe-bell.wav'
    binding={'version':VERSION,'source_sha256':native_sha,'master_sha256':digest(master),'encoded_sha256':expected,
             'cta_sha256':digest(receipt),'bell_sha256':digest(bell),'mastering_sha256':digest(mastering),'cue_sha256':digest(cuepath),
             'beat_plan_sha256':digest(beatpath),'lyrics_sha256':fingerprint(m['lyrics'])}
    key=fingerprint(binding)
    if reportpath.exists():
        saved=read(reportpath)
        if saved.get('binding_sha256')==key:
            validate_measurements(saved['long'])
            return {'status':'PHYSICAL_LONG_SOURCE_AND_THREE_BELLS_VERIFIED','receipt':str(reportpath),'receipt_sha256':digest(reportpath),'reused':True,'new_decode':False,'new_asr':False,'new_listening_claim':False}
        archive=root/'qa/history'/('encoded-long-audio-'+digest(reportpath)+'.json')
        if not archive.exists():write(archive,saved)
    native=pcm(source);reference=pcm(master)
    source_duration=len(native)/RATE;master_duration=len(reference)/RATE
    if abs(source_duration-duration)>.15 or abs(master_duration-duration)>.15:raise Blocked('Long native/master duration changed')
    samples=[]
    for fraction in (.2,.5,.8):
        t=max(0,min(duration-3.8,duration*fraction));v,_=compare(segment(native,t,3.8),segment(reference,t,3.8))
        if not math.isfinite(v['correlation']) or v['correlation']<.95 or abs(v['output_lag_seconds'])>.05:raise Blocked('Native to Long master continuity mismatch')
        samples.append({'at':t,**v})
    result=inspect(movie,reference,schedule,bell=pcm(bell));validate_measurements(result)
    if abs(result['duration']-duration)>.15 or len(result['cta_signal_checks'])!=3:raise Blocked('Long encoded duration/three-bell evidence incomplete')
    for n,row in enumerate(result['cta_signal_checks']):
        if abs(row['scheduled_output_at']-(starts[n]+offset))>.001:raise Blocked('Measured expected bell/click clock changed')
    result.update(receipt_sha256=digest(receipt),bell_asset_sha256=digest(bell))
    if (digest(movie)!=expected or digest(source)!=native_sha or digest(master)!=binding['master_sha256']
        or digest(receipt)!=binding['cta_sha256'] or digest(cuepath)!=binding['cue_sha256'] or digest(beatpath)!=binding['beat_plan_sha256']
        or digest(bell)!=binding['bell_sha256'] or digest(mastering)!=binding['mastering_sha256']
        or fingerprint(read(root/'mission.json')['lyrics'])!=binding['lyrics_sha256']):raise Blocked('Long source/plan changed during audit')
    value={'status':'FINAL_LONG_SOURCE_AND_THREE_BELLS_TECHNICALLY_VERIFIED','version':VERSION,'binding_sha256':key,'source_binding':binding,
           'source_sha256':native_sha,'master_audio_sha256':binding['master_sha256'],'mastering_receipt_sha256':binding['mastering_sha256'],
           'native_to_master_samples':samples,'long':result,'normal_agent_physical_audit':True,'actual_audible_listening_performed':False,
           'phonetic_PASS':False,'new_owner_derivative_listening_claim':False,'new_asr':False}
    write(reportpath,value)
    return {'status':'PHYSICAL_LONG_SOURCE_AND_THREE_BELLS_VERIFIED','receipt':str(reportpath),'receipt_sha256':digest(reportpath),'reused':False,'new_asr':False,'new_listening_claim':False}
