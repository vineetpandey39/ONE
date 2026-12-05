"""ALANKAAR's reusable silent bed for official Shorts-library attachment."""
from pathlib import Path
import subprocess
from .core import read, write, artifact, digest, Blocked
from .render import cards_module
from .shorts_lyrics import marker_html, validate_bounds, VERSION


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
        for i,word in enumerate(words):
            first=i//2*2;phrase=words[first:first+2]
            page.set_content(marker_html([w['text'] for w in phrase],i-first,
                hook=m.get('display_title','') if i<4 else ''))
            page.evaluate('document.fonts.ready')
            boxes=page.locator('.lyrics .word').evaluate_all('(els)=>els.map(e=>{let r=e.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height}})')
            bounds.append(validate_bounds(boxes))
            page.screenshot(path=str(out/f'word-{i:02}.png'),omit_background=True)
    rows=[]
    if float(words[0]['start'])>0:
        # The preview must not highlight a lyric during an instrumental lead-in.
        raise Blocked('Trim library sound to the first sung word before marker rendering')
    for i,word in enumerate(words):
        end=float(words[i+1]['start']) if i+1<len(words) else duration
        rows += ["file '"+(out/f'word-{i:02}.png').as_posix()+"'",f'duration {end-float(word["start"]):.6f}']
    rows += ["file '"+(out/f'word-{len(words)-1:02}.png').as_posix()+"'"]
    (out/'markers.txt').write_text('\n'.join(rows),encoding='utf-8')
    clips=[];frames=round(duration*30/len(scenes))+1
    for i,scene in enumerate(scenes):
        image=artifact(root,scene['image']);clip=out/f'scene-{i:02}.mp4';clips.append(clip)
        if not image.is_file():raise Blocked('Missing approved scene image')
        subprocess.run(['ffmpeg','-v','error','-y','-i',str(image),'-vf',
            "scale=1200:2134,crop=1080:1920,zoompan=z='1+0.00065*on':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d="+str(frames)+":s=1080x1920:fps=30,format=yuv420p",
            '-frames:v',str(frames),'-an','-c:v','libx264','-preset','veryfast','-crf','19','-threads','2',str(clip)],check=True)
    (out/'scenes.txt').write_text(''.join("file '"+p.as_posix()+"'\n" for p in clips),encoding='utf-8')
    target=out/'visuals-with-markers.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-f','concat','-safe','0','-i',str(out/'scenes.txt'),
        '-f','concat','-safe','0','-i',str(out/'markers.txt'),'-filter_complex',
        '[0:v][1:v]overlay=0:0:format=auto,format=yuv420p[v]','-map','[v]','-t',str(duration),
        '-an','-r','30','-c:v','libx264','-preset','veryfast','-threads','2','-filter_complex_threads','1',
        '-crf','19','-movflags','+faststart',str(target)],check=True)
    result={'status':'RENDERED','file':str(target),'sha256':digest(target),'layout_policy':VERSION,
            'bounds_checked':len(bounds),'silent_for_official_mobile_music':True,
            'sung_timing_human_verified':timing.get('human_verified') is True}
    write(root/'qa/library-short-render.json',result)
    return result
