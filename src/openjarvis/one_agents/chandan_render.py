"""Resumable CHANDAN still-scene documentary assembly. No network or paid calls."""
from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import re
import subprocess
import tempfile
from pathlib import Path

VERSION = 3
FPS = 24
TEMPO = 1.02


def _ffmpeg_env(args: list[str]) -> dict[str, str] | None:
    """Give Windows FFmpeg a private Fontconfig root for drawtext/libass.

    The WinGet full build includes Fontconfig-enabled filters but does not ship a
    default ``fonts.conf``.  Passing ``fontfile=`` is insufficient because both
    drawtext and the later ASS pass initialise Fontconfig before opening the
    selected font.  Keep the workaround process-local and deterministic rather
    than depending on a machine-wide Fontconfig installation.
    """
    if platform.system() != 'Windows' or not args or Path(args[0]).name.lower() not in {'ffmpeg', 'ffmpeg.exe', 'ffprobe', 'ffprobe.exe'}:
        return None
    root = Path(tempfile.gettempdir()) / 'one-chandan-fontconfig'
    cache = root / 'cache'
    config = root / 'fonts.conf'
    cache.mkdir(parents=True, exist_ok=True)
    fonts = (Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Fonts').as_posix()
    if not config.is_file():
        config.write_text(
            '<?xml version="1.0"?>\n'
            '<!DOCTYPE fontconfig SYSTEM "fonts.dtd">\n'
            '<fontconfig>\n'
            f'  <dir>{fonts}</dir>\n'
            f'  <cachedir>{cache.as_posix()}</cachedir>\n'
            '  <config><rescan><int>30</int></rescan></config>\n'
            '</fontconfig>\n', encoding='utf-8')
    env = os.environ.copy()
    env['FONTCONFIG_FILE'] = str(config)
    env['FONTCONFIG_PATH'] = str(root)
    return env


def _run(args: list[str], cwd: Path | None = None) -> str:
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True,
                            env=_ffmpeg_env(args))
    if result.returncode:
        raise RuntimeError(f"{args[0]} failed: {result.stderr[-6000:]}")
    return result.stdout


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def _probe(path: Path) -> dict:
    return json.loads(_run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)]))


def _write(path: Path, data: dict) -> None:
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(data, indent=2), encoding='utf-8')
    temporary.replace(path)


def _timestamp(seconds: float, srt: bool = False) -> str:
    value = round(max(0, seconds) * (1000 if srt else 100))
    scale = 1000 if srt else 100
    whole, fraction = divmod(value, scale)
    minute, second = divmod(whole, 60)
    hour, minute = divmod(minute, 60)
    return f'{hour:02}:{minute:02}:{second:02},{fraction:03}' if srt else f'{hour}:{minute:02}:{second:02}.{fraction:02}'


def _captions(root: Path, shots: list[dict], tempo: float) -> tuple[Path, Path]:
    """Chunk actual character alignment; no fabricated word timing."""
    cues = []
    for chapter in sorted({int(s['chapter']) for s in shots}):
        group = [s for s in shots if int(s['chapter']) == chapter]
        base = float(group[0]['start_seconds'])
        data = json.loads((root / 'audio' / f'chapter-{chapter:02}.json').read_text(encoding='utf-8'))['alignment']
        chars = data['characters']
        starts, ends = data['character_start_times_seconds'], data['character_end_times_seconds']
        if not len(chars) == len(starts) == len(ends):
            raise ValueError('Invalid narration character alignment')
        text = ''.join(chars)
        expected = ' '.join(s['narration'] for s in group)
        if ' '.join(text.split()) != ' '.join(expected.split()):
            raise ValueError(f'Chapter {chapter} captions differ from approved narration')
        words = list(re.finditer(r'\S+', text))
        batch = []
        for i, word in enumerate(words):
            batch.append(word)
            phrase = ' '.join(w.group() for w in batch)
            if len(batch) >= 9 or len(phrase) >= 53 or word.group().endswith(('.', '?', '!')) or i == len(words)-1:
                begin = (base + float(starts[batch[0].start()])) / tempo
                finish = (base + float(ends[batch[-1].end()-1])) / tempo
                if finish > begin:
                    cues.append((begin, finish, phrase))
                batch = []
    ass = root / 'captions.ass'
    header = '''[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,44,&H00FFFFFF,&H00FFFFFF,&H00101010,&H90000000,0,0,0,0,100,100,0,0,1,2,1,2,160,160,72,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    ass.write_text(header + '\n'.join(f'Dialogue: 0,{_timestamp(a)},{_timestamp(b)},Default,,0,0,0,,{t.replace(chr(92), " ").replace("{", "(").replace("}", ")")}' for a,b,t in cues), encoding='utf-8')
    srt = root / 'captions.srt'
    srt.write_text('\n\n'.join(f'{i}\n{_timestamp(a, True)} --> {_timestamp(b, True)}\n{t}' for i,(a,b,t) in enumerate(cues,1))+'\n', encoding='utf-8')
    return ass, srt


def _escape_drawtext(value: str) -> str:
    return value.replace('\\', r'\\').replace("'", r"\'").replace(':', r'\:').replace('%', r'\%').replace(',', r'\,')


def _drawtext_fontfile() -> str | None:
    """Return an existing font path escaped for an ffmpeg filter option."""
    system = platform.system()
    if system == 'Windows':
        fonts = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Fonts'
        candidates = [fonts/'arialbd.ttf', fonts/'segoeuib.ttf', fonts/'arial.ttf']
    elif system == 'Darwin':
        candidates = [Path('/System/Library/Fonts/Supplemental/Arial Bold.ttf'),
                      Path('/System/Library/Fonts/Supplemental/Arial.ttf'),
                      Path('/System/Library/Fonts/Helvetica.ttc')]
    else:
        candidates = [Path('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'),
                      Path('/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf'),
                      Path('/usr/share/fonts/truetype/freefont/FreeSansBold.ttf')]
    for candidate in candidates:
        if candidate.is_file():
            return candidate.as_posix().replace(':', r'\:').replace("'", r"\'")
    return None


def _kinetic_callout(director: dict) -> str:
    """A sourced effects card already carries its fact; do not repeat it below."""
    text = str(director.get('kinetic_text') or '')
    normalized = ' '.join(text.casefold().split())
    if normalized and any(' '.join(str(e.get('text', '')).casefold().split()) == normalized
                          for e in director.get('effects', [])):
        return ''
    return text


def _motion_filter(motion: str, frames: int, fade_in: bool, fade_out: bool, size: tuple[int,int],
                   kinetic_text: str = '', kinetic_textfile: Path | None = None) -> str:
    progress = f'on/{max(1,frames-1)}'
    x, y = 'iw/2-iw/zoom/2', 'ih/2-ih/zoom/2'
    if motion == 'slow_pullback':
        zoom = f'1.075-0.055*{progress}'
    elif motion == 'lateral_drift':
        zoom, x = '1.055', f'(iw-iw/zoom)*{progress}'
    elif motion == 'focus_detail':
        zoom = f'1.025+0.035*{progress}'
    elif motion == 'wide_hold':
        zoom = '1.015'
    elif motion == 'vertical_reveal':
        zoom, y = '1.045', f'(ih-ih/zoom)*(1-{progress})'
    elif motion == 'prime_ramp':
        zoom = f'1.015+0.085*pow({progress},2)'
    else:
        zoom = f'1.015+0.055*{progress}'
    w,h=size
    # Oversample before zoompan to avoid visible one-pixel camera judder.
    filters = [f'scale={w*2}:{h*2}:force_original_aspect_ratio=increase', f'crop={w*2}:{h*2}',
               f"zoompan=z='{zoom}':x='{x}':y='{y}':d={frames}:s={w}x{h}:fps={FPS}", 'setsar=1']
    duration = frames/FPS
    if fade_in:
        filters.append(f'fade=t=in:st=0:d={min(.22,duration/4):.4f}')
    if fade_out:
        fade=min(.22,duration/4)
        filters.append(f'fade=t=out:st={duration-fade:.4f}:d={fade:.4f}')
    if kinetic_text:
        text = _escape_drawtext(kinetic_text[:54])
        if kinetic_textfile is not None:
            filename = kinetic_textfile.as_posix().replace(':', r'\:').replace("'", r"\'")
            text_option = "textfile='" + filename + "':expansion=none"
        else:
            text_option = "text='" + text + "'"
        start, end = max(.15, duration * .48), max(.35, duration * .90)
        fontfile = _drawtext_fontfile()
        if not fontfile:
            raise RuntimeError('Kinetic text requires an installed Arial, Segoe UI, or compatible font file')
        filters.append(
            "drawtext=fontfile='" + fontfile + "':" + text_option + ":fontcolor=white:fontsize=h/22:"
            "borderw=2:bordercolor=black@0.85:x=(w-text_w)/2:y=h*0.76:"
            f"enable='between(t,{start:.3f},{end:.3f})'"
        )
    return ','.join(filters)


def _render(root: Path, *, expected_shots: int = 75, size: tuple[int,int] = (1920,1080), tempo: float = TEMPO) -> dict:
    root = root.resolve()
    shots = json.loads((root/'timed-shot-plan.json').read_text(encoding='utf-8'))
    if len(shots) != expected_shots or len({s['shot_id'] for s in shots}) != expected_shots:
        raise ValueError(f'Render requires exactly {expected_shots} distinct shots')
    missing = [s['shot_id'] for s in shots if not Path(s['image']).is_file() or Path(s['image']).stat().st_size == 0]
    if missing:
        raise ValueError('Missing original scene images: '+', '.join(missing))
    cursor=0.0
    for s in shots:
        if not re.fullmatch(r'P\d{2,3}',s['shot_id']):
            raise ValueError('Invalid shot ID')
        if abs(float(s['start_seconds'])-cursor) > .025 or float(s['end_seconds']) <= cursor:
            raise ValueError('Timeline must be continuous and chronological')
        cursor=float(s['end_seconds'])
    voices=list(root.glob('*-narration-master.wav'))
    if len(voices)!=1: raise ValueError('Exactly one episode narration master required')
    voice=voices[0]
    voice_duration=float(_probe(voice)['format']['duration'])
    if abs(voice_duration-cursor) > .12:
        raise ValueError(f'Narration/timeline mismatch: {voice_duration} versus {cursor}')
    ass,srt=_captions(root,shots,tempo)
    cache=root/'render-cache'; cache.mkdir(exist_ok=True)
    clips=[]; identities=[]
    for i,s in enumerate(shots):
        frames=round(float(s['end_seconds'])/tempo*FPS)-round(float(s['start_seconds'])/tempo*FPS)
        if frames < 1: raise ValueError('Shot shorter than one frame')
        director=s.get('director',{})
        from openjarvis.one_agents.chandan_effects import resolve, write_ass, frame_qa
        effects = resolve(s)
        transition=director.get('transition','hard_cut')
        dissolve=transition in {'measured_dissolve','dip_to_black'}
        signature={'version':VERSION,'image_sha256':_sha(Path(s['image'])),'frames':frames,'motion':s.get('motion','slow_push'),'size':size,
                   'transition':transition,'sound_cue':director.get('sound_cue','none'),'kinetic_text':_kinetic_callout(director),
                   'chapter_start':i==0 or s['chapter']!=shots[i-1]['chapter'], 'chapter_end':i==len(shots)-1 or s['chapter']!=shots[i+1]['chapter']}
        if signature['kinetic_text']:
            signature['kinetic_style_version'] = 3 if "'" in signature['kinetic_text'] else 2
        if effects['intent'] is not None or effects['effects']:
            signature['effects_renderer_version'] = effects['version']
            signature['visual_effects'] = effects
            signature['motion'] = effects['motion']
        digest=hashlib.sha256(json.dumps(signature,sort_keys=True).encode()).hexdigest()
        clip=cache/f"{s['shot_id']}.mp4"; receipt=clip.with_suffix('.json')
        cached=json.loads(receipt.read_text()) if receipt.exists() else {}
        if not (clip.exists() and cached.get('input_sha256')==digest and cached.get('output_sha256')==_sha(clip)):
            pending=cache/f"{s['shot_id']}.pending.mp4"
            textfile = None
            if signature['kinetic_text']:
                textfile = cache / f"{s['shot_id']}-kinetic.txt"
                textfile.write_text(signature['kinetic_text'][:54], encoding='utf-8')
            filters=_motion_filter(signature['motion'],frames,signature['chapter_start'] or dissolve,signature['chapter_end'] or dissolve,size,signature['kinetic_text'],textfile)
            overlay_qa = {'status':'not_applicable'}
            if effects['effects']:
                effect_file = write_ass(cache/f"{s['shot_id']}-effects.ass", effects, frames/FPS)
                overlay_qa = frame_qa(effect_file, effects, frames/FPS, _run)
                effect_path = effect_file.as_posix().replace(':', r'\:').replace("'", r"\'")
                filters += f",ass=filename='{effect_path}'"
            _run(['ffmpeg','-hide_banner','-loglevel','error','-y','-i',s['image'],'-vf',filters,'-frames:v',str(frames),'-an','-c:v','libx264','-preset','fast','-crf','19','-pix_fmt','yuv420p','-threads','4',str(pending)])
            pending.replace(clip)
            _write(receipt,{'input_sha256':digest,'output_sha256':_sha(clip),'frames':frames,'overlay_qa':overlay_qa})
        clips.append(clip); identities.append(digest)
        print(json.dumps({'stage':'render_clip','shot':s['shot_id'],'complete':i+1,'total':len(shots)}),flush=True)
    audio_direction = [s.get('director', {}).get('audio_design', {}) for s in shots]
    master_input = hashlib.sha256(json.dumps({'version':VERSION,'clips':identities,'voice':_sha(voice),
        'captions':_sha(srt),'tempo':tempo,'audio_direction':audio_direction},sort_keys=True).encode()).hexdigest()
    previous_qc=root/'technical-qc.json'
    previous_master=root/'master.mp4'
    if previous_qc.exists() and previous_master.exists():
        previous=json.loads(previous_qc.read_text(encoding='utf-8'))
        if previous.get('input_sha256')==master_input and previous.get('master_sha256')==_sha(previous_master) and previous.get('status')=='technical_passed':
            return previous
    duration=round(cursor/tempo*FPS)/FPS
    manifest=cache/'concat.txt'
    manifest.write_text('\n'.join(f"file '{p.name}'" for p in clips),encoding='utf-8')
    video=cache/'picture.mp4'
    _run(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','concat','-safe','0','-i',str(manifest),'-c','copy',str(video)])
    # An original restrained tonal bed, with a short filtered-noise lift at chapter changes.
    # Sidechain compression lowers the already quiet bed whenever narration is present.
    bed=cache/'original-bed.wav'
    # Audible original cinematic score: a slow Am-F-C-G harmonic cycle,
    # warm bass pulse and restrained upper shimmer.  The previous 0.008
    # drone sat around -42 dB before ducking and was effectively inaudible.
    phase="mod(t,64)"
    am=f"if(lt({phase},16),1,0)"; fmaj=f"if(between({phase},16,32),1,0)"
    cmaj=f"if(between({phase},32,48),1,0)"; gmaj=f"if(gte({phase},48),1,0)"
    score=(
        f"0.026*({am})*(sin(2*PI*110*t)+0.55*sin(2*PI*130.8128*t)+0.42*sin(2*PI*164.8138*t))"
        f"+0.026*({fmaj})*(sin(2*PI*87.3071*t)+0.55*sin(2*PI*110*t)+0.42*sin(2*PI*130.8128*t))"
        f"+0.026*({cmaj})*(sin(2*PI*65.4064*t)+0.55*sin(2*PI*82.4069*t)+0.42*sin(2*PI*98*t))"
        f"+0.026*({gmaj})*(sin(2*PI*97.9989*t)+0.55*sin(2*PI*123.4708*t)+0.42*sin(2*PI*146.8324*t))"
        "+0.018*sin(2*PI*55*t)*exp(-5*mod(t,2))"
        "+0.006*sin(2*PI*440*t)*exp(-3*mod(t,8))"
    )
    score=score.replace(',', r'\,')
    _run(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','lavfi','-i',f"aevalsrc={score}:s=48000:d={duration}",'-af',f'lowpass=f=1800,highpass=f=45,afade=t=in:d=3,afade=t=out:st={max(0,duration-4)}:d=4','-c:a','pcm_s16le',str(bed)])
    def cue_times(kind):
        return [float(s['start_seconds'])/tempo for i,s in enumerate(shots) if i and s.get('director',{}).get('sound_cue')==kind]
    whooshes=cue_times('whoosh'); impacts=cue_times('impact'); crowds=cue_times('crowd_lift')
    locations=cue_times('location_bed'); silences=cue_times('silence_drop')
    noise_parts=[]
    noise_parts += [f'if(between(t,{max(0,t-.22):.3f},{t+.30:.3f}),0.020*sin(PI*(t-{max(0,t-.22):.3f})/.52)^2,0)' for t in whooshes]
    noise_parts += [f'if(between(t,{t:.3f},{t+1.8:.3f}),0.010*sin(PI*(t-{t:.3f})/1.8)^2,0)' for t in crowds]
    noise_parts += [f'if(between(t,{t:.3f},{t+1.2:.3f}),0.0025,0)' for t in locations]
    noise_windows='+'.join(noise_parts) or '0'
    impact_parts=[f'if(between(t,{t:.3f},{t+.32:.3f}),0.055*sin(2*PI*118*(t-{t:.3f}))*exp(-18*(t-{t:.3f})),0)' for t in impacts]
    impact_wave=('+'.join(impact_parts) or '0').replace(',', r'\,')
    silence_parts=[f'if(between(t,{t:.3f},{t+.65:.3f}),0.22,1)' for t in silences]
    music_shape='*'.join(silence_parts) or '1'
    # Narration is nearly continuous, so sidechain compression suppressed the
    # score for the entire film.  Keep the music at a consistent documentary
    # level (about 11 dB below the voice) and let the final loudness pass
    # control peaks instead of ducking it into inaudibility.
    filters=(f"[1:a]atempo={tempo},apad,atrim=duration={duration}[voice];"
             f"[2:a]volume='2.0*({music_shape})':eval=frame[bed];"
             f"[3:a]highpass=f=500,lowpass=f=6500,volume='{noise_windows}':eval=frame[air];"
             f"[4:a]highpass=f=70,lowpass=f=1800,volume=1.0[contact];"
             "[voice][bed][air][contact]amix=inputs=4:normalize=0,"
             f"loudnorm=I=-16:TP=-1.5:LRA=11,atrim=duration={duration}[audio]")
    final=root/'master.mp4'; pending=root/'master.pending.mp4'
    _run(['ffmpeg','-hide_banner','-loglevel','error','-y','-i',str(video),'-i',str(voice),'-i',str(bed),
          '-f','lavfi','-i',f'anoisesrc=color=pink:sample_rate=48000:duration={duration}',
          '-f','lavfi','-i',f'aevalsrc={impact_wave}:s=48000:d={duration}',
          '-filter_complex',filters,'-map','0:v:0','-map','[audio]',
          '-c:v','copy','-c:a','aac','-b:a','256k','-ar','48000','-movflags','+faststart','-t',str(duration),str(pending)],root)
    _run(['ffmpeg','-v','error','-xerror','-i',str(pending),'-f','null','-'])
    info=_probe(pending); picture=next(s for s in info['streams'] if s['codec_type']=='video')
    if (picture['width'],picture['height']) != size or abs(float(info['format']['duration'])-duration)>.15:
        raise RuntimeError('Rendered dimensions/duration failed QC')
    measure=subprocess.run(['ffmpeg','-hide_banner','-i',str(pending),'-af','loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json','-f','null','-'],capture_output=True,text=True)
    if measure.returncode:
        raise RuntimeError('Final loudness measurement failed: '+measure.stderr[-2000:])
    match=re.search(r'\{\s*"input_i".*?\}',measure.stderr,re.S)
    if not match:
        raise RuntimeError('No final loudness measurement returned')
    levels=json.loads(match.group())
    if not -18 <= float(levels['input_i']) <= -14 or float(levels['input_tp']) > -.5:
        raise RuntimeError('Final loudness out of bounds: '+json.dumps(levels))
    pending.replace(final)
    result={'status':'technical_passed','input_sha256':master_input,'measured_loudness':levels,'editorial_status':'awaiting_review','master':str(final),'master_sha256':_sha(final),'duration_seconds':float(info['format']['duration']), 'shot_count':len(shots),'fps':FPS,'size':list(size),'tempo':tempo,'full_decode':'passed','captions':str(srt),'caption_delivery':'external_selectable_srt_only','burned_captions':False,'image_animation':'camera movement over original still scenes; not character animation','direction_system':'shot-level zoom/pan, motivated transitions, selective sound cues and factual kinetic text','soundtrack':'original cinematic score with scene-directed sport-specific ambience, selective impacts, crowd lifts, transitions and deliberate silence; narration remains primary','sound_cue_counts':{kind:sum(s.get('director',{}).get('sound_cue')==kind for s in shots) for kind in {'none','location_bed','crowd_lift','impact','whoosh','silence_drop'}},'loudness_target_lufs':-16,'true_peak_target_db':-1.5,'input_clip_signatures':identities}
    _write(root/'technical-qc.json',result)
    return result


def render(master_dir: Path) -> dict:
    """Render all 75 approved-plan scenes; raise on missing assets or invalid timing.

    Called by CHANDAN's runtime stage. Does not publish, mark editorial approval,
    regenerate images/narration, or complete the permanent content calendar.
    """
    return _render(Path(master_dir))
