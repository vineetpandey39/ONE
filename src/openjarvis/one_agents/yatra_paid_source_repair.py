"""Reuse paid narration for an explicitly source-only reviewed visual repair."""
import hashlib
import json
from pathlib import Path


def permits_paid_source_repair(payload, original, repaired, root):
    if payload.get('stage') not in {'visuals', 'capture', 'render'}:
        return False
    if (repaired.get('editorial_repair') or {}).get('status') != 'approved_source_url_repair_script_unchanged':
        return False
    script = str(repaired.get('full_script') or '').strip()
    if not script or script != str(original.get('full_script') or '').strip():
        return False
    root = Path(root)
    try:
        voice_dir = root/'narration'
        manifest_path = voice_dir/'narration.segments.json'
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        receipt = json.loads((voice_dir/'fabula-receipt.json').read_text(encoding='utf-8'))
        narration = receipt.get('narration') or {}
        segments = manifest.get('segments') or []
        return (receipt.get('checkpoint') == payload.get('preproduction_job')
                and narration.get('ok') is True and narration.get('status') == 'Successful'
                and Path(narration.get('manifest') or '').resolve() == manifest_path.resolve()
                and (voice_dir/'script.txt').read_text(encoding='utf-8').strip() == script
                and manifest.get('script_sha256') == hashlib.sha256(script.encode('utf-8')).hexdigest()
                and len(segments) == 20
                and all(Path(s['path']).is_file() and float(s['seconds']) > 0 for s in segments))
    except (OSError, ValueError, KeyError, TypeError):
        return False
