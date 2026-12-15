"""Source-bound technical caption adoption; never certifies pronunciation."""
from pathlib import Path
import math,subprocess,json
from difflib import SequenceMatcher
from .audio_prepare import _norm
from .core import Blocked,read,write,digest,selected_music


def _duration(path):
    data=json.loads(subprocess.run(['ffprobe','-v','error','-show_entries','format=duration','-of','json',str(path)],capture_output=True,check=True).stdout)
    return float(data['format']['duration'])

def _key(w):return (w['word'],float(w['start']),float(w['end']))

def adopt(root,payload):
    root=Path(root);path=root/'qa/proposed-long-timing/caption-mapping.json'
    if payload.get('technical_adoption_authorized') is not True or not str(payload.get('authorization_reference') or '').strip():
        raise Blocked('Explicit technical adoption authorization required')
    if payload.get('candidate_sha256')!=digest(path):raise Blocked('Caption candidate changed')
    candidate=read(path);mission=read(root/'mission.json');raw=root/'audio/local-transcript.json';audio=selected_music(root)
    if candidate.get('audio_sha256')!=digest(audio) or candidate.get('raw_transcript_sha256')!=digest(raw):raise Blocked('Caption source or raw transcript changed')
    eq=root/'runtime/native-wav-pcm-equivalence.json'
    if candidate.get('same_id_equivalence_sha256')!=digest(eq):raise Blocked('WAV equivalence evidence changed')
    conditioned=root/'qa/script-conditioned-opening/candidate-second.json'
    if candidate.get('conditioned_candidate_sha256')!=digest(conditioned):raise Blocked('Conditioned timing evidence changed')
    rows=candidate.get('cues') or [];lyrics=mission['lyrics']
    if len(rows)!=len(lyrics) or len(rows)!=30:raise Blocked('Complete approved30line mapping required')
    duration=_duration(audio)
    if not math.isfinite(duration) or duration<=0:raise Blocked('Invalid source duration')
    sources=[read(conditioned),read(raw)]
    source_words=[[w for seg in source.get('segments',[]) for w in seg.get('words',[])] for source in sources]
    previous=0.;out=[];diagnostic=[]
    for i,(row,text) in enumerate(zip(rows,lyrics),1):
        if row.get('occurrence')!=i or row.get('text')!=text:raise Blocked('Caption text or occurrence changed')
        start,end=float(row['start']),float(row['end'])
        if not all(math.isfinite(x) for x in (start,end)) or not 0<=previous<=start<end<=duration:raise Blocked('Invalid measured cue clock')
        measured=row.get('measured_words') or [];trusted=source_words[0 if i<=4 else 1];keys=[_key(w) for w in trusted];positions=[]
        for w in measured:
            a,b=float(w['start']),float(w['end'])
            if not all(math.isfinite(x) for x in (a,b)) or not start<=a<b<=end:raise Blocked('Invalid measured word clock')
            try:pos=keys.index(_key(w))
            except ValueError:raise Blocked('Candidate word does not match bound measurement')
            if positions and pos!=positions[-1]+1:raise Blocked('Candidate measurements must be contiguous')
            positions.append(pos)
        if not measured or start!=float(measured[0]['start']) or end!=float(measured[-1]['end']):raise Blocked('Cue must use actual measured endpoints')
        groups=row.get('word_groups') or [];covered=set();prior=start
        for g in groups:
            a,b=float(g['start']),float(g['end']);indices=g['indices']
            if not all(math.isfinite(x) for x in (a,b)) or not start<=a<b<=end or a<prior-1e-7:raise Blocked('Invalid measured group clock')
            if not indices or covered.intersection(indices) or any(not isinstance(n,int) or not 0<=n<len(text.split()) for n in indices):raise Blocked('Invalid measured group indices')
            if not str(g.get('observed') or '').strip():raise Blocked('Measured group lacks observation')
            matches=False
            for first in range(len(measured)):
                for last in range(first+1,len(measured)+1):
                    observed=' '.join(w['word'] for w in measured[first:last])
                    if a==float(measured[first]['start']) and b==float(measured[last-1]['end']) and observed==g['observed']:matches=True
            if not matches:raise Blocked('Group boundary or text not derived from contiguous measured words')
            prior=b;covered.update(indices)
        if [j for g in groups for j in g['indices']]!=list(range(len(text.split()))) or covered!=set(range(len(text.split()))) or row.get('unresolved_authored_indices'):raise Blocked('Unresolved authored word timing requires review')
        expected_provenance='SCRIPT_CONDITIONED_LOCAL_CROP' if i<=4 else 'UNCONDITIONED_MP3_ASR_TRANSFERRED_VIA_SAME_ID_WAV_EQUIVALENCE'
        if row.get('timing_provenance')!=expected_provenance:raise Blocked('Timing provenance changed')
        out.append({**row,'timing_source':expected_provenance,'technical_adoption_only':True,'independent_pronunciation_verification':False})
        diagnostic.append({'occurrence':i,'expected':text,'observed_asr':' '.join(w['word'] for w in row['measured_words']),'start':start,'end':end,'character_similarity':SequenceMatcher(None,_norm(text),_norm(' '.join(w['word'] for w in measured)),autojunk=False).ratio(),'status':'TECHNICALLY_ADOPTED_LISTENING_UNCERTAINTY_RETAINED','timing_provenance':expected_provenance})
        previous=end
    effective=root/'qa/effective-word-timing.json'
    source={'status':'TECHNICALLY_ADOPTED_CONDITIONED_TIMING_NOT_INDEPENDENT_VERIFICATION','audio_sha256':digest(audio),'raw_transcript_sha256':digest(raw),'candidate_sha256':digest(path),'equivalence_sha256':digest(eq),'conditioned_candidate_sha256':digest(conditioned),'authorization_reference':payload['authorization_reference'],'new_asr_performed':False,'human_listening_claim':False,'cues':out,'segments':[{'start':c['start'],'end':c['end'],'text':c['text'],'words':c['measured_words'],'timing_provenance':c['timing_provenance']} for c in out]}
    write(effective,source)
    write(root/'lyrics-cues.json',[{k:c[k] for k in ('start','end','text','timing_source')} for c in out])
    write(root/'qa/caption-alignment-diagnostic.json',{'status':source['status'],'audio_sha256':source['audio_sha256'],'transcript_sha256':digest(raw),'raw_transcript_sha256':digest(raw),'effective_word_timing_path':'qa/effective-word-timing.json','effective_word_timing_sha256':digest(effective),'candidate_sha256':digest(path),'independent_pronunciation_verification':False,'human_listening_claim':False,'occurrences':diagnostic})
    return {'status':source['status'],'lines':len(out),'groups':sum(len(c['word_groups']) for c in out),'effective_word_timing_path':str(effective),'cue_sha256':digest(root/'lyrics-cues.json'),'raw_transcript_unchanged':digest(raw)==candidate['raw_transcript_sha256'],'source_audio_unchanged':digest(audio)==candidate['audio_sha256'],'additional_music_credits':0}
