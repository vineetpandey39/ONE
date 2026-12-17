"""Approved portrait lyric layout shared by ALANKAAR render paths.

Coordinates are for 1080x1920. Reserve the lower app/creator attribution lane
and the right action rail; preserve shaped Devanagari and transparent artwork.
"""
import html

VERSION = 'shloka-short-lyrics-safe-v2-contrast'
LYRIC_STYLE_VERSION='measured-gold-glyph-contrast-v2'
BASE_GLYPH_CSS='-webkit-text-stroke:2.6px #020711;paint-order:stroke fill;text-shadow:3px 0 #020711,-3px 0 #020711,0 3px #020711,0 -3px #020711,2px 2px #020711,-2px 2px #020711,2px -2px #020711,-2px -2px #020711,0 4px 2px #020711;'
ACTIVE_GLYPH_CSS='-webkit-text-stroke:1px #020711;paint-order:stroke fill;text-shadow:0 1px 0 #020711;'
TOP = 1280
FONT_SIZE = 76
LEFT = 60
RIGHT = 180
BOTTOM = 1400
HOOK_TOP = 1170


def marker_html(words, active_index, *, hook='', brand='SHLOKA BY SHLOKA'):
    """Show only supplied sung words; never invent an upcoming sacred line."""
    if not words or (active_index is not None and not 0 <= active_index < len(words)):
        raise ValueError('Marker requires supplied lyric words and an active word')
    spans=' '.join('<span class="word '+('current' if i==active_index else '')+'">'
                   +html.escape(str(word))+'</span>' for i,word in enumerate(words))
    # Upcoming-line previews are omitted on Shorts: YouTube Create's attribution
    # pill can cover that line even when the primary lyric is above channel UI.
    return f'''<html lang="hi"><meta charset="utf-8"><style>
    *{{box-sizing:border-box}}body{{margin:0;width:1080px;height:1920px;background:transparent;
    font-family:'Nirmala UI';color:#fff6db}}
    .brand{{position:absolute;top:55px;left:55px;font:700 23px 'Segoe UI';letter-spacing:2px;text-shadow:0 2px 5px #000}}
    .hook{{position:absolute;top:{HOOK_TOP}px;left:{LEFT}px;right:{RIGHT}px;text-align:center;
    font-size:38px;font-weight:900;color:#ffdb68;text-shadow:0 3px 7px #001}}
    .lyrics{{position:absolute;top:{TOP}px;left:{LEFT}px;right:{RIGHT}px;text-align:center;
    font-size:{FONT_SIZE}px;font-weight:900;line-height:1.4;{BASE_GLYPH_CSS}}}
    .word{{display:inline-block;padding:0 12px;border-radius:14px}}
    .current{{background:#f7ce64;color:#08121f;{ACTIVE_GLYPH_CSS}box-shadow:0 0 0 3px #ffe4a599}}
    </style><div class="brand">{html.escape(brand)}</div>
    <div class="hook">{html.escape(hook)}</div><div class="lyrics">{spans}</div></html>'''


def validate_bounds(boxes):
    """Fail render QA if shaped lyric glyphs drift into app controls."""
    if not boxes:
        raise ValueError('Missing measured lyric bounds')
    for box in boxes:
        if (box['x'] < LEFT or box['y'] < TOP or box['width'] <= 0 or box['height'] <= 0
                or box['x']+box['width'] > 1080-RIGHT
                or box['y']+box['height'] > BOTTOM):
            raise ValueError('Short lyric overflows the approved mobile safe area; shorten the phrase')
    return {'ok':True,'policy':VERSION,'top':TOP,'font_px':FONT_SIZE,'bottom':BOTTOM}
