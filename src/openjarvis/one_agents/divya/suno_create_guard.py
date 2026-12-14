"""Manual Create holds shared by the queue and the LAO browser worker."""
from pathlib import Path

from .core import Blocked, read


def require_automatic_create_allowed(root):
    hold = Path(root) / 'runtime/manual-create-handoff.json'
    if hold.exists() and read(hold).get('active') is True:
        raise Blocked('SUNO_MANUAL_CREATE_HANDOFF: owner will click Create; automatic submission is disabled')
