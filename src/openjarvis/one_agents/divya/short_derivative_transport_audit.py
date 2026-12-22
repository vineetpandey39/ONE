"""Physical pre/post-tempo spectral transport; no ASR or algebra-only proof."""
from pathlib import Path
import subprocess
import numpy as np
from scipy.io import wavfile
from scipy.signal import stft
from .core import read,write,digest,fingerprint,selected_music,Blocked

def features(path):
 raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(path),'-ar','16000','-ac','1','-f','f32le','-'])
 pcm=np.frombuffer(raw,dtype=np.float32)
 if len(pcm)<1600 or np.sqrt(np.mean(pcm**2))<1e-5:raise Blocked('Silent or empty derivative audio')
 f,t,z=stft(pcm,fs=16000,nperseg=1024,noverlap=944);m=np.log1p(np.abs(z[(f>=100)&(f<=5000)])*100);m/=np.linalg.norm(m,axis=0,keepdims=True)+1e-12
 return t,m,len(pcm)/16000

def source_pcm_proof(source,intermediate,edit):
 rate,pcm=wavfile.read(source);r2,actual=wavfile.read(intermediate)
 if rate!=r2 or not np.issubdtype(pcm.dtype,np.integer):raise Blocked('Native PCM format/rate mismatch')
 scale=float(np.iinfo(pcm.dtype).max);pcm=pcm.astype(np.float64)/scale;pieces=[pcm[round(s['source_start']*rate):round(s['source_end']*rate)] for s in edit['spans']]
 if not pieces or any(len(x)==0 for x in pieces):raise Blocked('Invalid source PCM spans')
 joined=pieces[0]
 for piece,cut in zip(pieces[1:],edit['cuts']):
  n=round(cut['crossfade_seconds']*rate)
  if n<=0 or min(len(joined),len(piece))<n:raise Blocked('Invalid measured rest crossfade')
  fade=np.linspace(0,1,n);fade=fade[:,None] if joined.ndim>1 else fade;joined=np.concatenate((joined[:-n],joined[-n:]*(1-fade)+piece[:n]*fade,piece[n:]))
 n=round(.006*rate);fade=np.linspace(0,1,n);fade=fade[:,None] if joined.ndim>1 else fade
 if edit['transformed_cues'][0]['start']>0:joined[:n]*=fade
 joined[-n:]*=fade[::-1]
 expected=np.clip(joined*scale,-scale,scale).astype(actual.dtype)
 if expected.shape!=actual.shape or not np.array_equal(expected,actual):raise Blocked('Pre-tempo PCM is not exact measured source/rest-edit reconstruction')
 return {'sample_rate':rate,'frames':len(actual),'source_reconstruction_exact_pcm':True}

def identify_peak(results):
 scores=np.array([x[0] for x in results]);lags=np.array([x[1] for x in results]);best=int(np.argmax(scores));score=float(scores[best]);shift=float(lags[best]);contrast=float(score-np.min(scores))
 if score<.90 or abs(shift)>.055 or contrast<.003:raise Blocked('Actual transport landmark ambiguous/flat or outside lag tolerance')
 # Near-optimal lags must form one identifiable local lobe, not competing peaks.
 near=np.flatnonzero(scores>=score-max(.0005,contrast*.10))
 if len(near)==0 or np.any(np.diff(near)>1):raise Blocked('Repeated/competing spectral landmark lag peaks')
 if near[0]==0 or near[-1]==len(scores)-1:raise Blocked('Landmark uncertainty reaches searched lag boundary')
 radius=float(max(abs(lags[near]-shift)))
 # 1ms interpolation/search is not measurement precision. Include half64ms
 # analysis window plus half5ms feature hop, in addition to empirical lag radius.
 uncertainty=radius+.032+.0025
 if uncertainty>.080:raise Blocked('Spectral landmark lag interval too broad for bounded timing proof')
 return score,shift,{'peak_contrast':contrast,'near_peak_lag_interval_seconds':[float(lags[near[0]]),float(lags[near[-1]])],'empirical_lag_radius_seconds':radius,'conservative_local_window_uncertainty_seconds':uncertainty,'analysis_window_seconds':.064,'feature_hop_seconds':.005,'search_grid_seconds':.001,'identifiable_single_peak':True}

def measure(intermediate,output,edit):
 a,af,ad=features(intermediate);b,bf,bd=features(output);tempo=float(edit['tempo'])
 if abs(bd-edit['output_duration'])>.03 or abs(bd-ad/tempo)>.15:raise Blocked('Truncated or invalid post-tempo duration')
 marks=sorted(set([edit['output_first_word_lead'],edit['first_line_complete'],edit['two_lines_complete']]+[x['start'] for x in edit['transformed_cues'][2:]]+[edit['transformed_cues'][-1]['end']]))
 checks=[]
 for nominal in marks:
  grid=np.arange(max(.04,nominal-.35),min(bd-.03,nominal+.35),.01)
  if len(grid)<5:raise Blocked('Insufficient actual waveform landmark support')
  src=np.array([np.interp(grid*tempo,a,row) for row in af]);src/=np.linalg.norm(src,axis=0,keepdims=True)+1e-12;results=[]
  for shift in np.arange(-.06,.061,.001):
   out=np.array([np.interp(grid+shift,b,row) for row in bf]);out/=np.linalg.norm(out,axis=0,keepdims=True)+1e-12;results.append((float(np.mean(np.sum(src*out,axis=0))),float(shift)))
  score,shift,identifiability=identify_peak(results)
  checks.append({'nominal_output_time':nominal,'estimated_output_time':nominal+shift,'best_spectral_transport_shift_seconds':shift,'cosine_similarity':score,'spectral_residual':1-score,'resolution_seconds':.005,'search_grid_seconds':.001,**identifiability})
 return {'peak_identifiability_policy':'single-lobe-v1','measurements':checks,'pretempo_pcm_duration':ad,'actual_output_pcm_duration':bd,'analysis_sample_rate':16000,'actual_landmarks_measured':True}

def audit(root,payload=None):
 root=Path(root);payload=payload or {};specs=payload.get('derivatives');parent=root/'audio/short-derivatives'
 if specs is None:specs=[{'name':p.parent.name} for p in parent.glob('*/edit-map.json') if (p.parent/'agent-preparation.json').exists()]
 if not specs:raise Blocked('Actual agent-prepared derivative maps required')
 path=root/'qa/short-tempo-transport-measurements.json';prior=read(path).get('records',[]) if path.exists() else [];records=[];source=selected_music(root)
 for spec in specs:
  name=spec['name']
  if Path(name).name!=name or name in ('.','..'):raise Blocked('Owned derivative directory required')
  folder=parent/name;mp=folder/'edit-map.json';e=read(mp);inter=folder/'gap-edited.wav';output=folder/'audio.wav'
  if e['source_sha256']!=digest(source) or e['raw_transcript_sha256']!=digest(root/'audio/local-transcript.json') or e['canonical_cues_sha256']!=digest(root/'lyrics-cues.json') or e['lyrics_sha256']!=fingerprint(read(root/'mission.json')['lyrics']) or e['output_sha256']!=digest(output):raise Blocked('Actual derivative source/map/audio bindings changed')
  binding={'name':name,'source_sha256':digest(source),'output_sha256':digest(output),'intermediate_sha256':digest(inter),'edit_map_sha256':digest(mp)}
  cached=next((x for x in prior if all(x.get(k)==v for k,v in binding.items()) and x.get('actual_landmarks_measured') is True and x.get('peak_identifiability_policy')=='single-lobe-v1'),None)
  if cached:records.append(cached);continue
  proof=source_pcm_proof(source,inter,e);measured=measure(inter,output,e)
  if any(digest(p)!=binding[k] for p,k in [(source,'source_sha256'),(inter,'intermediate_sha256'),(output,'output_sha256'),(mp,'edit_map_sha256')]):raise Blocked('PCM sources changed during audit')
  records.append({**binding,**proof,**measured,'not_phonetic_alignment':True,'method':'Exact native source/rest-edit PCM reconstruction + measured 64ms STFT/5ms-hop pitch-spectrum landmarks across actual FFmpeg atempo output;1ms interpolated shiftsearch±60ms, NOT1ms measurement precision; empiricallagloberadius+32msanalysis-halfwindow+2.5mshop-halfwidth uncertainty.'})
 write(path,{'records':records,'new_ASR':False,'phonetic_certified':False,'new_provider_calls':0});return {'status':'ACTUAL_DERIVATIVE_TRANSPORT_MEASURED','receipt':str(path),'receipt_sha256':digest(path),'records':len(records),'new_ASR':False}