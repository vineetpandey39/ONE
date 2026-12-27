"""Shloka long-form subscribe CTA: the shared YATRA bell-click card, three times.

Reuses LAO ``yatra-edit/subscribe_overlay.py`` unchanged for the original
artwork (SUBSCRIBE button, cursor click, ringing bell), the original bell
chime, corner geometry, the clear-corner pixel scan and the FFmpeg overlay
graph.  Only the schedule is DIVYA's own: exactly three cards in a long
video, in the upper corners so the lyric captions below are never covered.
The separate portrait path below reuses those same assets for Shorts.
"""
from __future__ import annotations

import importlib.util
import math
import shutil
import subprocess
from pathlib import Path

from .core import Blocked, digest, read, write

POLICY = 'shloka-three-bell-click-v1'
COUNT = 3
HOLD = 5.0
FRACTIONS = (.22, .50, .78)
MIN_SECONDS = 180.0
BELL_VOLUME = 0.28
SHORT_POLICY = 'shloka-short-bell-click-v1'


def shared_overlay(root):
    """Load the shared YATRA/VISTA CTA module from the configured edit tools."""
    config = read(Path(root) / 'config.json')
    path = Path(config.get('edit_tools') or 'C:/Users/pc/Documents/LAO/yatra-edit') / 'subscribe_overlay.py'
    if not path.is_file():
        raise Blocked('Shared YATRA subscribe_overlay.py is missing; subscribe CTA cannot be rendered')
    spec = importlib.util.spec_from_file_location('yatra_subscribe_overlay', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cue_seconds(seconds: float) -> list[float]:
    """Three cues spread through the song, clear of the opening hook and the ending."""
    if not math.isfinite(seconds) or seconds < MIN_SECONDS:
        raise Blocked('Subscribe CTA schedule needs a long-form video of at least three minutes')
    cues = [round(seconds * fraction, 3) for fraction in FRACTIONS]
    if cues[-1] + HOLD > seconds - 10:
        raise Blocked('Subscribe CTA would overlap the ending')
    return cues


def choose_corner(shared, movie: Path, at: float, width: int, height: int):
    """Prefer the quieter upper corner; captions live in the lower part of the frame."""
    upper = shared.corners(width, height)[:2]  # top-right, top-left
    clear = shared.clear_corners(movie, at, HOLD, upper)
    if clear:
        return clear[0], 'all-frame clear-patch scan (upper corners)'
    # Ornate devotional art can exceed the travel-footage density limit in both
    # corners. The opaque card stays readable, so fall back to top-right rather
    # than shipping without the required CTA.
    return upper[0], 'upper-right fallback; both upper corners dense'


def _mix_bells(shared, audio: Path, placements: list[dict], work: Path) -> Path:
    bell = shared.render_bell_sound(work / 'subscribe-bell.wav')
    output = work / 'soundtrack-with-subscribe-bell.wav'
    args = ['ffmpeg', '-v', 'error', '-y', '-i', str(audio)]
    filters = ['[0:a]aformat=sample_rates=48000:channel_layouts=stereo[base]']
    labels = ['[base]']
    for index, placement in enumerate(placements, 1):
        args += ['-i', str(bell)]
        delay = round((float(placement['start']) + shared.CLICK_AT) * 1000)
        filters.append(f'[{index}:a]atrim=0:1.15,volume={BELL_VOLUME},adelay={delay}|{delay}[bell{index}]')
        labels.append(f'[bell{index}]')
    # The limiter keeps the master's true-peak headroom after the chime is added.
    filters.append(''.join(labels) + f'amix=inputs={len(labels)}:normalize=0:duration=first,'
                   'alimiter=limit=0.84:level=disabled[a]')
    subprocess.run(args + ['-filter_complex', ';'.join(filters), '-map', '[a]',
                           '-c:a', 'pcm_s24le', str(output)], check=True)
    return output


def apply(root, movie, width: int, height: int, audio=None) -> dict:
    """Burn three bell-click subscribe cards into the long-form master in place."""
    root = Path(root)
    movie = Path(movie)
    shared = shared_overlay(root)
    from openjarvis.one_agents.chandan_render import _probe
    seconds = float(_probe(movie)['format']['duration'])
    work = movie.parent / 'subscribe'
    work.mkdir(parents=True, exist_ok=True)
    animation = shared.render_animation(work / 'subscribe-bell-click.mov')
    asset = {'id': 'original-bell-click-animation', 'path': str(animation), 'duration': HOLD,
             'license_policy': 'original artwork', 'source': 'yatra-edit/subscribe_overlay.py'}
    placements = []
    for at in cue_seconds(seconds):
        (x, y, w, h), evidence = choose_corner(shared, movie, at, width, height)
        placements.append({'start': at, 'hold': HOLD, 'x': x, 'y': y, 'width': w, 'height': h,
                           'asset': asset, 'evidence': evidence})
    if len(placements) != COUNT:
        raise Blocked(f'Subscribe CTA gate failed: expected {COUNT}, planned {len(placements)}')
    schedule = {'policy': POLICY, 'duration_seconds': seconds,
                'cue_seconds': [p['start'] for p in placements], 'hold_seconds': HOLD,
                'sound': 'bell-click-wobble-v1', 'bell_click_offset_seconds': shared.CLICK_AT,
                'placements': placements, 'picture_unchanged': True}
    mixed = _mix_bells(shared, Path(audio) if audio else movie, placements, work)
    output = movie.with_name(movie.stem + '.with-subscribe.mp4')
    audio_index = 1 + len(placements)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(movie), *shared.input_args(schedule),
                    '-i', str(mixed), '-filter_complex', shared.graph(width, height, schedule, card='1:v'),
                    '-map', '[v]', '-map', f'{audio_index}:a', '-c:v', 'libx264', '-preset', 'veryfast',
                    '-crf', '18', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '320k',
                    '-t', str(seconds), '-movflags', '+faststart', str(output)], check=True)
    before = movie.with_name(movie.stem + '-before-subscribe.mp4')
    shutil.copy2(movie, before)
    output.replace(movie)
    write(movie.parent / 'subscribe-overlay-report.json',
          {**schedule, 'width': width, 'height': height, 'master_sha256': digest(movie),
           'before_subscribe_sha256': digest(before)})
    return schedule


def short_schedule(seconds: float, *, click_at=1.8, after_hook=False) -> dict:
    """One small card after the hook; a second at the end of 45s+ Shorts."""
    if not math.isfinite(seconds) or seconds<10:
        raise Blocked('Short subscribe CTA requires at least ten seconds')
    if after_hook and seconds<10+HOLD:raise Blocked('Short needs room after its ten-second retention hook')
    cues=[min(10.2 if after_hook else 8.0,seconds-HOLD)]
    if seconds>=45:cues.append(seconds-HOLD)
    placements=[{'start':round(at,3),'hold':HOLD,'x':60,'y':1140,'width':420,'height':106,
                 'evidence':'reserved band below face and above lyric safe lane; clear of right action rail'}
                for at in cues]
    return {'policy':SHORT_POLICY,'duration_seconds':seconds,'placements':placements,
            'sound':'bell-click-wobble-v1','bell_click_offset_seconds':click_at,
            'local_sfx_only':True,'official_library_music_embedded':False}


def apply_short(root, movie, width=1080, height=1920, *, seconds=None,
                preserve_source_audio=False, after_hook=False) -> dict:
    """Return a distinct portrait export with shared cursor/bell and own SFX.

    Library clips default to bell audio only; YouTube attaches their licensed
    music later. Original-song renders explicitly preserve their own soundtrack.
    """
    movie=Path(movie);root=Path(root)
    if (width,height)!=(1080,1920):raise Blocked('Short CTA requires the approved portrait canvas')
    shared=shared_overlay(root)
    if seconds is None:
        from openjarvis.one_agents.chandan_render import _probe
        seconds=float(_probe(movie)['format']['duration'])
    schedule=short_schedule(float(seconds),click_at=shared.CLICK_AT,after_hook=after_hook or preserve_source_audio)
    work=movie.parent/'subscribe-short';work.mkdir(parents=True,exist_ok=True)
    animation=shared.render_animation(work/'subscribe-bell-click.mov')
    asset={'id':'original-bell-click-animation','path':str(animation),'duration':HOLD,
           'license_policy':'original artwork','source':'yatra-edit/subscribe_overlay.py'}
    for placement in schedule['placements']:placement['asset']=asset
    input_hash=digest(movie)
    if preserve_source_audio:
        audio=movie
        schedule['local_sfx_only']=False
    else:
        audio=work/'silence.wav'
        subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','anullsrc=r=48000:cl=stereo',
                        '-t',str(seconds),'-c:a','pcm_s16le',str(audio)],check=True)
    mixed=_mix_bells(shared,audio,schedule['placements'],work)
    output=movie.with_name(movie.stem+'-with-subscribe.mp4');version=2
    while output.exists():
        output=movie.with_name(movie.stem+f'-with-subscribe-v{version}.mp4');version+=1
    audio_index=1+len(schedule['placements'])
    subprocess.run(['ffmpeg','-v','error','-y','-i',str(movie),*shared.input_args(schedule),
                    '-i',str(mixed),'-filter_complex',shared.graph(width,height,schedule,card='1:v'),
                    '-map','[v]','-map',f'{audio_index}:a','-c:v','libx264','-preset','veryfast',
                    '-crf','19','-pix_fmt','yuv420p','-threads','2','-filter_complex_threads','1',
                    '-c:a','aac','-b:a','192k','-t',str(seconds),'-movflags','+faststart',str(output)],check=True)
    report={**schedule,'file':str(output),'master_sha256':digest(output),
            'input_visual_sha256':input_hash,'width':width,'height':height,
            'mouse_hover_click':True,'bell_sound':True,
            'source_audio_preserved':bool(preserve_source_audio),
            'source_audio_sha256':input_hash if preserve_source_audio else None,
            'mobile_audio_instruction':('Original devotional soundtrack and local bell are embedded; do not replace audio'
                if preserve_source_audio else
                'Keep original audio enabled; attach official Shorts library music separately')}
    write(output.with_suffix('.subscribe.json'),report)
    write(root/'qa/short-subscribe-overlay-report.json',report)
    return report


def apply_original_short(root, movie, *, seconds=None) -> dict:
    """Finish a canonical original-song Short once, retaining its music.

    A hash-bound receipt makes a resumed call a no-op. A newly rendered source
    at the same path must receive a fresh card, rather than inheriting stale QA.
    Library clip callers continue using the bell-only ``apply_short`` default.
    """
    movie=Path(movie)
    receipt=movie.with_suffix('.subscribe.json')
    if receipt.exists():
        saved=read(receipt)
        if (saved.get('master_sha256')==digest(movie)
                and saved.get('policy')==SHORT_POLICY
                and saved.get('source_audio_preserved') is True
                and saved.get('mouse_hover_click') is True
                and saved.get('bell_sound') is True):
            return {**saved,'reused':True}
    report=apply_short(root,movie,seconds=seconds,preserve_source_audio=True)
    Path(report['file']).replace(movie)
    report={**report,'file':str(movie),'master_sha256':digest(movie),'reused':False}
    write(receipt,report)
    write(Path(root)/'qa'/f'{movie.stem}-subscribe-overlay-report.json',report)
    return report


def reposition_long(root,payload):
    """Redo only the final overlay from the clean source, never stack bells."""
    root=Path(root);out=root/'edit/unbranded';movie=out/'master.mp4';clean=out/'master-before-subscribe.mp4'
    old=read(out/'subscribe-overlay-report.json')
    if payload.get('expected_master_sha256')!=digest(movie) or old['master_sha256']!=digest(movie):raise Blocked('Exact reviewed CTA master changed')
    if old['before_subscribe_sha256']!=digest(clean):raise Blocked('Clean pre-CTA source changed')
    index=int(payload['placement_index'])
    if not 0<=index<len(old['placements']):raise Blocked('Invalid reviewed CTA placement')
    prior=old['placements'][index];x=int(payload.get('new_x',prior['x']));y=int(payload.get('new_y',prior['y']))
    if not ((index==1 and y==24 and x==prior['x']) or
            (index==0 and x==60 and y==prior['y'] and old['width']==1920)):
        raise Blocked('Only reviewed second-card y24 or first-card upper-left correction is allowed')
    shared=shared_overlay(root);placements=[dict(p) for p in old['placements']];placements[index].update(x=x,y=y)
    placements[index]['evidence']='Actual encoded-frame crown clearance correction; only this card position changed'
    work=out/'subscribe-cta-v2';work.mkdir(exist_ok=True)
    shutil.copy2(movie,work/'previous-master.mp4');write(work/'previous-report.json',old)
    mixed=_mix_bells(shared,root/'audio/master.wav',placements,work)
    schedule={**old,'placements':placements};output=work/'corrected.mp4';audio_index=1+len(placements)
    subprocess.run(['ffmpeg','-v','error','-y','-i',str(clean),*shared.input_args(schedule),'-i',str(mixed),
        '-filter_complex',shared.graph(old['width'],old['height'],schedule,card='1:v'),'-map','[v]','-map',f'{audio_index}:a',
        '-c:v','libx264','-preset','veryfast','-crf','18','-pix_fmt','yuv420p','-c:a','aac','-b:a','320k',
        '-t',str(old['duration_seconds']),'-movflags','+faststart',str(output)],check=True)
    output.replace(movie)
    result={**schedule,'master_sha256':digest(movie),'before_subscribe_sha256':digest(clean),
        'previous_master_sha256':old['master_sha256'],'no_double_sfx':True,'source':'clean pre-CTA source plus clean mastered audio',
        'correction_scope':f'CTA{index+1} position only; all three original bell schedules preserved'}
    write(out/'subscribe-overlay-report.json',result)
    write(root/'qa/long-cta-crown-correction.json',result)
    # The corrected final hash must replace the old row only after actual decode
    # and AV/motion measurements; preserve the prior audit as lineage.
    from .video_qa import audit
    from .render import loudness
    from openjarvis.one_agents.chandan_render import _probe
    subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(movie),'-f','null','-'],check=True)
    measured={'sha256':digest(movie),'duration':_probe(movie)['format']['duration'],
              'loudness':loudness(movie),'full_decode':'PASS','av_motion_qa':audit(movie,portrait=False)}
    for filename in ('qa.json','long-only-qa.json'):
        path=out/filename
        if not path.exists():continue
        prior_qa=read(path)
        if prior_qa['outputs'][0]['sha256']!=old['master_sha256']:
            raise Blocked('Prior Long QA does not bind the reviewed CTA input')
        write(work/(filename+'.before-correction.json'),prior_qa)
        prior_qa['outputs'][0].update(measured)
        prior_qa['long_cta_position_correction_sha256']=digest(root/'qa/long-cta-crown-correction.json')
        write(path,prior_qa)
    return {'status':f'LONG_CTA{index+1}_CROWN_CLEARANCE_CORRECTED','master_sha256':digest(movie),'new_x':x,'new_y':y,'no_opencv_rerender':True,'no_double_sfx':True}
