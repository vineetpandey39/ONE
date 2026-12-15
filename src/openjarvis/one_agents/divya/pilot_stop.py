"""An owner withdrawal is terminal for an isolated pilot's recovery work."""
from pathlib import Path
from .core import Blocked, digest, read

STOPPED_ACTIONS = frozenset({
    'music_browser_prepare', 'music_browser_generate', 'music_browser_download',
    'music_versions_audit', 'music_compose', 'music_pilot', 'finish_pipeline',
    'render', 'render_review', 'prepare_edit', 'prepare_draft', 'reframe_shorts',
})


def owner_pause(root, action):
    path = Path(root) / 'runtime/owner-stop-pilot.json'
    if action not in STOPPED_ACTIONS or not path.is_file():
        return None
    stop = read(path)
    # Presence is fail-closed: historical authorization never overrides a stop.
    return {'status': 'OWNER_PAUSED_PILOT', '_blocked': True,
            'blocked_reason': 'Owner stopped pilot recovery; no download, unlock, generation, audit or render',
            'owner_instruction': stop.get('owner_instruction'),
            'owner_stop_sha256': digest(path), 'handed_to': None,
            'automatic_retry': False, 'further_pilot_spend_authorized': False}


def require_recovery_allowed(root, action):
    if owner_pause(root, action):
        raise Blocked('OWNER_PAUSED_PILOT: owner-stop-pilot.json withdraws recovery authorization')
