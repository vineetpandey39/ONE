"""ALANKAAR visual bed and own CTA SFX for official Shorts-library attachment."""
from pathlib import Path
import hashlib
import json
import math
import subprocess
from .core import read, write, artifact, digest, Blocked
from .render import cards_module
from .shorts_lyrics import marker_html, validate_bounds, VERSION
from .portrait_vfx import shot_plan, camera_filter, render_overlay, DEFAULT_PROTECTED


FPS = 30
WIDTH, HEIGHT = 1080, 1920
REVIEW = 'review-package/library-portrait-review.json'


def portrait_review(root, timing, timing_sha256, shots):
    """Bind the visual review to the exact recording segment and animated shots."""
    from .devotional_hooks import validate
    from .library_image_intake import scan
    from .subscribe_cta import HOLD

    path = root / REVIEW
    if not path.is_file():
        raise Blocked(f'Missing library portrait review: {REVIEW}')
    review = read(path)
    expected = {
        'mission_sha256': digest(root / 'mission.json'),
        'word_marker_timing_sha256': timing_sha256,
        'sound_id': timing.get('sound_id'),
        'source_offset_seconds': timing.get('source_offset_seconds'),
    }
    if (review.get('status') != 'APPROVED'
            or any(review.get(key) != value for key, value in expected.items())):
        raise Blocked('Library portrait review is stale or unapproved')

    names = [shot['image'] for shot in shots]
    intake = scan(root, len(names), names)
    if intake['status'] != 'READY':
        raise Blocked('Library Short needs distinct, visually approved portrait images')
    evidence = review.get('shots', [])
    if len(evidence) != len(shots):
        raise Blocked('Library Short needs framing review for every animated shot')
    for shot, row, approved in zip(shots, evidence, intake['accepted']):
        if (row.get('shot') != shot or row.get('image_sha256') != approved['sha256']
                or row.get('fullbleed_deity_visible') is not True):
            raise Blocked('Library shot framing review does not match the current crop')
        if shot['frames'] > 4 * FPS:
            raise Blocked('Library Short shot exceeds four seconds')

    if float(timing['duration']) < 10 + HOLD:
        raise Blocked('Library Short needs room after the opening hooks for the subscribe card')
    hooks = validate(review.get('hook_overlays', []))
    for hook in hooks:
        if not (35 <= hook.get('y', 0) <= 300 and 800 <= hook.get('width', 0) <= 1000):
            raise Blocked('Library hook needs a reviewed top placement')
    return hooks, evidence


def capture_hooks(page, out, hooks, evidence):
    from .devotional_hooks import hook_tile_spec

    for index, hook in enumerate(hooks):
        spec = hook_tile_spec(hook)
        page.set_content(spec['html'])
        page.evaluate('document.fonts.ready')
        tile = page.locator('#tile')
        size = tile.evaluate("""el => ({
            width: el.clientWidth, height: el.clientHeight,
            overflow: el.scrollWidth > el.clientWidth || el.scrollHeight > el.clientHeight
        })""")
        height = math.ceil(size['height'] * hook['width'] / size['width'])
        for row in evidence:
            shot = row['shot']
            if shot['start'] < hook['end_offset'] and shot['end'] > hook['start_offset']:
                clear_to = row.get('clear_top_px')
                if not isinstance(clear_to, int) or clear_to < hook['y'] + height + 12:
                    raise Blocked('Top hook overlaps the reviewed crown or face clearance')
        tile.screenshot(path=str(out / f'hook-{index}.png'), omit_background=True)


def marker_timeline(words, active, inactive, total_frames):
    """Quantize boundaries once on the output clock, including the gaps."""
    states = []
    cursor = 0
    for index, word in enumerate(words):
        start = round(float(word['start']) * FPS)
        end = round(float(word['end']) * FPS)
        if end <= start:
            raise Blocked('A measured word is shorter than one output frame')
        if cursor < start:
            states.append((inactive[max(0, index - 1)], start - cursor))
        states.append((active[index], end - start))
        cursor = end
    if cursor < total_frames:
        states.append((inactive[-1], total_frames - cursor))
    return states


def write_markers(path, states):
    def entry(image):
        name = image.as_posix().replace("'", "'\\''")
        return f"file '{name}'\noption framerate {FPS}\n"

    path.write_text(
        ''.join(entry(image) + f'duration {frames / FPS:.9f}\n' for image, frames in states)
        + entry(states[-1][0]),
        encoding='utf-8',
    )


def render_inputs(root):
    m = read(root/'mission.json')
    raw = (root/'word-marker-timing.json').read_bytes()
    timing = json.loads(raw.decode('utf-8'))
    if m.get('music_source')!='youtube_shorts_library':
        raise Blocked('Official-library render requires an explicit library mission')
    try:
        duration = float(timing['duration'])
    except (KeyError, TypeError, ValueError) as exc:
        raise Blocked('Word-marker timing requires an explicit duration in seconds') from exc
    words=timing.get('words');scenes=m.get('scenes') or []
    if not scenes or not words or not math.isfinite(duration) or duration<=0:
        raise Blocked('Scenes and measured sung-word timings required')
    previous_end = 0.0
    try:
        if m.get('requested_duration_seconds') is not None and duration != float(m['requested_duration_seconds']):
            raise Blocked('Word-marker duration does not match the mission duration')
        for word in words:
            start, end = float(word['start']), float(word['end'])
            if (not isinstance(word.get('text'), str) or not word['text'].strip()
                    or not previous_end <= start < end <= duration):
                raise Blocked('Invalid or overlapping measured sung words')
            previous_end = end
    except (KeyError, TypeError, ValueError) as exc:
        raise Blocked('Malformed measured sung word or duration') from exc
    offset = timing.get('source_offset_seconds')
    sound_id = timing.get('sound_id')
    if (not isinstance(sound_id, str) or not sound_id.strip() or not isinstance(offset, (int, float))
            or isinstance(offset, bool) or not math.isfinite(offset) or offset < 0
            or timing.get('human_verified') is not True
            or timing.get('unresolved_regions') or timing.get('review_required_regions')):
        raise Blocked('Verified word timings and the exact sound segment offset are required')
    if float(words[0]['start'])>1:
        raise Blocked('Trim library sound to the first sung word before marker rendering')
    return m, timing, duration, hashlib.sha256(raw).hexdigest()


def render(root):
    root = Path(root)
    m, timing, duration, timing_sha256 = render_inputs(root)
    words = timing['words']
    scenes = m['scenes']
    shots = shot_plan(duration, scenes, FPS)
    hooks, evidence = portrait_review(root, timing, timing_sha256, shots)
    review_sha256 = digest(root / REVIEW)
    out=root/'edit/library-short';out.mkdir(parents=True,exist_ok=True)
    cards=cards_module(read(root/'config.json'));bounds=[];inactive_paths={};inactive_for_word=[]
    active_paths = []
    # Headless software capture never opens a desktop window or takes PC focus.
    cards.launch_chromium=lambda pw:pw.chromium.launch(channel='chrome',headless=True,
        args=['--disable-gpu','--disable-gpu-compositing'])
    with cards.CardRenderer() as renderer:
        page=renderer.page;page.set_viewport_size({'width':1080,'height':1920})
        capture_hooks(page, out, hooks, evidence)
        for i,word in enumerate(words):
            first=i//2*2;phrase=words[first:first+2]
            display_words=[w['text'] for w in phrase]
            page.set_content(marker_html(display_words, i-first, brand=''))
            page.evaluate('document.fonts.ready')
            boxes=page.locator('.lyrics .word').evaluate_all('(els)=>els.map(e=>{let r=e.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height}})')
            try:validate_bounds(boxes)
            except ValueError:
                # Sanskrit compounds can be too wide as a two-word pair. Keep
                # the exact sung compound intact and show that one word alone.
                display_words=[word['text']]
                page.set_content(marker_html(display_words, 0, brand=''))
                page.evaluate('document.fonts.ready')
                boxes=page.locator('.lyrics .word').evaluate_all('(els)=>els.map(e=>{let r=e.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height}})')
            bounds.append(validate_bounds(boxes))
            active_paths.append(out / f'word-{i:02}.png')
            page.screenshot(path=str(active_paths[-1]), omit_background=True)
            key=tuple(display_words)
            if key not in inactive_paths:
                path=out/f'inactive-phrase-{len(inactive_paths):03}.png'
                page.set_content(marker_html(display_words, None, brand=''))
                page.evaluate('document.fonts.ready')
                boxes=page.locator('.lyrics .word').evaluate_all('(els)=>els.map(e=>{let r=e.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height}})')
                validate_bounds(boxes)
                page.screenshot(path=str(path),omit_background=True)
                inactive_paths[key]=path
            inactive_for_word.append(inactive_paths[key])
    total_frames = sum(shot['frames'] for shot in shots)
    states = marker_timeline(words, active_paths, inactive_for_word, total_frames)
    write_markers(out / 'markers.txt', states)
    clips = []
    for i,shot in enumerate(shots):
        image=artifact(root,shot['image']);clip=out/f'scene-{i:02}.mp4';clips.append(clip)
        if not image.is_file():raise Blocked('Missing approved scene image')
        subprocess.run(['ffmpeg','-v','error','-y','-i',str(image),'-vf',
            camera_filter(shot['camera'],shot['frames']),
            '-frames:v',str(shot['frames']),'-an','-c:v','libx264','-preset','veryfast','-crf','19','-threads','2',str(clip)],check=True)
    (out/'scenes.txt').write_text(''.join("file '"+p.as_posix()+"'\n" for p in clips),encoding='utf-8')
    target=out/'visuals-with-markers.mp4'
    version=2
    while target.exists():
        target=out/f'visuals-with-markers-v{version}.mp4';version+=1
    vfx=m.get('vfx',True);settings=vfx if isinstance(vfx,dict) else {}
    enabled=vfx is not False and settings.get('enabled',True) is not False
    extra=[];graph='[0:v][1:v]overlay=0:0:format=auto[marked]'
    effects={'enabled':False,'effects':[]}
    if enabled:
        protected=list(DEFAULT_PROTECTED)+list(settings.get('protected_regions') or [])
        effects={'enabled':True,**render_overlay(out/'portrait-vfx.mkv',duration,protected=protected)}
        extra=['-i',str(out/'portrait-vfx.mkv')]
        graph=('[2:v]scale=1080:1920:flags=bilinear,format=rgba[fx];'
               '[0:v][fx]overlay=0:0:format=auto[scene];'
               '[scene][1:v]overlay=0:0:format=auto[marked]')
    hook_input = 2 + len(extra) // 2
    for index, hook in enumerate(hooks):
        extra.extend(['-i', str(out / f'hook-{index}.png')])
        source = 'marked' if index == 0 else f'hookout{index-1}'
        x = (WIDTH - hook['width']) // 2
        start, end = hook['start_offset'], hook['end_offset']
        graph += (
            f";[{hook_input + index}:v]format=rgba,scale={hook['width']}:-2[hook{index}];"
            f"[{source}][hook{index}]overlay={x}:{hook['y']}:format=auto:"
            f"enable='gte(t,{start})*lt(t,{end})'[hookout{index}]"
        )
    graph += f";[hookout{len(hooks)-1}]format=yuv420p[v]"
    subprocess.run(['ffmpeg','-v','error','-y','-f','concat','-safe','0','-i',str(out/'scenes.txt'),
        '-f','concat','-safe','0','-i',str(out/'markers.txt'),*extra,'-filter_complex',
        graph,'-map','[v]','-t',str(duration),
        '-an','-r',str(FPS),'-frames:v',str(total_frames),'-c:v','libx264','-preset','veryfast','-threads','2','-filter_complex_threads','1',
        '-crf','19','-movflags','+faststart',str(target)],check=True)
    from .subscribe_cta import apply_short
    cta=apply_short(root,target,seconds=total_frames/FPS,after_hook=True)
    target=Path(cta['file'])
    if (digest(root / REVIEW) != review_sha256
            or digest(root / 'word-marker-timing.json') != timing_sha256):
        raise Blocked('Library source or framing review changed during render')
    portrait_review(root, timing, timing_sha256, shots)
    result={'status':'RENDERED','file':str(target),'sha256':digest(target),'layout_policy':VERSION,
            'word_marker_timing_sha256':timing_sha256,
            'portrait_review_sha256':review_sha256,
            'hook_style':'electric-yellow-black-outline-v4',
            'sound_id':timing['sound_id'],
            'source_offset_seconds':timing['source_offset_seconds'],
            'marker_fps':FPS,
            'bounds_checked':len(bounds),'silent_for_official_mobile_music':False,
            'original_audio':'local original click/bell SFX only','official_library_music_embedded':False,
            'requires_official_mobile_music_attachment':True,'subscribe_cta':cta,
            'sung_timing_human_verified':timing.get('human_verified') is True,
            'unresolved_timing_regions':timing.get('unresolved_regions',[]),
            'review_required_regions':timing.get('review_required_regions',[]),
            'timing_method':timing.get('method',timing.get('timing_method','unspecified')),
            'timing_coverage_claim':timing.get('coverage_claim','not certified'),
            'gap_display':'previous exact phrase remains visible with no active gold marker',
            'inactive_phrase_states':len(inactive_paths),
            'shot_count':len(shots),'distinct_images':len({s['image'] for s in shots}),
            'shots':shots,'vfx':effects,'camera_modes':sorted({s['camera'] for s in shots}),
            'duration_seconds':duration,'planned_frames':sum(s['frames'] for s in shots)}
    write(root/'qa/library-short-render.json',result)
    return result
