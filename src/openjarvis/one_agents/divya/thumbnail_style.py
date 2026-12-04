"""Shloka By Shloka golden/blue thumbnail typography over original artwork.

Artwork must be created with subject left and title space right. Hindi is
typeset locally using the existing Chromium card renderer, never painted by AI.
"""
import base64
from html import escape
from pathlib import Path
from .core import digest, write
from .render import cards_module
from . import thumbnail_bible

STYLE = {
    'id': 'SHLOKA_STORY_FIRST_V2',
    'creative_bible': thumbnail_bible.VERSION,
    'composition': 'one canonical deity hero; one lyric-grounded story moment; short Hindi hook in clean opposite lane',
    'palette': {'blue': '#043c79', 'cyan': '#23c9f5', 'gold': '#ffd65c'},
    'rules': ['Original deity artwork for each topic', 'Two to four Hindi title words',
              'Correct Nirmala UI shaping; no AI lettering',
              'No opaque hook card or divider stripe; preserve the artwork copy lane',
              'No invented view counts, scripture claims or duration badges',
              'Inspect at 320x180 before upload; retain title safe space',
              'Shorts use portrait crop and a truthful curiosity hook, never PART labels',
              'Deity never performs self-worship; preserve iconography and anatomy',
              'Mobile preview is review-only; ECHO uploads only the canonical 1280x720 file'],
}

def render_thumbnails(config, art_path, out, title_lines, subtitle, hooks, creative=None, landscape_hook=None):
    if not 1 <= len(title_lines) <= 2 or any(len(s) > 16 for s in title_lines):
        raise ValueError('Keep title to one or two short lines for mobile readability')
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    art_path = Path(art_path)
    art = 'data:image/png;base64,' + base64.b64encode(art_path.read_bytes()).decode()
    title = '<br>'.join(escape(s) for s in title_lines)
    # The landscape thumbnail sells the specific curiosity/consequence, while
    # the searchable title remains in YouTube metadata.  This mirrors the
    # YATRA/PLANEXIUM story-first contract and prevents a generic song title
    # from being mistaken for a high-CTR hook.
    landscape_hook = str(landscape_hook or (hooks[0] if hooks else 'दिव्य भक्ति')).strip()
    hook_words = landscape_hook.split()
    split_at = max(1, (len(hook_words) + 1) // 2)
    hook_line_1 = escape(' '.join(hook_words[:split_at]))
    hook_line_2 = escape(' '.join(hook_words[split_at:]))
    hook_markup = f'<span class="hook-a">{hook_line_1}</span>'
    if hook_line_2:
        hook_markup += f'<br><span class="hook-b">{hook_line_2}</span>'
    common = """*{box-sizing:border-box}html,body{margin:0;overflow:hidden;background:#043465}
    .title{font-family:'Nirmala UI';font-weight:900;color:#ffdc62;
    -webkit-text-stroke:3px #111827;paint-order:stroke fill;
    text-shadow:0 4px 0 #0a0f18,0 8px 18px #000c}
    .brand{font:600 19px 'Segoe UI';letter-spacing:2px;color:#fff0bf}
    """
    html = f'''<html lang="hi"><meta charset="utf-8"><style>{common}
    html,body{{width:1280px;height:720px}}
    .art{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}}
    .shade{{position:absolute;left:620px;right:0;top:0;bottom:0;
      background:linear-gradient(90deg,transparent 0%,#031c3a55 42%,#02142caa 100%)}}
    .copy{{position:absolute;left:700px;right:38px;top:166px;text-align:center}}
    .hook-card{{position:relative;padding:0;background:transparent}}
    .title{{font-size:91px;line-height:1.08;margin:0;letter-spacing:-2px;
      -webkit-text-stroke:5px #06142b;text-shadow:0 7px 0 #091126,0 13px 24px #000c}}
    .hook-a{{color:#fff}}.hook-b{{color:#ffd84f}}
    .sub{{display:inline-block;font:900 27px 'Nirmala UI';color:#06111f;margin-top:24px;
      padding:8px 17px;background:#ffd84f;border-radius:8px;box-shadow:0 5px 14px #0008;text-shadow:none}}
    .brand{{position:absolute;right:60px;top:43px}}
    </style><img class="art" src="{art}"><div class="shade"></div>
    <div class="brand">SHLOKA BY SHLOKA</div><div class="copy"><div class="hook-card"><div class="title">{hook_markup}</div></div>
    <div class="sub">{escape(subtitle)}</div></div>
    <script>
    // Each authored line stays one line; shrink only when a line or the block would overflow.
    const copy=document.querySelector('.copy'),title=document.querySelector('.title');
    let size=104;
    while(size>64&&(title.scrollWidth>copy.clientWidth||copy.getBoundingClientRect().bottom>700)){{
      size-=4;title.style.fontSize=size+'px';}}
    </script></html>'''
    files=[]
    cards=cards_module(config)
    # A lost CUDA/NVIDIA device can also break Chrome's screenshot compositor.
    # Thumbnail typography still needs Chromium shaping, so launch this scoped
    # renderer with software compositing rather than degrading Hindi to Pillow.
    def software_chromium(pw):
        errors=[]
        for channel in ('chrome','msedge'):
            try:
                return pw.chromium.launch(channel=channel,args=['--disable-gpu','--disable-gpu-compositing'])
            except Exception as exc:
                errors.append(f'{channel}: {str(exc).splitlines()[0]}')
        raise RuntimeError('No software Chromium renderer: '+' | '.join(errors))
    cards.launch_chromium=software_chromium
    with cards.CardRenderer() as r:
        p=r.page
        def capture(name, markup, w, h):
            p.set_viewport_size({'width':w,'height':h});p.set_content(markup);p.evaluate('document.fonts.ready')
            (out/(name+'.html')).write_text(markup,encoding='utf-8')
            target=out/(name+'.jpg');p.screenshot(path=str(target),type='jpeg',quality=100)
            files.append({'path':str(target),'sha256':digest(target),'width':w,'height':h})
        capture('thumbnail-golden-blue-v2',html,1280,720)
        # Browser-scaled preview verifies real Hindi glyphs at feed size.
        p.evaluate("document.body.style.transform='scale(.25)';document.body.style.transformOrigin='top left'")
        p.set_viewport_size({'width':320,'height':180})
        preview=out/'thumbnail-mobile-preview-only.jpg'
        p.screenshot(path=str(preview),type='jpeg',quality=100)
        for n,hook in enumerate(hooks,1):
            long_title=len(' '.join(title_lines))>12
            portrait_title=title if long_title else escape(' '.join(title_lines))
            copy_top=1100 if long_title else 1250
            title_size=130 if long_title else 166
            portrait=f'''<html lang="hi"><meta charset="utf-8"><style>{common}
            html,body{{width:1080px;height:1920px}}
            .art{{position:absolute;inset:0;background:url('{art}') 30% top/auto 1920px no-repeat}}
            .shade{{position:absolute;inset:0;background:linear-gradient(0deg,#03284ef2 0%,#03284ecc 27%,transparent 64%)}}
            .part{{position:absolute;left:55px;right:55px;top:105px;padding:18px 28px;border:3px solid #ffdc62;border-radius:20px;background:linear-gradient(120deg,#7822b7ee,#bb216cee);font-family:'Nirmala UI';font-size:62px;font-weight:900;line-height:1.35;color:#ffe475;text-align:center}}
            .copy{{position:absolute;left:45px;right:45px;top:{copy_top}px;text-align:center}}
            .title{{font-size:{title_size}px;line-height:1.3}}.hook{{font:600 48px 'Nirmala UI';color:white;line-height:1.6;margin-top:24px}}
            .brand{{font-size:26px;margin-top:50px}}
            </style><div class="art"></div><div class="shade"></div><div class="part">{escape(hook)}</div>
            <div class="copy"><div class="title">{portrait_title}</div>
            <div class="brand">SHLOKA BY SHLOKA</div></div></html>'''
            capture(f'short-{n}-thumbnail-golden-blue-v2',portrait,1080,1920)
    canonical=out/'thumbnail-golden-blue-v2.jpg'
    manifest={'style':STYLE,'creative':creative or {},'art_path':str(art_path),'art_sha256':digest(art_path),'outputs':files,
              'canonical_upload':{'path':str(canonical),'sha256':digest(canonical),'width':1280,'height':720},
              'preview_only':{'path':str(out/'thumbnail-mobile-preview-only.jpg'),'upload_allowed':False},
              'visual_review':'PENDING','published':False,'additional_music_credits':0}
    write(out/'golden-blue-thumbnail-manifest.json',manifest)
    return manifest
