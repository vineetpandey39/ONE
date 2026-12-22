"""Recover missing registered visual preset before encode, never alter music."""
from pathlib import Path
from .core import read,write,digest,fingerprint,mission_lock,Blocked


def resolve_existing_preset(deity,explicit=None):
    from .presets import PRESETS
    matches=[name for name,value in PRESETS.items() if str(value['deity']).casefold()==str(deity).casefold()]
    if explicit is not None:
        if explicit not in matches:raise Blocked('Explicit render preset differs from registered deity')
        return explicit
    if len(matches)!=1:raise Blocked('No unambiguous existing render preset for deity; review required')
    return matches[0]


def repair(root,payload):
    root=Path(root).resolve();mp=root/'mission.json';rp=root/'reviews/render-preset-recovery.json'
    with mission_lock(root):
        m=read(mp)
        if rp.exists():
            prior=read(rp)
            if prior.get('payload_sha256')!=fingerprint(payload) or m.get('preset')!=prior.get('selected_preset') or fingerprint({k:v for k,v in m.items() if k!='preset'})!=prior.get('preserved_fields_sha256'):raise Blocked('Existing preset recovery or source fields changed')
            return prior
        if digest(mp)!=payload.get('mission_sha256'):raise Blocked('Preset recovery mission source changed')
        if m.get('preset') is not None or m.get('composition_type')!='original_bhajan' or m.get('native_image_review_required') is not True:raise Blocked('Only missing preset in native-reviewed original mission can recover')
        if (root/'publishing/package.json').exists() or any(p.suffix.lower() in {'.mp4','.mov','.mkv','.webm'} for p in (root/'edit').rglob('*') if p.is_file()):raise Blocked('Encoded or sealed episode cannot change render preset')
        selected=resolve_existing_preset(m.get('deity'));before=digest(mp);preserved=fingerprint({k:v for k,v in m.items() if k!='preset'})
        archive=root/'lineage/render-preset-recovery';archive.mkdir(parents=True,exist_ok=False);(archive/'mission-before.json').write_bytes(mp.read_bytes())
        m['preset']=selected;write(mp,m)
        receipt={'status':'MISSING_REGISTERED_RENDER_PRESET_RECOVERED','selected_preset':selected,'mission_before_sha256':before,'mission_after_sha256':digest(mp),'preserved_fields_sha256':preserved,'payload_sha256':fingerprint(payload),'before_path':str((archive/'mission-before.json').relative_to(root)),'music_lyrics_scenes_unchanged':True,'new_provider_calls':0}
        write(rp,receipt);return receipt
