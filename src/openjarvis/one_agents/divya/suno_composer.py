"""Selectors for the observed composer, independent of unrelated Suno tabs/menus."""
import re
from urllib.parse import urlsplit


def composer_pages(pages):
    return [p for p in pages if urlsplit(p.url).hostname == 'suno.com'
            and urlsplit(p.url).path in {'/create', '/auth/session-recovery'}]


def options_header(page):
    # Expanded accessible name includes a selected-option summary; nested SVG
    # whitespace also makes anchored textContent matching unreliable.
    return page.locator('[role="button"][aria-expanded]').filter(
        has_text=re.compile('More options', re.IGNORECASE))
