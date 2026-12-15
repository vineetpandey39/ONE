"""Official Suno WAV acquisition; no conversion or silent lossy fallback."""
from pathlib import Path
import json,subprocess
from .core import Blocked

FORMAT='WAV'
VERSION='suno-native-wav-v1'

def selected(button):
    return 'bg-foreground-primary' in (button.get_attribute('class') or '').split()

def select_wav(page):
    wav=page.get_by_role('button',name='WAV',exact=True)
    if wav.count()!=1 or not wav.is_visible() or not wav.is_enabled():
        raise Blocked('SUNO_NATIVE_WAV_UNAVAILABLE: no quota reserved; no MP3 fallback')
    if not selected(wav):wav.click()
    for label in ('MP3','M4A','MP4 video asset'):
        other=page.get_by_role('button',name=label,exact=True)
        if other.count() and selected(other):other.click()
    if not selected(wav):raise Blocked('SUNO_WAV_SELECTION_UNVERIFIED: no unlock authorized')
    return {'format':'WAV','selection_verified':True,'native_format_policy':VERSION}

def validate(path):
    path=Path(path)
    with path.open('rb') as stream:header=stream.read(12)
    if header[:4]!=b'RIFF' or header[8:12]!=b'WAVE':
        raise Blocked('Official download is not RIFF/WAVE; never relabel or convert')
    result=subprocess.run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)],capture_output=True,check=True)
    media=json.loads(result.stdout.decode('utf-8'))
    streams=[s for s in media['streams'] if s.get('codec_type')=='audio']
    if media['format'].get('format_name')!='wav' or not streams or not all(s.get('codec_name','').startswith('pcm_') for s in streams):
        raise Blocked('Native WAV must contain PCM audio, not a lossy codec wrapper')
    return {'format':'WAV','container':'RIFF/WAVE','codec':streams[0]['codec_name'],'duration':float(media['format']['duration']),'native_format_policy':VERSION}
