"""Generic source-bound sequential raw-word timing proposals; never auto-adoption."""
import math,wave
from functools import lru_cache
from pathlib import Path
from .core import read,write,digest,fingerprint,selected_music,Blocked
from difflib import SequenceMatcher
import unicodedata

def normalize(s):return ''.join(c for c in unicodedata.normalize('NFC',s) if unicodedata.category(c)[0] in 'LMN')
def similarity(a,b):return SequenceMatcher(None,normalize(a),normalize(b),autojunk=False).ratio()
def split_words(left,right,words):
 ranked=sorted([(similarity(left,''.join(w['word'] for w in words[:j]))+similarity(right,''.join(w['word'] for w in words[j:])),j) for j in range(1,len(words))],reverse=True)
 return ranked[0][1],ranked[0][0]-(ranked[1][0] if len(ranked)>1 else 0)
def refine(texts,words,bounds):
 bounds=list(bounds);changes=[]
 for iteration in range(4):
  changed=False
  for i in range(1,len(bounds)-1):
   a,b=bounds[i-1],bounds[i+1];split,margin=split_words(texts[i-1],texts[i],words[a:b]);new=a+split
   if new!=bounds[i]:changes.append({'boundary_after_occurrence':i,'old_raw_boundary':bounds[i],'new_raw_boundary':new,'margin':margin});bounds[i]=new;changed=True
  if not changed:break
 return bounds,changes

def build(texts,words,duration):
 if not texts or not words or not math.isfinite(duration) or duration<=0:raise Blocked('Nonempty lyrics/rawwords and actual finite duration required')
 prior=0.
 for w in words:
  if not isinstance(w.get('word'),str) or not w['word'].strip() or not all(math.isfinite(w[k]) for k in ('start','end')) or not 0<=w['start']<w['end']<=duration or w['start']<prior:raise Blocked('Raw word membership/clock invalid or overlapping')
  prior=w['end']
 N=len(texts);M=len(words);max_words=max(len(t.split())+5 for t in texts)
 @lru_cache(None)
 def partition(i,j):
  if i==N:return (0.,[]) if j==M else None
  n=len(texts[i].split());opts=[]
  for k in range(max(1,n-3),n+6):
   if j+k>M:break
   remain=M-j-k
   if not N-i-1<=remain<=(N-i-1)*max_words:continue
   tail=partition(i+1,j+k)
   if tail is None:continue
   sim=similarity(texts[i],''.join(w['word'] for w in words[j:j+k]));opts.append((sim*n-.025*abs(k-n)+tail[0],[j+k]+tail[1]))
  return max(opts,key=lambda x:x[0]) if opts else None
 solution=partition(0,0)
 if solution is None:raise Blocked('No complete measured sequential partition; operator timing review required')
 bounds,changes=refine(texts,words,[0]+solution[1]);rows=[];issues=[]
 for occurrence,text in enumerate(texts):
  start,end=bounds[occurrence:occurrence+2];obs=words[start:end];auth=text.split();n=len(auth);q=len(obs)
  @lru_cache(None)
  def group(i,j):
   if i==n and j==q:return (0.,[])
   choices=[]
   for a in range(1,min(3,n-i)+1):
    for b in range(1,min(3,q-j)+1):
     tail=group(i+a,j+b)
     if tail is None:continue
     sim=similarity(''.join(auth[i:i+a]),''.join(w['word'] for w in obs[j:j+b]));g={'indices':list(range(i,i+a)),'raw_word_indices':list(range(start+j,start+j+b)),'start':obs[j]['start'],'end':obs[j+b-1]['end'],'observed':' '.join(w['word'] for w in obs[j:j+b]),'similarity':round(sim,4),'internal_boundaries':'single_authored_word' if a==1 else 'unresolved_measured_group'};choices.append((sim*a-.08*(a+b-2)+tail[0],[g]+tail[1]))
   return max(choices,key=lambda x:x[0]) if choices else None
  sol=group(0,0);assert sol
  groups=[]
  for g in sol[1]:
   ai,ri=g['indices'],g['raw_word_indices']
   if len(ai)==len(ri)>1 and all(similarity(auth[i],words[j]['word'])>=.65 for i,j in zip(ai,ri)):
    groups += [{'indices':[i],'raw_word_indices':[j],'start':words[j]['start'],'end':words[j]['end'],'observed':words[j]['word'],'similarity':round(similarity(auth[i],words[j]['word']),4),'internal_boundaries':'single_authored_word'} for i,j in zip(ai,ri)]
   else:groups.append(g)
  row={'occurrence':occurrence+1,'text':text,'start':obs[0]['start'],'end':obs[-1]['end'],'measured_words':[dict(w,raw_word_index=start+k) for k,w in enumerate(obs)],'word_groups':groups,'unresolved_authored_indices':[],'similarity':similarity(text,''.join(w['word'] for w in obs)),'timing_source':'UNCONDITIONED_LOCAL_ASR_RAW_WORD_UNIONS','uncertainty':'Measured raw boundaries; fuzzy orthographic mapping is not independent phonetic certification'};rows.append(row)
  for w in row['measured_words']:
   if not all(math.isfinite(w[k]) for k in ['start','end']) or not 0<=w['start']<w['end']<=duration:issues.append({'occurrence':occurrence+1,'invalid_measured_word':w})
 for a,b in zip(rows,rows[1:]):
  if a['end']>b['start']:issues.append({'overlap_after':a['occurrence']})
 if issues:raise Blocked('Measured sequential timing has invalid clocks')
 verify(texts,words,rows,duration)
 return rows,changes

def verify(texts,words,rows,duration):
 if len(rows)!=len(texts):raise Blocked('Missing authored occurrence')
 rawused=[]
 for i,row in enumerate(rows):
  if row['occurrence']!=i+1 or row['text']!=texts[i]:raise Blocked('Occurrence/order changed')
  indices=[w['raw_word_index'] for w in row['measured_words']]
  for w,j in zip(row['measured_words'],indices):
   if j>=len(words) or j<0 or any(w[k]!=words[j][k] for k in ('word','start','end')):raise Blocked('Fabricated raw measurement')
  if row['start']!=words[indices[0]]['start'] or row['end']!=words[indices[-1]]['end']:raise Blocked('Cue boundary not measured union')
  authored=[j for g in row['word_groups'] for j in g['indices']]
  if authored!=list(range(len(texts[i].split()))):raise Blocked('Authored groups not complete/ordered')
  grouped=[]
  for g in row['word_groups']:
   gi=g['raw_word_indices'];grouped+=gi
   if gi!=list(range(gi[0],gi[-1]+1)) or any(j not in indices for j in gi):raise Blocked('Group raw membership invalid')
   ws=[words[j] for j in gi]
   if g['start']!=ws[0]['start'] or g['end']!=ws[-1]['end'] or g['observed']!=' '.join(w['word'] for w in ws):raise Blocked('Group invents internal clocks/text')
  if grouped!=indices:raise Blocked('Raw group coverage/order invalid')
  rawused+=indices
 if rawused!=list(range(len(words))):raise Blocked('Raw stream not exactly covered')
 return True

def propose(root,payload=None):
 root=Path(root);payload=payload or {};m=read(root/'mission.json');audio=selected_music(root);rawpath=root/'audio/local-transcript.json';cues=root/'lyrics-cues.json';raw=read(rawpath)
 hashes={'audio_sha256':digest(audio),'raw_transcript_sha256':digest(rawpath),'canonical_input_cue_sha256':digest(cues),'lyrics_sha256':fingerprint(m['lyrics'])}
 if raw.get('audio_sha256')!=hashes['audio_sha256']:raise Blocked('Raw transcript refers to another source audio')
 for key,value in hashes.items():
  if key in payload and payload[key]!=value:raise Blocked('Requested sequential source/hash stale: '+key)
 with wave.open(str(audio),'rb') as wav:duration=wav.getnframes()/wav.getframerate()
 words=[w for s in raw['segments'] for w in s.get('words',[])];rows,changes=build(m['lyrics'],words,duration)
 weak=[{'occurrence':x['occurrence'],'similarity':x['similarity']} for x in rows if x['similarity']<.8]
 directory=Path(payload.get('output_dir','qa'))
 if directory.is_absolute() or '..' in directory.parts or not directory.parts or directory.parts[0]!='qa':raise Blocked('Proposal output must remain inside episode qa directory')
 path=root/directory/'caption-timing-candidate.json'
 if digest(audio)!=hashes['audio_sha256'] or digest(rawpath)!=hashes['raw_transcript_sha256'] or digest(cues)!=hashes['canonical_input_cue_sha256']:raise Blocked('Input changed during alignment')
 candidate={'status':'PROPOSED_SEQUENTIAL_TIMING_REVIEW_REQUIRED',**hashes,'raw_transcript_path':'audio/local-transcript.json','lyrics':m['lyrics'],'duration':duration,'cues':rows,'diagnostic':{'method':'Global monotonic lexical partition on flattened measured stream; local cross-segment joins','boundary_refinements':changes,'weak_lexical_occurrences':weak,'all_raw_words_used_once':True,'first_word_prefix_certified':False,'independent_phonetic_pass':False,'new_asr_performed':False,'technical_adoption_authorized':False}}
 write(path,candidate)
 result={'status':'TIMING_REVIEW_REQUIRED','candidate_path':str(path),'candidate_sha256':digest(path),**hashes,'lines':len(rows),'groups':sum(len(x['word_groups']) for x in rows),'weak_lexical_occurrences':weak,'first_word_prefix_review_required':True,'automatic_render_allowed':False,'new_asr_performed':False}
 write(root/directory/'sequential-timing-proposal-evidence.json',result);return result
