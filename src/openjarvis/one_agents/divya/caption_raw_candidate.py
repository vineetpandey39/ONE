"""Technical raw-ASR caption correction with immutable prior-cue lineage."""
from pathlib import Path
import json,math,subprocess,shutil
from .core import read,write,digest,selected_music,Blocked

def adopt(root,payload):
 root=Path(root);path=root/'qa/caption-timing-candidate.json'
 if payload.get('technical_adoption_authorized') is not True or not str(payload.get('authorization_reference') or '').strip():raise Blocked('Explicit technical adoption authorization required')
 if payload.get('candidate_sha256')!=digest(path):raise Blocked('Caption candidate changed')
 c=read(path);m=read(root/'mission.json');rawpath=root/'audio/local-transcript.json';audio=selected_music(root);canonical=root/'lyrics-cues.json';archive=root/'lineage/captions-before-timing-correction/lyrics-cues.json';receipt=root/'runtime/raw-caption-adoption.json'
 if digest(audio)!=c['audio_sha256'] or digest(rawpath)!=c['raw_transcript_sha256']:raise Blocked('Caption source changed')
 if receipt.exists():
  prior=read(receipt)
  if prior['candidate_sha256']==digest(path) and prior['cue_sha256']==digest(canonical) and digest(archive)==c['canonical_input_cue_sha256']:return project_timing_review(root,payload,prior)
  raise Blocked('Existing caption adoption differs; review required')
 if digest(canonical)!=c['canonical_input_cue_sha256']:raise Blocked('Canonical input cues changed')
 old=read(canonical);expected_count=len(m.get('lyrics') or [])
 if not expected_count or len(old)!=expected_count or [x['text'] for x in old]!=m['lyrics'] or c['lyrics']!=m['lyrics']:raise Blocked('Authored lyrics/order changed')
 raw=read(rawpath);words=[w for s in raw['segments'] for w in s.get('words',[])];duration=float(json.loads(subprocess.run(['ffprobe','-v','error','-show_entries','format=duration','-of','json',str(audio)],capture_output=True,check=True).stdout)['format']['duration'])
 if not math.isfinite(duration) or duration<=0:raise Blocked('Invalid audio duration')
 rows=c['cues'];out=[];prior_end=0.;prior_index=-1
 if len(rows)!=expected_count:raise Blocked('Complete mission-length cue candidate required')
 for i,row in enumerate(rows):
  if row['occurrence']!=i+1 or row['text']!=m['lyrics'][i]:raise Blocked('Caption occurrence changed')
  start,end=float(row['start']),float(row['end']);measured=row['measured_words'];indices=[w['raw_word_index'] for w in measured]
  if not indices or indices!=list(range(indices[0],indices[-1]+1)) or indices[0]<=prior_index:raise Blocked('Raw word indices must be contiguous and monotonic')
  for w in measured:
   j=w['raw_word_index'];a,b=float(w['start']),float(w['end'])
   if not isinstance(j,int) or not 0<=j<len(words) or not all(math.isfinite(x) for x in (a,b)) or not 0<=a<b<=duration:raise Blocked('Invalid measured word')
   if any(w[k]!=words[j][k] for k in ('word','start','end')):raise Blocked('Raw word measurement changed')
  if not all(math.isfinite(x) for x in (start,end)) or not prior_end<=start<end<=duration or start!=measured[0]['start'] or end!=measured[-1]['end']:raise Blocked('Cue clock must use exact raw endpoints')
  groups=row['word_groups'];flat=[j for g in groups for j in g['indices']]
  if flat!=list(range(len(row['text'].split()))) or row.get('unresolved_authored_indices'):raise Blocked('All authored words require ordered measured groups')
  gp=start
  for g in groups:
   gi=g['raw_word_indices']
   if not gi or gi!=list(range(gi[0],gi[-1]+1)) or any(j not in indices for j in gi):raise Blocked('Group raw indices changed')
   ws=[words[j] for j in gi]
   if g['start']!=ws[0]['start'] or g['end']!=ws[-1]['end'] or g['observed']!=' '.join(w['word'] for w in ws) or not gp<=g['start']<g['end']<=end:raise Blocked('Group must equal contiguous raw word union')
   gp=g['end']
  out.append({**row,'timing_source':'UNCONDITIONED_LOCAL_ASR_RAW_WORD_UNIONS','technical_adoption_only':True,'independent_pronunciation_verification':False});prior_end=end;prior_index=indices[-1]
 if archive.exists() and digest(archive)!=c['canonical_input_cue_sha256']:raise Blocked('Prior cue archive differs')
 archive.parent.mkdir(parents=True,exist_ok=True)
 if not archive.exists():shutil.copy2(canonical,archive)
 effective=root/'qa/effective-word-timing.json';write(effective,{'status':'TECHNICALLY_ADOPTED_RAW_TIMING_NOT_INDEPENDENT_VERIFICATION','audio_sha256':digest(audio),'raw_transcript_sha256':digest(rawpath),'candidate_sha256':digest(path),'canonical_input_cues_path':'lineage/captions-before-timing-correction/lyrics-cues.json','canonical_input_cue_sha256':digest(archive),'authorization_reference':payload['authorization_reference'],'human_listening_claim':False,'new_asr_performed':False,'cues':out,'segments':[{'start':x['start'],'end':x['end'],'text':x['text'],'words':x['measured_words'],'timing_provenance':'UNCONDITIONED_LOCAL_ASR_RAW_WORD_UNIONS'} for x in out]})
 write(canonical,[{k:x[k] for k in ('start','end','text','timing_source','word_groups')} for x in out])
 write(root/'qa/caption-alignment-diagnostic.json',{'status':'TECHNICALLY_ADOPTED_RAW_TIMING_NOT_INDEPENDENT_VERIFICATION','audio_sha256':digest(audio),'transcript_sha256':digest(rawpath),'raw_transcript_sha256':digest(rawpath),'effective_word_timing_path':'qa/effective-word-timing.json','effective_word_timing_sha256':digest(effective),'candidate_sha256':digest(path),'human_listening_claim':False,'independent_pronunciation_verification':False,'occurrences':[{'occurrence':x['occurrence'],'expected':x['text'],'start':x['start'],'end':x['end'],'observed_asr':' '.join(w['word'] for w in x['measured_words']),'character_similarity':x['similarity'],'status':'TECHNICAL_TIMING_ADOPTED_UNCERTAINTY_RETAINED'} for x in out]})
 result={'status':'RAW_CAPTION_TIMING_TECHNICALLY_ADOPTED','candidate_sha256':digest(path),'cue_sha256':digest(canonical),'audio_sha256':digest(audio),'raw_transcript_sha256':digest(rawpath),'archived_input_cue_sha256':digest(archive),'lines':expected_count,'groups':sum(len(x['word_groups']) for x in out),'independent_phonetic_pass':False};write(receipt,result);return project_timing_review(root,payload,result)


def project_timing_review(root,payload,result):
 """Project a consumed technical decision; no onset, phonetic or encoded QC claim."""
 if not payload.get('reviewer'):return result
 from .core import require_review,fingerprint
 root=Path(root);m=read(root/'mission.json')
 if payload.get('technical_adoption_authorized') is not True or not payload.get('authorization_reference'):raise Blocked('Explicit technical timing reviewer required')
 if result.get('candidate_sha256')!=payload.get('candidate_sha256') or result.get('cue_sha256')!=digest(root/'lyrics-cues.json') or result.get('audio_sha256')!=digest(selected_music(root)):raise Blocked('Consumed timing adoption source changed')
 owner=require_review(root,'music-and-pronunciation',{'audio_sha256':result['audio_sha256'],'lyrics_sha256':fingerprint(m['lyrics'])})
 if owner.get('reviewer')!='Owner':raise Blocked('Actual source-bound owner audio review required')
 write(root/'qa/music-timing-review.json',{'status':'SOURCE_BOUND_MEASURED_TIMING_TECHNICALLY_ADOPTED','reviewer':payload['reviewer'],'authorization_reference':payload['authorization_reference'],'candidate_sha256':result['candidate_sha256'],'cue_sha256':result['cue_sha256'],'audio_sha256':result['audio_sha256'],'raw_transcript_sha256':result['raw_transcript_sha256'],'owner_audio_review_sha256':digest(root/'reviews/music-and-pronunciation.json'),'automatic_render_allowed':True,'scope':'Measured timing input gate only; all image, crop, onset, gold-marker and encoded quality gates remain required','first_word_prefix_certified':False,'independent_phonetic_pass':False,'encoded_sync_approved':False})
 return result
