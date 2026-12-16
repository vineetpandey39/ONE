"""Read only the visible full playbar, never a related-song duration."""
import re
from urllib.parse import urlsplit


def duration_from_player(rows, song_url):
    expected=urlsplit(song_url).path
    for row in rows:
        paths={urlsplit(h).path for h in row.get('title_links',[])}
        if paths!={expected}:continue
        clocks=re.findall(r'(?m)^\s*(\d+):([0-5]\d)\s*$',row.get('text',''))
        if len(clocks)!=2:continue
        current,total=[int(m)*60+int(s) for m,s in clocks]
        if total>0 and 0<=current<=total:return total
    return None


def rendered_duration(page,song_url):
    rows=page.locator('[data-playbar="true"]').evaluate_all('''els=>els.filter(e=>e.getClientRects().length).map(e=>({text:e.innerText,title_links:Array.from(e.querySelectorAll('a[aria-label^="Playbar: Title for"]')).map(a=>a.href)}))''')
    return duration_from_player(rows,song_url),rows
