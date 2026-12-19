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
    'id': 'SHLOKA_STORY_FIRST_V4_LARGE_HOOK',
    'creative_bible': thumbnail_bible.VERSION,
    'composition': 'one canonical deity hero; one lyric-grounded story moment; short Hindi hook in clean opposite lane',
    'palette': {'blue': '#043c79', 'cyan': '#23c9f5', 'gold': '#ffd65c'},
    'rules': ['Original deity artwork for each topic', 'Two to four Hindi title words',
              'Correct Nirmala UI shaping; no AI lettering',
              'No opaque hook card or divider stripe; preserve the artwork copy lane',
              'Portrait covers use one short hook opposite the deity; no full-width banner or title over the body',
              'No invented view counts, scripture claims or duration badges',
              'Inspect at 320x180 before upload; retain title safe space',
              'Shorts use portrait crop and a truthful curiosity hook, never PART labels',
              'Deity never performs self-worship; preserve iconography and anatomy',
              'Mobile preview is review-only; ECHO uploads only the canonical 1280x720 file'],
}

def hook_lines(title_lines, hook):
    """Keep an authored line break when it represents the same truthful hook."""
    if ' '.join(' '.join(title_lines).split()) == ' '.join(hook.split()):
        return list(title_lines)
    words=hook.split();middle=max(1,(len(words)+1)//2)
    return [' '.join(words[:middle]),' '.join(words[middle:])]


def render_thumbnails(config, art_path, out, title_lines, subtitle, hooks, creative=None, landscape_hook=None):
    if not 1 <= len(title_lines) <= 2 or any(len(s) > 16 for s in title_lines):
        raise ValueError('Keep title to one or two short lines for mobile readability')
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    art_path = Path(art_path)
    art = 'data:image/png;base64,' + base64.b64encode(art_path.read_bytes()).decode()
    title = '<br>'.join(escape(s) for s in title_lines)
    override=(creative or {}).get('composition_override')
    font_start=126 if override else 146
    headline_gap=int((creative or {}).get('headline_gap_px',0))
    subtitle_margin=int((creative or {}).get('subtitle_margin_px',8))
    if not 0<=subtitle_margin<=48:raise ValueError('Subtitle breathing room must remain 0–48px')
    if not 0<=headline_gap<=24:raise ValueError('Headline spacing must remain a gentle0–24px adjustment')
    # The landscape thumbnail sells the specific curiosity/consequence, while
    # the searchable title remains in YouTube metadata.  This mirrors the
    # YATRA/PLANEXIUM story-first contract and prevents a generic song title
    # from being mistaken for a high-CTR hook.
    landscape_hook = str(landscape_hook or (hooks[0] if hooks else 'दिव्य भक्ति')).strip()
    lines = hook_lines(title_lines, landscape_hook)
    hook_line_1 = escape(lines[0])
    hook_line_2 = escape(lines[1]) if len(lines)>1 else ''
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
    .copy{{position:absolute;left:690px;right:38px;top:160px;text-align:center}}
    .hook-card{{position:relative;padding:0;background:transparent}}
    .title{{font-size:{font_start}px;line-height:1.14;margin:0;letter-spacing:-2px;
      -webkit-text-stroke:5px #06142b;text-shadow:0 7px 0 #091126,0 13px 24px #000c}}
    .hook-a,.hook-b{{display:inline-block;white-space:nowrap}}
    .hook-a{{color:#fff}}.hook-b{{color:#ffd84f;margin-top:{headline_gap}px}}
    .sub{{display:inline-block;font:900 34px 'Nirmala UI';color:#06111f;margin-top:24px;
      padding:8px 17px;background:#ffd84f;border-radius:8px;box-shadow:0 5px 14px #0008;text-shadow:none}}
    .brand{{position:absolute;right:60px;top:43px}}
    </style><img class="art" src="{art}"><div class="shade"></div>
    <div class="brand">SHLOKA BY SHLOKA</div><div class="copy"><div class="hook-card"><div class="title">{hook_markup}</div></div>
    <div class="sub">{escape(subtitle)}</div></div>
    <script>
    // Each authored line stays one line; shrink only when a line or the block would overflow.
    const copy=document.querySelector('.copy'),title=document.querySelector('.title');
    let size={font_start};title.style.fontSize=size+'px';
    while(size>120&&(title.scrollWidth>copy.clientWidth||copy.getBoundingClientRect().bottom>650)){{
      size-=4;title.style.fontSize=size+'px';}}
    </script></html>'''
    if override:
        # Geometry is authored and freshness-reviewed; never force the legacy
        # right-hand sapphire lane over a fresh story composition.
        thumbnail_bible.generation_prompt({}, {'composition_override':override})
        x0,y0,x1,y1=override['copy_bounds']
        custom=f'''<style>.art{{object-fit:contain}}.shade{{display:none}}
        html,body{{background:#2b160e}}.copy{{left:{x0*1280}px;right:auto;top:{y0*720}px;width:{(x1-x0)*1280}px;text-align:left}}
        .title{{line-height:1.0;letter-spacing:-1px;-webkit-text-stroke:4px #27120b}}
        .sub{{font-size:28px;margin-top:{subtitle_margin}px;padding:5px 12px}}
        .brand{{left:30px;right:auto;top:auto;bottom:18px;font-size:17px}}</style>'''
        html=html.replace('</style><img', '</style>'+custom+'<img',1)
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
        page_errors=[]
        p.on('pageerror',lambda error:page_errors.append(str(error)))
        def capture(name, markup, w, h):
            page_errors.clear()
            p.set_viewport_size({'width':w,'height':h});p.set_content(markup);p.evaluate('document.fonts.ready')
            if page_errors:raise RuntimeError('Thumbnail typography script failed: '+page_errors[0])
            (out/(name+'.html')).write_text(markup,encoding='utf-8')
            target=out/(name+'.jpg');p.screenshot(path=str(target),type='jpeg',quality=100)
            files.append({'path':str(target),'sha256':digest(target),'width':w,'height':h})
        capture('thumbnail-golden-blue-v2',html,1280,720)
        landscape_metrics=p.locator('.copy').evaluate('''e=>({copy:{x:e.getBoundingClientRect().x,width:e.clientWidth,height:e.clientHeight},font_px:parseFloat(getComputedStyle(e.querySelector('.title')).fontSize),line_widths:[...e.querySelectorAll('.title span')].map(s=>s.getBoundingClientRect().width),title_width:e.querySelector('.title').scrollWidth,overflow:e.querySelector('.title').scrollWidth>e.clientWidth})''')
        if landscape_metrics['overflow'] or landscape_metrics['font_px']<120:raise RuntimeError('Large thumbnail hook needs shorter copy; do not silently shrink below 120px')
        # Browser-scaled preview verifies real Hindi glyphs at feed size.
        p.evaluate("document.body.style.transform='scale(.25)';document.body.style.transformOrigin='top left'")
        p.set_viewport_size({'width':320,'height':180})
        preview=out/'thumbnail-mobile-preview-only.jpg'
        p.screenshot(path=str(preview),type='jpeg',quality=100)
        safe_portrait=bool((creative or {}).get('portrait_face_safe_lower_copy'))
        portrait_art_css=('.art{position:absolute;left:0;top:0;width:1080px;height:1120px;background:url(ART) left top/auto 1120px no-repeat}'.replace('ART',art) if safe_portrait else '.art{position:absolute;inset:0;background:url(ART) left top/auto 1920px no-repeat}'.replace('ART',art))
        portrait_shade_css=('.shade{position:absolute;inset:0;background:linear-gradient(180deg,transparent 0%,transparent 52%,#03284e 60%,#03284e 100%)}' if safe_portrait else '.shade{position:absolute;inset:0;background:linear-gradient(90deg,transparent 42%,#03284e33 60%,#03284ecc 100%)}')
        portrait_copy_css=('.copy{position:absolute;left:60px;right:60px;top:1220px;text-align:center}' if safe_portrait else '.copy{position:absolute;left:560px;right:45px;top:830px;text-align:center}')
        for n,hook in enumerate(hooks,1):
            words=hook.split();split=max(1,(len(words)+1)//2)
            portrait_hook='<span style="color:white">'+escape(' '.join(words[:split]))+'</span>'
            if words[split:]:portrait_hook+='<br>'+escape(' '.join(words[split:]))
            portrait=f'''<html lang="hi"><meta charset="utf-8"><style>{common}
            html,body{{width:1080px;height:1920px}}
            {portrait_art_css}
            {portrait_shade_css}
            {portrait_copy_css}
            .title{{font-size:{146 if safe_portrait else 100}px;line-height:1.18;-webkit-text-stroke:4px #06142b}}
            .topic{{font:800 43px 'Nirmala UI';color:#fff0bd;line-height:1.4;margin-top:32px;text-shadow:0 3px 8px #001}}
            .brand{{position:absolute;right:45px;top:70px;font-size:23px;letter-spacing:1px}}
            </style><div class="art"></div><div class="shade"></div>
            <div class="brand">SHLOKA BY SHLOKA</div>
            <div class="copy"><div class="title">{portrait_hook}</div>
            <div class="topic">{escape(subtitle)}</div></div>
            <script>(()=>{{const t=document.querySelector('.title'),c=document.querySelector('.copy');
            let s={146 if safe_portrait else 100};while(s>64&&(t.scrollWidth>c.clientWidth||t.scrollHeight>500)){{s-=4;t.style.fontSize=s+'px';}}}})();</script></html>'''
            capture(f'short-{n}-thumbnail-golden-blue-v2',portrait,1080,1920)
    canonical=out/'thumbnail-golden-blue-v2.jpg'
    manifest={'style':STYLE,'creative':creative or {},'art_path':str(art_path),'art_sha256':digest(art_path),'outputs':files,
              'typography_source_sha256':digest(Path(__file__)),'landscape_text_metrics':landscape_metrics,
              'canonical_upload':{'path':str(canonical),'sha256':digest(canonical),'width':1280,'height':720},
              'preview_only':{'path':str(out/'thumbnail-mobile-preview-only.jpg'),'upload_allowed':False},
              'visual_review':'PENDING','published':False,'additional_music_credits':0}
    write(out/'golden-blue-thumbnail-manifest.json',manifest)
    return manifest
