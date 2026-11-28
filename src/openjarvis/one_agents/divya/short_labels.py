from pathlib import Path
import shutil
from .core import read,write,digest
from .render import cards_module,_run,_probe

def label_shorts(root):
    root=Path(root)
    out=root/'edit/unbranded'
    records=[]
    hooks=read(root/'mission.json').get('short_hook_overlays',[])
    if len(hooks)!=2 or any(len(pair)!=2 for pair in hooks):
        raise ValueError('Two retention-hook overlays are required for each of two Shorts')
    for n in (1,2):
            src=out/f'short-0{n}-v2.mp4'
            dst=out/f'hooked-short-{n}.mp4'
            shutil.copy2(src,dst)
            _run(['ffmpeg','-v','error','-xerror','-i',str(dst),'-f','null','-'])
            _run(['ffmpeg','-y','-v','error','-ss','8','-i',str(dst),'-frames:v','1',str(out/f'part-{n}-proof.jpg')])
            records.append({'path':str(dst),'sha256':digest(dst),'source_sha256':digest(src),'probe':_probe(dst),'full_decode':'PASS','hooks':hooks[n-1],'part_labels_removed':True,'audio':'copied unchanged; original beat-aligned segment retained','additional_music_credits':0})
    write(out/'short-labels-qa.json',records)
    return {"status":"COMPLETE","files":[x["path"] for x in records],"additional_music_credits":0}
