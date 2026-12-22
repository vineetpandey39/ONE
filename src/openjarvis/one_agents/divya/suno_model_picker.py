"""Select an explicitly requested existing model, never custom-model creation."""
import re
from .core import Blocked


def ensure_exact_model(page, model):
    selected = page.get_by_role('button', name=model+' Model', exact=True)
    if selected.is_visible():
        return model
    picker = page.get_by_role('button', name=re.compile(r'^v[0-9][A-Za-z0-9.\-]* Model$'))
    if picker.count() != 1 or not picker.is_visible():
        raise Blocked('SUNO_MODEL_REQUIRED: model picker unavailable; no fallback')
    picker.click()
    dialog = page.get_by_role('dialog')
    option = dialog.get_by_text(model, exact=True)
    if option.count() != 1 or not option.is_visible():
        page.keyboard.press('Escape')
        raise Blocked('SUNO_MODEL_REQUIRED: exact '+model+' unavailable; no fallback')
    option.click()
    if not selected.is_visible():
        raise Blocked('SUNO_MODEL_REQUIRED: exact model readback differs; refuse Create')
    return model
