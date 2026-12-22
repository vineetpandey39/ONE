"""Actual existing-file source continuity and bell measurements; no ASR/listening claims."""
import json,hashlib,subprocess,math
from pathlib import Path
import numpy as np
from scipy.signal import correlate
from .core import Blocked,read,write,digest,selected_music

RATE=16000
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))
def probe(p):return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(p)]))
def pcm(p):
    return np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-i',str(p),'-vn','-ar',str(RATE),'-ac','1','-f','f32le','-']),dtype=np.float32)
def segment(a,t,d):return a[round(t*RATE):round((t+d)*RATE)]
def compare(a,b):
    n=min(len(a),len(b));a=a[:n];b=b[:n]
    c=correlate(b,a,mode='full',method='fft');mid=n-1;r=min(800,n-1)
    lag=int(np.argmax(c[mid-r:mid+r+1]))-r
    if lag>0:a,b=a[:-lag],b[lag:]
    elif lag<0:a,b=a[-lag:],b[:lag]
    gain=float(np.dot(a,b)/max(np.dot(a,a),1e-15))
    residual=b-gain*a
    return {'correlation':float(np.corrcoef(a,b)[0,1]),'output_lag_seconds':lag/RATE,
            'linear_gain':gain,'residual_rms':float(np.sqrt(np.mean(residual**2)))},residual

def inspect(movie,reference,schedule,source_offset=0.,bell=None):
    final_hash=sha(movie)
    if schedule['master_sha256']!=final_hash:raise Blocked('Final export/CTA receipt hash mismatch')
    meta=probe(movie);duration=float(meta['format']['duration']);output=pcm(movie)
    if abs(duration-len(output)/RATE)>=.15:raise Blocked('Encoded audio duration differs from container')
    checks=[]
    for t in np.linspace(.2,max(.2,duration-4.2),7):
        if any(t<float(p['start'])+float(schedule['bell_click_offset_seconds'])+.95 and t+3.8>float(p['start'])+float(schedule['bell_click_offset_seconds']) for p in schedule['placements']):continue
        result,_=compare(segment(reference,source_offset+t,3.8),segment(output,t,3.8))
        checks.append({'output_at':float(t),'source_at':float(source_offset+t),**result})
    ctas=[]
    for p in schedule['placements']:
        t=float(p['start'])+float(schedule['bell_click_offset_seconds'])
        result,residual=compare(segment(reference,source_offset+t,.95),segment(output,t,.95))
        # Measure equal-length, bell-free windows on both sides. A single
        # transient in the music is not a representative codec noise floor.
        baseline_samples=[]
        for start in (t-4,t-3,t-2,t-1,t+1.2,t+2.2,t+3.2):
            if start<0 or start+.95>duration:continue
            if any(start< float(p['start'])+float(schedule['bell_click_offset_seconds'])+1.15
                   and start+.95>float(p['start'])+float(schedule['bell_click_offset_seconds'])
                   for p in schedule['placements']):continue
            baseline,_=compare(segment(reference,source_offset+start,.95),segment(output,start,.95))
            baseline_samples.append({'output_at':start,**baseline})
        if len(baseline_samples)<3:raise Blocked('Insufficient bell-free baseline windows')
        baseline_rms=float(np.median([x['residual_rms'] for x in baseline_samples]))
        # This detects an additional local signal. Correlation with the original
        # generated bell asset is stronger evidence than receipt flags alone.
        bell_match=None
        if bell is not None:
            bell_match,_=compare(bell[:len(residual)],residual)
        ctas.append({'scheduled_output_at':t,'source_difference':result,
            'nearby_codec_baseline_rms':baseline_rms,
            'nearby_codec_baseline_samples':baseline_samples,
            'residual_to_baseline_ratio':result['residual_rms']/max(baseline_rms,1e-10),
            'bell_asset_match':bell_match})
    if sha(movie)!=final_hash:raise Blocked('Encoded file changed during QA')
    source=segment(reference,source_offset,duration)
    bins=min(len(source),len(output))//3200
    sr=np.sqrt(np.mean(source[:bins*3200].reshape(bins,3200)**2,axis=1))
    fr=np.sqrt(np.mean(output[:bins*3200].reshape(bins,3200)**2,axis=1))
    unexplained=[round(float(i)*.2,3) for i in np.where((sr>.005)&(fr<.0001))[0]]
    return {'file':str(movie),'sha256':final_hash,'duration':duration,
        'audio_codecs':[s.get('codec_name') for s in meta['streams'] if s['codec_type']=='audio'],
        'source_offset':source_offset,'continuity_samples':checks,'cta_signal_checks':ctas,
        'unexplained_near_silent_200ms_bins':unexplained,
        'receipt_sha256':None,'audible_listening_performed':False,'phonetic_certification':False}


def validate_measurements(row):
    samples=row.get('continuity_samples') or [];ctas=row.get('cta_signal_checks') or []
    if len(samples)<3 or row.get('unexplained_near_silent_200ms_bins'):raise Blocked('Insufficient physical continuity or unexplained audio silence')
    for x in samples:
        if not all(math.isfinite(float(x[k])) for k in ('correlation','output_lag_seconds')) or x['correlation']<.95 or abs(x['output_lag_seconds'])>.05:raise Blocked('Physical source continuity mismatch')
    if not ctas:raise Blocked('Physical bell evidence missing')
    for x in ctas:
        bell=x.get('bell_asset_match') or {};values=[bell.get('correlation'),bell.get('linear_gain'),x.get('residual_to_baseline_ratio')]
        if any(not isinstance(v,(float,int)) or not math.isfinite(v) for v in values) or values[0]<.8 or values[1]<=0 or values[2]<1.5:raise Blocked('Physical added bell signal not verified')
    return True

def audit(root):
    root=Path(root);plan=read(root/'edit/v2/vocals-first-plan.json');original=selected_music(root);m=read(root/'mission.json')
    if str(m.get('music_provider','')).casefold()!='suno' or original.suffix.lower()!='.wav':raise Blocked('New original Shorts require approved Suno native WAV source')
    from .native_wav import validate
    validate(original)
    if plan.get('source_sha256')!=digest(original):raise Blocked('Physical audit source differs from current plan')
    folder=root/'edit/unbranded';master=root/'audio/master.wav';master_sha=digest(master);native_sha=digest(original);rows=[]
    if read(root/'audio/mastering.json').get('source_sha256')!=native_sha:raise Blocked('Mastering receipt belongs to another original')
    native_pcm=pcm(original);master_pcm=pcm(master);seconds=min(len(native_pcm),len(master_pcm))/RATE
    native_to_master=[{'at':float(t),**compare(segment(native_pcm,t,3.8),segment(master_pcm,t,3.8))[0]} for t in (seconds*.2,seconds*.5,seconds*.8)]
    if any(not math.isfinite(x['correlation']) or x['correlation']<.95 or abs(x['output_lag_seconds'])>.05 for x in native_to_master):raise Blocked('Original to Long master physical continuity changed')
    for n,cut in enumerate(plan['shorts'],1):
        movie=folder/f'short-0{n}-v2.mp4';receipt=movie.with_suffix('.subscribe.json');schedule=read(receipt)
        if schedule.get('source_audio_preserved') is not True or len(schedule.get('placements') or [])!=1:raise Blocked('Exact Short subscribe/source receipt required')
        if cut.get('audio_edit_map'):
            from .short_render_source import verify
            bound=verify(root,cut);reference=bound['audio_path'];offset=0.;edit_path=root/cut['audio_edit_map']
        else:reference=master;offset=float(cut['start']);edit_path=None
        bellpath=folder/'subscribe-short/subscribe-bell.wav'
        result=inspect(movie,master_pcm if reference==master else pcm(reference),schedule,offset,pcm(bellpath))
        result['bell_asset_sha256']=digest(bellpath)
        result.update(receipt_sha256=digest(receipt),derivative_source=str(reference),derivative_source_sha256=digest(reference),edit_map_sha256=digest(edit_path) if edit_path else None,original_source_sha256=native_sha,reference_clock='Exact selected Short reference clock; mechanical technical comparison only',phonetic_certification=False)
        validate_measurements(result);rows.append(result)
    if len(rows)!=2 or digest(master)!=master_sha or digest(original)!=native_sha:raise Blocked('Physical audit requires two unchanged-source Shorts')
    path=root/'qa/encoded-audio-source-binding.json';prior=read(path) if path.exists() else {}
    report={**prior,'status':'TECHNICAL_MEASUREMENTS_ONLY','source_sha256':native_sha,'master_audio_sha256':master_sha,'mastering_receipt_sha256':digest(root/'audio/mastering.json'),'shorts':rows,'new_owner_derivative_listening_claim':False,'phonetic_PASS':False,'normal_agent_physical_audit':True,'native_to_master_samples':native_to_master}
    write(path,report);return {'status':'PHYSICAL_SHORT_SOURCE_AND_BELL_VERIFIED','receipt':str(path),'receipt_sha256':digest(path),'new_asr':False,'new_listening_claim':False,'long_audio_changed':False}
