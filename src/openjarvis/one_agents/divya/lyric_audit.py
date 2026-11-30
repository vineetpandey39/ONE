"""Read-only ASR discrepancy evidence. Never repairs sung words using captions."""
import json
import unicodedata
from contextlib import closing
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from zoneinfo import ZoneInfo
from .core import Blocked, read, write, digest, mission_lock, selected_music


def tokens(text):
    text=unicodedata.normalize('NFC',text)
    return ''.join(c if unicodedata.category(c)[0] in 'LMN' else ' ' for c in text).split()


def compare(expected, observed):
    a, b = tokens(expected), tokens(observed)
    differences=[]
    for op,i,j,k,l in SequenceMatcher(None,a,b,autojunk=False).get_opcodes():
        if op!='equal':
            differences.append({'operation':op,'expected':' '.join(a[i:j]),'asr':' '.join(b[k:l])})
    return differences


def occurrence_audit(mission,transcript):
    lines=[line for section in mission.get('sections',[]) for line in section['lines']] or mission['lyrics']
    expected=[];bounds=[]
    for line in lines:
        start=len(expected);expected.extend(tokens(line));bounds.append((start,len(expected)))
    observed=[];timings=[]
    for segment in transcript['segments']:
        for word in segment.get('words',[]):
            for token in tokens(word['word']):
                observed.append(token);timings.append((word['start'],word['end']))
    mapping={};unexpected=[]
    for op,i,j,k,l in SequenceMatcher(None,expected,observed,autojunk=False).get_opcodes():
        if op=='equal':mapping.update(zip(range(i,j),range(k,l)))
        if op in ('insert','replace'):
            unexpected.append({'asr':' '.join(observed[k:l]),'start':timings[k][0] if k<l else None,
                               'end':timings[l-1][1] if k<l else None})
    rows=[]
    for n,(line,(a,b)) in enumerate(zip(lines,bounds),1):
        indices=[mapping[i] for i in range(a,b) if i in mapping]
        complete=bool(indices) and len(indices)==b-a and indices==list(range(indices[0],indices[-1]+1))
        rows.append({'occurrence':n,'expected':line,'unmatched_expected_tokens':[expected[i] for i in range(a,b) if i not in mapping],
                     'candidate_start':timings[indices[0]][0] if indices else None,
                     'candidate_end':timings[indices[-1]][1] if indices else None,
                     'status':'ASR_MATCH_NOT_HUMAN_APPROVED' if complete else 'LISTENING_REQUIRED'})
    return {'occurrences':rows,'unexpected_asr':unexpected,
            'limitation':'Global token alignment is diagnostic; repeated words and ASR errors can misalign. No automatic caption or audio approval.'}


def audit(root):
    missing=[str(path.relative_to(root)) for path in
             (root/'audio/composition.mp3',root/'audio/local-transcript.json') if not path.is_file()]
    if missing:
        raise Blocked('Post-audio lyric audit requires: '+', '.join(missing))
    transcript=read(root/'audio/local-transcript.json')
    mission=read(root/'mission.json');lines=mission['lyrics']
    findings=[]
    for seg in transcript['segments']:
        observed=seg['text'].strip()
        if not observed:continue
        candidate=max(lines,key=lambda line:SequenceMatcher(None,tokens(line),tokens(observed),autojunk=False).ratio())
        findings.append({'start':seg['start'],'end':seg['end'],'asr':observed,
                         'candidate_lyric':candidate,'differences':compare(candidate,observed),
                         'status':'LISTENING_REQUIRED','candidate_is_not_verified_alignment':True})
    source_hash=digest(selected_music(root))
    if transcript.get('audio_sha256', source_hash) != source_hash:
        raise Blocked('Local transcript is bound to a different recording')
    result={'status':'REVIEW_REQUIRED','audio_sha256':source_hash,
            'transcript_sha256':digest(root/'audio/local-transcript.json'),
            'limitations':'ASR errors and segment boundaries can create false discrepancies. No pronunciation approval inferred.',
            'segments':findings,'captions_modified':False,'full_song':occurrence_audit(mission,transcript)}
    target=root/'qa/sung-word-audit.json';write(target,result)
    return {'status':'REVIEW_REQUIRED','files':[str(target)],'segments':len(findings)}


def resume_audit(job_id, transcript_path, evidence_dir):
    """Resume the original HELIOS-commissioned audit using recovered local ASR."""
    from openjarvis.one_agents import runtime
    from openjarvis.one_agents.helios_repair_coordination import external_repair_guard
    from .floor12 import BRAND, CHANNEL

    job = runtime.get_job(job_id)
    if not job or job['agent_id'] != 'raag' or job['status'] not in {'blocked', 'failed'}:
        raise Blocked('A failed or blocked RAAG job is required')
    task = json.loads(job['task'])
    if (task.get('action'), task.get('brand'), task.get('channel_id')) != ('lyric_audit', BRAND, CHANNEL):
        raise Blocked('Only the original Shloka lyric audit may resume')
    parent = runtime.get_job(task.get('parent_job', ''))
    if (not parent or parent['agent_id'] != 'helios' or parent['status'] != 'completed'
            or json.loads(parent['result']).get('handed_to', {}).get('job_id') != job_id):
        raise Blocked('Original HELIOS dispatch could not be verified')
    root = Path(task['root'])
    transcript = read(transcript_path)
    evidence = Path(evidence_dir)
    with external_repair_guard(runtime._connect, job), mission_lock(root):
        mission = read(root/'mission.json')
        today = datetime.now(ZoneInfo('Asia/Kolkata')).date().isoformat()
        if (mission.get('mission_id'), mission.get('production_date'), mission.get('channel_id')) != (task['mission_id'], today, CHANNEL):
            raise Blocked('Current IST mission and channel binding required')
        for stop in (root/'stop.request', root/'runtime/stop.request'):
            if stop.exists():
                raise Blocked('Operator stop exists: ' + str(stop))
        with closing(runtime._connect()) as db:
            active = db.execute("SELECT task FROM jobs WHERE status IN ('running','queued','reserved')")
            if any(task['mission_id'] in row['task'] for row in active):
                raise Blocked('Same mission already has active work')
        original = root/'audio/composition.mp3'
        receipt = read(root/'runtime/music-request.json')
        if receipt.get('status') != 'COMPLETE' or receipt.get('audio_sha256') != digest(original):
            raise Blocked('Completed Music receipt must match the original audio')
        target = root/'audio/local-transcript.json'
        source_hash = digest(selected_music(root))
        transcript_hash = transcript.get('audio_sha256')
        if transcript_hash is None and Path(transcript_path).resolve() == target.resolve():
            # The original offline analyzer transcribes the mastered provider recording
            # in place and records provenance separately from the ASR output.
            imported = read(root/'audio/import-receipt.json')
            mastered = read(root/'audio/mastering.json')
            if (imported.get('sha256') == mastered.get('source_sha256') == receipt['audio_sha256']
                    and imported.get('provider_song_id') == receipt.get('song_id')
                    and receipt.get('song_id')):
                transcript_hash = receipt['audio_sha256']
        if (transcript_hash != source_hash or transcript.get('timing_source') != 'local_faster_whisper'
                or transcript.get('human_verified') is not False
                or not any(s.get('words') for s in transcript.get('segments', []))):
            raise Blocked('Recovered local transcript must contain word timings bound to the selected audio')
        if target.exists():
            if read(target) != transcript:
                raise Blocked('Existing transcript requires reconciliation')
        else:
            write(target, transcript)
        revision = digest(target)
        new = runtime.enqueue_job('raag', job['task'], mode=job['mode'], tier=job['tier'],
                                  reserved=True, dedupe_key=f'shloka-lyric-audit-resume:{job_id}:{revision}')
        write(evidence/'lyric-audit-replacement.json', {
            'previous_job':job_id, 'replacement_job':new['id'], 'mission_id':task['mission_id'],
            'parent_job':task['parent_job'], 'scope':'lyric_audit', 'transcript_sha256':revision,
            'audio_sha256':source_hash, 'provider_song_id':receipt.get('song_id'),
        })
        return new
