"""Offline, source-bound comparison of generated Suno alternatives."""
from pathlib import Path
from .core import Blocked, read, write, digest, fingerprint
from .lyric_audit import occurrence_audit
from .suno_music import request


def audit_versions(root):
    root=Path(root)
    manifest=read(root/'runtime/suno-downloads.json')
    create=read(root/'runtime/suno-create-request.json')
    mission=read(root/'mission.json')
    if create.get('request_sha256')!=fingerprint(request(mission)):
        raise Blocked('Generated audio request differs from the approved lyric package')
    if len(manifest.get('versions',[]))!=1:
        raise Blocked('Exactly one downloaded Suno version required by the shared allowance policy')
    model_path=Path('C:/Users/pc/.cache/huggingface/hub/models--mobiuslabsgmbh--faster-whisper-large-v3-turbo/snapshots/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf')
    if not (model_path/'model.bin').is_file():raise Blocked('Cached offline ASR model missing')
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
                model=WhisperModel(str(model_path),device='cpu',compute_type='int8',cpu_threads=6,local_files_only=True)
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
