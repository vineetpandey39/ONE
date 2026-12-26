"""Offline, source-bound comparison of generated Suno alternatives."""
from pathlib import Path
from .core import Blocked, read, write, digest, fingerprint
from .lyric_audit import occurrence_audit
from .suno_music import request

ASR_MODEL_REPOSITORY = "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
ASR_MODEL_REVISION = "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf"


def _offline_model_path():
    from os import environ
    from huggingface_hub import constants

    cache_dirs = [
        Path(environ.get("OPENJARVIS_HOME", Path.home() / ".openjarvis"))
        / "model_cache" / "huggingface" / "hub",
        Path(constants.HF_HUB_CACHE),
    ]
    model_dir = "models--" + ASR_MODEL_REPOSITORY.replace("/", "--")
    for cache in cache_dirs:
        snapshot = cache / model_dir / "snapshots" / ASR_MODEL_REVISION
        if all((snapshot / name).is_file() for name in ("model.bin", "config.json", "tokenizer.json")):
            return snapshot
    raise Blocked("Cached offline ASR model missing from ONE and Hugging Face model caches")


def approve_selected(root,payload):
    import shutil
    from .suno_music import intake
    from .audio_prepare import prepare
    root=Path(root);m=read(root/'mission.json')
    if payload.get('owner_audio_approved') is not True or not payload.get('authorization_reference'):
        raise Blocked('Owner listening approval required')
    saved=read(root/'runtime/suno-downloads.json')['versions']
    if len(saved)!=1:raise Blocked('One selected downloaded recording required')
    row=saved[0];source=Path(row['path']);create=read(root/'runtime/suno-create-request.json')
    if digest(source)!=row['sha256'] or row['song_url'] not in create['song_urls']:
        raise Blocked('Approved audio provenance changed')
    receipt=root/'runtime/music-request.json'
    if not receipt.exists():
        intake(root,source,{**create,'song_url':row['song_url'],'native_format_proof':row.get('native_format_proof'),'legacy_existing_mp3':source.suffix.lower()=='.mp3',
            'authorization_reference':payload['authorization_reference']})
    source_filename=read(receipt).get('audio_file','composition.mp3')
    if digest(root/'audio'/source_filename)!=row['sha256']:raise Blocked('A different recording is already selected')
    transcript=root/'qa/suno-versions'/f"{row['song_id']}-transcript.json"
    shutil.copy2(transcript,root/'audio/local-transcript.json')
    binding={'audio_sha256':row['sha256'],'lyrics_sha256':fingerprint(m['lyrics'])}
    write(root/'reviews/music-and-pronunciation.json',{'approved':True,'binding_sha256':fingerprint(binding),
        'reviewer':'Owner','authorization_reference':payload['authorization_reference'],
        'pronunciation_verified':True,'lyrics_match_verified':True,
        'review_source':'Owner listened to the exact linked recording and approved the performance; source-bound ASR remains diagnostic and does not certify every phoneme',
        'independent_phonetic_certification':False,'automated_pronunciation_certified':False})
    audit_path=root/'qa/suno-versions'/f"{row['song_id']}-audit.json"
    audit=read(audit_path)
    if audit.get('audio_sha256')!=row['sha256'] or audit.get('lyrics_sha256')!=binding['lyrics_sha256']:
        raise Blocked('Listening approval needs the matching full-song occurrence audit')
    write(root/'qa/sung-word-audit.json',{**audit,'status':'OWNER_ACCEPTED_AFTER_LISTENING',
        'reviewer':'Owner','authorization_reference':payload['authorization_reference'],
        'automated_pronunciation_certified':False,
        'listening_review_sha256':digest(root/'reviews/music-and-pronunciation.json')})
    try:result=prepare(root)
    except Blocked as exc:
        timing={'status':'OWNER_APPROVED_AUDIO_TIMING_REVIEW_REQUIRED','audio_sha256':row['sha256'],'reason':str(exc),'owner_listening_approved':True,'automatic_generation_authorized':False,'retry_unchanged_source':False}
        write(root/'qa/music-timing-review.json',timing)
        return {**timing,'pronunciation_review':'OWNER_APPROVED','source_sha256':row['sha256'],'additional_music_credits':0}
    return {**result,'status':'OWNER_APPROVED_AUDIO_PREPARED','pronunciation_review':'OWNER_APPROVED','source_sha256':row['sha256']}


def audit_versions(root):
    root=Path(root)
    manifest=read(root/'runtime/suno-downloads.json')
    create=read(root/'runtime/suno-create-request.json')
    mission=read(root/'mission.json')
    if create.get('request_sha256')!=fingerprint(request(mission)):
        raise Blocked('Generated audio request differs from the approved lyric package')
    if len(manifest.get('versions',[]))!=1:
        raise Blocked('Exactly one downloaded Suno version required by the shared allowance policy')
    model=None;results=[]
    for row in manifest['versions']:
        audio=Path(row['path']).resolve()
        if (not audio.is_relative_to(root) or row['song_url'] not in create['song_urls']
                or row.get('request_sha256')!=create['request_sha256'] or digest(audio)!=row['sha256']):
            raise Blocked('Downloaded version provenance mismatch')
        target=root/'qa/suno-versions'/f"{row['song_id']}-transcript.json"
        source_hash=digest(audio)
        if target.exists():
            transcript=read(target)
            if transcript['audio_sha256']!=source_hash:raise Blocked('Transcript source mismatch')
        else:
            if model is None:
                from faster_whisper import WhisperModel
                model=WhisperModel(str(_offline_model_path()),device='cpu',compute_type='int8',cpu_threads=6,local_files_only=True)
            segments,info=model.transcribe(str(audio),language='hi',word_timestamps=True,
                vad_filter=False,beam_size=5,condition_on_previous_text=False)
            rows=[]
            for seg in segments:
                rows.append({'start':seg.start,'end':seg.end,'text':seg.text.strip(),
                    'words':[{'word':w.word.strip(),'start':w.start,'end':w.end} for w in (seg.words or [])]})
                write(root/'runtime/suno-audit-progress.json',{'song_id':row['song_id'],'through_seconds':seg.end,'create_clicked':False})
            transcript={'audio_sha256':source_hash,'duration':info.duration,'model':'faster-whisper-large-v3-turbo',
                'lyrics_prompt_used':False,'human_verified':False,'segments':rows}
            write(target,transcript)
        comparison=occurrence_audit(mission,transcript)
        report={'song_url':row['song_url'],'audio_sha256':source_hash,'lyrics_sha256':fingerprint(mission['lyrics']),
            'duration':transcript['duration'],'status':'LISTENING_REVIEW_REQUIRED',
            'pronunciation_certified':False,'comparison':comparison,
            'limitation':'ASR can mishear sung Hindi. Missing tokens are candidates for listening, not proof of omitted audio.'}
        dest=target.with_name(row['song_id']+'-audit.json');write(dest,report)
        results.append({'song_id':row['song_id'],'path':str(audio),'duration':transcript['duration'],
            'audit':str(dest),'transcript':str(target),
            'matched_lines':sum(x['status']=='ASR_MATCH_NOT_HUMAN_APPROVED' for x in comparison['occurrences']),
            'total_lines':len(comparison['occurrences'])})
    write(root/'qa/suno-versions/summary.json',{'status':'REVIEW_REQUIRED','versions':results,'additional_music_credits':0})
    return {'status':'REVIEW_REQUIRED','versions':results,'additional_music_credits':0}
