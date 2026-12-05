"""ALANKAAR visual bed and own CTA SFX for official Shorts-library attachment."""
from pathlib import Path
import subprocess
from .core import read, write, artifact, digest, Blocked
from .render import cards_module
from .shorts_lyrics import marker_html, validate_bounds, VERSION
from .portrait_vfx import shot_plan, camera_filter, render_overlay, DEFAULT_PROTECTED


def render(root):
    root=Path(root);m=read(root/'mission.json');timing=read(root/'word-marker-timing.json')
    if m.get('music_source')!='youtube_shorts_library':
        raise Blocked('Official-library render requires an explicit library mission')
    words=timing['words'];duration=float(timing['duration']);scenes=m.get('scenes') or []
    if not scenes or not words or duration<=0:raise Blocked('Scenes and measured sung-word timings required')
    for i,w in enumerate(words):
        if not 0<=float(w['start'])<float(w['end'])<=duration:
            raise Blocked('Invalid sung-word timestamp')
        if i and float(w['start'])<float(words[i-1]['end']):raise Blocked('Overlapping sung words')
    out=root/'edit/library-short';out.mkdir(parents=True,exist_ok=True)
    cards=cards_module(read(root/'config.json'));bounds=[]
    # Headless software capture never opens a desktop window or takes PC focus.
    cards.launch_chromium=lambda pw:pw.chromium.launch(channel='chrome',headless=True,
        args=['--disable-gpu','--disable-gpu-compositing'])
    with cards.CardRenderer() as renderer:
        page=renderer.page;page.set_viewport_size({'width':1080,'height':1920})
        page.set_content(marker_html([''],0))
        page.locator('.lyrics').evaluate('(e)=>e.remove()')
        page.screenshot(path=str(out/'no-sung-word.png'),omit_background=True)
        for i,word in enumerate(words):
            first=i//2*2;phrase=words[first:first+2]
            # Never leave a rasterized hook underneath the first CTA.
            cta_start=min(8.0,duration-5.0)
            hook=m.get('display_title','') if i<4 and float(word['end'])<=cta_start else ''
            page.set_content(marker_html([w['text'] for w in phrase],i-first,
                hook=hook))
            page.evaluate('document.fonts.ready')
            boxes=page.locator('.lyrics .word').evaluate_all('(els)=>els.map(e=>{let r=e.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height}})')
            try:validate_bounds(boxes)
            except ValueError:
                # Sanskrit compounds can be too wide as a two-word pair. Keep
                # the exact sung compound intact and show that one word alone.
                page.set_content(marker_html([word['text']],0,
                    hook=hook))
                page.evaluate('document.fonts.ready')
                boxes=page.locator('.lyrics .word').evaluate_all('(els)=>els.map(e=>{let r=e.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height}})')
            bounds.append(validate_bounds(boxes))
            page.screenshot(path=str(out/f'word-{i:02}.png'),omit_background=True)
    rows=[]
    if float(words[0]['start'])>0:
        if float(words[0]['start'])>1:
            raise Blocked('Trim library sound to the first sung word before marker rendering')
        rows += ["file '"+(out/'no-sung-word.png').as_posix()+"'",f'duration {float(words[0]["start"]):.6f}']
    for i,word in enumerate(words):
        end=float(word['end'])
        rows += ["file '"+(out/f'word-{i:02}.png').as_posix()+"'",f'duration {end-float(word["start"]):.6f}']
        next_start=float(words[i+1]['start']) if i+1<len(words) else duration
        if next_start>end:
            rows += ["file '"+(out/'no-sung-word.png').as_posix()+"'",f'duration {next_start-end:.6f}']
    rows += ["file '"+(out/'no-sung-word.png').as_posix()+"'"]
    (out/'markers.txt').write_text('\n'.join(rows),encoding='utf-8')
    clips=[];shots=shot_plan(duration,scenes)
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
    extra=[];graph='[0:v][1:v]overlay=0:0:format=auto,format=yuv420p[v]'
    effects={'enabled':False,'effects':[]}
    if enabled:
        protected=list(DEFAULT_PROTECTED)+list(settings.get('protected_regions') or [])
        effects={'enabled':True,**render_overlay(out/'portrait-vfx.mkv',duration,protected=protected)}
        extra=['-i',str(out/'portrait-vfx.mkv')]
        graph=('[2:v]scale=1080:1920:flags=bilinear,format=rgba[fx];'
               '[0:v][fx]overlay=0:0:format=auto[scene];'
               '[scene][1:v]overlay=0:0:format=auto,format=yuv420p[v]')
    subprocess.run(['ffmpeg','-v','error','-y','-f','concat','-safe','0','-i',str(out/'scenes.txt'),
        '-f','concat','-safe','0','-i',str(out/'markers.txt'),*extra,'-filter_complex',
        graph,'-map','[v]','-t',str(duration),
        '-an','-r','30','-c:v','libx264','-preset','veryfast','-threads','2','-filter_complex_threads','1',
        '-crf','19','-movflags','+faststart',str(target)],check=True)
    from .subscribe_cta import apply_short
    cta=apply_short(root,target,seconds=duration)
    target=Path(cta['file'])
    result={'status':'RENDERED','file':str(target),'sha256':digest(target),'layout_policy':VERSION,
            'bounds_checked':len(bounds),'silent_for_official_mobile_music':False,
            'original_audio':'local original click/bell SFX only','official_library_music_embedded':False,
            'requires_official_mobile_music_attachment':True,'subscribe_cta':cta,
            'sung_timing_human_verified':timing.get('human_verified') is True,
            'unresolved_timing_regions':timing.get('unresolved_regions',[]),
            'shot_count':len(shots),'distinct_images':len({s['image'] for s in shots}),
            'shots':shots,'vfx':effects,'camera_modes':sorted({s['camera'] for s in shots}),
            'duration_seconds':duration,'planned_frames':sum(s['frames'] for s in shots)}
    write(root/'qa/library-short-render.json',result)
    return result
