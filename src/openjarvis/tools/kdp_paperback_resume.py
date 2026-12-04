"""Fail-closed browser gates for resuming a saved KDP paperback."""

from decimal import Decimal
import re
from urllib.parse import urlsplit

from openjarvis.tools.kdp_browser_publisher import _AI_VALUES, _read_assigned_isbn

_DISCLOSURE_FIELDS = {"text": "Texts", "images": "Images", "translations": "Translations"}


def require_step(page, draft_id: str, title: str, step: str) -> None:
    current = urlsplit(page.url)
    if (current.scheme != "https" or current.netloc != "kdp.amazon.com"
            or current.path != f"/en_US/print-setup/paperback/{draft_id}/{step}"
            or not page.get_by_text(title, exact=True).first.is_visible()):
        raise RuntimeError(f"Could not verify the expected KDP paperback {step} page")


def require_us_price(page, approved_usd: Decimal) -> tuple[Decimal, Decimal]:
    """Read the primary Amazon.com row before entering an approved price."""
    text = page.locator("body").inner_text()
    row = re.search(
        r"Amazon\.com\s*\(Primary Marketplace\)\s*\$\s*USD\s*"
        r"Min\. \$(\d+\.\d{2}), Max\. \$(\d+\.\d{2})\s*\$(\d+\.\d{2})",
        text,
    )
    if row is None:
        raise RuntimeError("Could not read the Amazon.com paperback limits and print cost")
    minimum, maximum, cost = map(Decimal, row.groups())
    if not approved_usd.is_finite() or not minimum <= approved_usd <= maximum:
        raise ValueError(
            f"KDP Amazon.com paperback price {approved_usd} USD is outside "
            f"{minimum}–{maximum} USD; print cost {cost} USD"
        )
    return minimum, cost


def require_saved_uploads(page, isbn: str, interior_name: str, cover_name: str) -> None:
    if _read_assigned_isbn(page, require_free_confirmation=True) != isbn:
        raise RuntimeError("The saved paperback ISBN does not match the checkpoint")
    text = page.locator("body").inner_text()
    if (f'Manuscript "{interior_name}" uploaded successfully!' not in text
            or f'Cover "{cover_name}" uploaded successfully!' not in text):
        raise RuntimeError("KDP does not show both checkpoint PDF uploads")


def set_disclosure_levels(page, levels: dict[str, str], labels: dict[str, str]) -> None:
    """Require explicit title-specific answers and verify every control."""
    if labels.keys() != levels.keys() or levels.keys() != _AI_VALUES.keys() or any(
        levels[kind] not in values for kind, values in _AI_VALUES.items()
    ):
        raise ValueError("The paperback requires all three title-specific AI disclosures")
    controls = {
        kind: page.locator("p[mdn-text]").filter(has_text=re.compile(f"^{field}$"))
        .locator("xpath=..").locator("[role=combobox]")
        for kind, field in _DISCLOSURE_FIELDS.items()
    }
    if any(control.count() != 1 for control in controls.values()):
        raise RuntimeError("Could not identify all three paperback AI disclosure controls")
    for kind, control in controls.items():
        value = control.locator("[mdn-select-value]")
        if value.inner_text().strip() != labels[kind]:
            control.click()
            page.locator("[role=option]").filter(
                has_text=re.compile(f"^{re.escape(labels[kind])}$")
            ).click()
        if value.inner_text().strip() != labels[kind]:
            raise RuntimeError(f"KDP did not retain the paperback AI {kind} disclosure")
