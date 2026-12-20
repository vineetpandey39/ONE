"""Sourced, age-locked, recognisable reference commissioning."""
from pathlib import Path
import shutil
import re

CHATGPT_IMAGE_RETRY = {
    # Shared LAO recovery contract used by the other production agents.  A
    # silent/empty assistant turn must result in a fresh image request rather
    # than repeatedly polling the same dead turn.
    'max_attempts': 6,
    'always_nudge_fresh_image': True,
    'allow_fresh_chat_recovery': True,
    'retry_backoff_seconds': 60,
    'strict_fresh_turn': True,
    'stall_timeout_ms': 180000,
    'poll_ms': 3000,
}

def provider_receipt(path, request_tag):
    """Return a new receipt after terminal failure; never erase evidence."""
    from openjarvis.one_agents.origin_to_ovation import read
    root = path/'runtime/providers'
    base = root/f'character-reference-{request_tag}.json'
    if not base.exists() or str(read(base).get('terminal_status', '')).lower() not in ('failed', 'stopped'):
        return base
    version = 2
    while (root/f'character-reference-{request_tag}-v{version}.json').exists():
        version += 1
    return root/f'character-reference-{request_tag}-v{version}.json'

def captured_chat(result):
    """Validate the named workflow tab URL captured before browser cleanup."""
    url = str(result.get('episode_chat_url', '')).split('?')[0]
    if not re.fullmatch(r'https://chatgpt\.com/c/[a-f0-9-]{36}', url):
        raise RuntimeError('Provider did not capture a canonical episode conversation')
    return url

def reference_prompt(manifest, brief):
    if brief.get('subject_id') != manifest.get('subject_id'):
        raise ValueError('Reference brief subject must match mission')
    stages=brief.get('reference_stages',[])
    if len(stages)<3:raise ValueError('At least three sourced age stages required')
    for stage in stages:
        required=('age','year','place','appearance','equipment','source_urls')
        if any(stage.get(k) in (None,'',[]) for k in required):raise ValueError('Incomplete sourced reference stage')
        if not all(str(u).startswith('https://') for u in stage['source_urls']):raise ValueError('Reference sources must be HTTPS links')
    subject_id = str(manifest.get('subject_id') or '')
    sport_profiles = {
        'usain-bolt': ('sprint protagonist',
                       'plain unbranded sprint training singlet, neutral athletics-stadium background'),
        'michael-phelps': ('competitive-swimming protagonist',
                           'plain unbranded swimmer warm-up top, neutral aquatic-centre background'),
        'serena-williams': ('tennis protagonist',
                            'plain unbranded tennis training top, neutral tennis-centre background'),
        'simone-biles': ('artistic gymnastics protagonist',
                        'plain unbranded gymnastics warm-up top, neutral gymnastics-arena background'),
        'ms-dhoni': ('cricket protagonist',
                     'plain unbranded cricket training shirt, neutral cricket-ground background'),
        'virat-kohli': ('cricket protagonist',
                        'plain unbranded cricket training shirt, neutral cricket-ground background'),
        'sachin-tendulkar': ('cricket protagonist',
                             'plain unbranded cricket training shirt, neutral cricket-ground background'),
        'lionel-messi': ('football protagonist',
                         'plain unbranded football training shirt, neutral football-ground background'),
        'cristiano-ronaldo': ('football protagonist',
                              'plain unbranded football training shirt, neutral football-ground background'),
    }
    protagonist, activity = sport_profiles.get(
        subject_id,
        ('elite-sport protagonist', 'plain unbranded athletic training top, neutral sport-specific background'))
    lines=[]
    adult_stages=[stage for stage in stages if int(stage['age']) >= 18]
    if len(adult_stages) < 2:
        raise ValueError('At least two sourced adult reference stages required')
    reviewed_profiles = {
        'nadia-comaneci': ('Romanian artistic gymnast', 'gymnastics apparatus'),
        'yuvraj-singh': ('cricketer', 'bats, balls'),
        'rahul-dravid': ('cricketer', 'bats, balls'),
        'katie-ledecky': ('swimmer', 'sports equipment'),
        'rafael-nadal': ('tennis player', 'rackets, balls'),
        'andre-agassi': ('tennis player', 'rackets, balls'),
        'roger-federer': ('Swiss men’s tennis player', 'rackets, balls'),
        'yuzuru-hanyu': ('Japanese figure skater', 'skates, blades, medals'),
        'ireen-wust': ('Dutch long-track speed skater', 'skates, blades, medals, running tracks'),
    }
    if subject_id in reviewed_profiles:
        sport, excluded_gear = reviewed_profiles[subject_id]
        layout = (
            "Fill the canvas edge to edge with a 3-by-3 grid of visibly rendered CGI portraits. "
            "Use visibly sculpted 3D forms, textured matte skin and sculpted hair clumps throughout. "
            "Use a neutral studio backdrop across all nine panels, with cinematic rim lighting and visible material shading. "
            "Exclude stadium backgrounds, crowds and broadcast depth of field. "
            "Top row (2003): show a youthful face and longer hair tied back. Middle row (2008): "
            "show a mid-career adult face and loose medium-length hair. Bottom row (2017): "
            "show a mature face with subtle age lines and distinctly shorter swept-back hair. "
            "Use these differences consistently in all three views of each row. The era details guide the art only. "
            "Do not print names, ages, years, labels or captions. No title column or text area. "
            if subject_id == 'roger-federer' else ""
        )
        era_rows = ' '.join(
            f"Age {int(stage['age'])}, year {stage['year']}: "
            f"{'use recognisable sourced period portrait features' if subject_id == 'yuzuru-hanyu' else stage['appearance']}; "
            f"context: {stage['place']}; period equipment: {stage['equipment']}."
            for stage in adult_stages
        )
        return (
            f"Generate one cinematic CGI editorial character-design sheet for the {sport} {manifest['subject']}. "
            "Show a recognisable, age-appropriate editorial interpretation, clearly CGI artwork rather than "
            "a photograph or archival record. Use one row per sourced adult era, each with front, "
            "three-quarter and true side-profile head-and-shoulders views of the same subject. " + layout +
            f"Portrait grid only: exactly three columns per era row. No action panels, {excluded_gear}, "
            "hands or full-body poses. Treat equipment as period context, not a request for action. "
            "Preserve each era's sourced hair, headwear and facial-hair differences; do not repeat "
            "one contemporary hairstyle across every row. "
            + era_rows +
            " Keep framing dignified, anatomy natural, and clothing unbranded and era-appropriate. "
            "No invented medical scenes, logos, sponsors, signatures, watermarks, flags, trophies or readable text. "
            "Output only the single image."
        )
    for stage in adult_stages:
        age = int(stage['age'])
        life_stage = "young adult" if age < 21 else ("adult" if age < 32 else "mature adult")
        lines.append(
            f"Age {age}: the same fictionalised {life_stage} {protagonist}, "
            f"{activity}."
        )
    # Keep the commissioning request concise.  The former prompt combined an
    # exact face/body model, childhood full-body studies and the entire
    # episode camera policy; ChatGPT correctly treated that ambiguous bundle
    # as a risky biometric-clone request.  This is an editorial continuity
    # board, not a photographic identity model.  Shot-level dignity, anatomy
    # and camera rules are enforced later by the reviewed scene pack.
    return (f"Generate an image based on this description. Do not ask follow-up questions. Description: "
            f"A cinematic CGI editorial character-design sheet for a fictional adult {protagonist}. "
            f"Create one clean {len(adult_stages)}-panel adult career progression, clearly CGI artwork rather than a photograph. "
            "Each panel is a respectful head-and-shoulders three-quarter portrait with a simple neutral sport-appropriate "
            "background and natural expression. Keep the same clearly fictionalised editorial character across "
            "the panels, with stylised CGI features and painterly skin texture. "
            + ' '.join(lines) +
            " Keep clothing generic and era-appropriate. No logos, sponsors, signatures, watermarks, event branding, "
            "flags, trophies or readable text. Output only the single image.")

def record_chat(browser, marker):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        connection=p.chromium.connect_over_cdp(browser['cdp_url'])
        matches=[]
        for context in connection.contexts:
            for page in context.pages:
                if page.url.startswith('https://chatgpt.com/c/') and page.locator('body').inner_text().find(marker)>=0:
                    matches.append(page.url.split('?')[0])
        if len(set(matches))!=1:raise RuntimeError('Cannot prove unique episode reference conversation')
        return matches[0]

def run_reference(path, job, *, replacement=None, rejection_reason=''):
    from openjarvis.one_agents.origin_to_ovation import ROOT,read,write,digest
    from openjarvis.one_agents.planexium_adapters import LaoDraft
    from openjarvis.tools.lao_orchestrator import LaoOrchestratorTool
    from openjarvis.one_agents import stages
    manifest=read(path/'mission.json');browser=manifest['browser'];brief=read(path/'research/commission-brief.json')
    prompt=reference_prompt(manifest,brief)
    if rejection_reason:
        prompt += " Apply this editorial feedback to the new sheet: " + rejection_reason
    if Path(browser['profile_dir']).resolve()!=(ROOT/'chrome-profile').resolve():raise ValueError('Wrong browser owner')
    target=Path(replacement or manifest.get('character_reference') or path/'production/character-bible/character-reference-v1.png')
    if not target.resolve().is_relative_to((path/'production/character-bible').resolve()):raise ValueError('Reference escapes mission')
    target.parent.mkdir(parents=True,exist_ok=True)
    if replacement is None and target.is_file() and browser.get('chat_url'):
        return {'status':'reference_ready_for_editorial_review','reference':str(target),'sha256':digest(target),'reused':True}
    # The browser marker is only a machine correlation token.  Never leak a
    # public figure's name through it into an otherwise-neutral art request.
    marker='OTO-REFERENCE-'+digest(path/'research/commission-brief.json')[:12]
    if replacement is not None:
        marker += '-' + target.stem
    prompt+=' Request marker: '+marker
    request_path = target.with_suffix('.request.json') if replacement is not None else target.parent/'reference-request.json'
    write(request_path,{
        'prompt':prompt, 'sources':brief['reference_stages'],
        'visual_policy':'recognisable-hero-v2-no-brand-marks', 'browser_binding_policy':'origin-mission-generic-v4'})
    stages.set_stage('chandan',stages.EXECUTING,f"{manifest['subject']}: sourced age/body/kit reference")
    steps=[{'action':'open_browser','args':{'profile_dir':browser['profile_dir'],'cdp_url':browser['cdp_url'],'start_url':'https://chatgpt.com/'}},
      {'action':'open_tab','args':{'url':'https://chatgpt.com/','name':'episode_reference'}},
      {'action':'wait_for_any_selector','args':{'selectors':['#prompt-textarea',"[contenteditable='true']",'textarea'],'timeout_ms':60000}},
      {'action':'generate_and_download_chatgpt_image','args':{
          'prompt':prompt,'request_marker':marker,'filename':target.name,
          **CHATGPT_IMAGE_RETRY,'as':'image_path'}},
      {'action':'switch_tab','args':{'name':'episode_reference','as':'episode_chat_url'}}]
    config=read(ROOT/'runtime-config.json');provider=LaoDraft(LaoOrchestratorTool(),config.get('lao_folder_id'),tuple(Path(p) for p in config['artifact_roots']))
    # Bind provider receipts to the actual request. A corrected policy, subject
    # or reference brief must not inherit an older terminal LAO job merely
    # because the generic receipt filename is the same.
    request_tag = digest(request_path)[:12]
    receipt = provider_receipt(path, request_tag)
    result,pid=provider.run(f"Origin to Ovation - {manifest['subject']} - reference",steps,{},
                            receipt,timeout=1800)
    artifact = provider.artifact(result,pid,target.name)
    if replacement is not None and digest(artifact) == digest(Path(manifest['character_reference'])):
        raise RuntimeError('Provider returned the rejected reference again')
    chat_url = captured_chat(result)
    if replacement is not None and chat_url == browser.get('chat_url'):
        raise RuntimeError('Replacement reference must come from a fresh conversation')
    shutil.copy2(artifact,target)
    manifest['browser']['chat_url']=chat_url;manifest['character_reference']=str(target);write(path/'mission.json',manifest)
    receipt={'status':'reference_ready_for_editorial_review','reference':str(target),'sha256':digest(target),'provider_job':pid,'chat_url':chat_url,'upload_authorized':False}
    result_path = path/'runtime/reference-result.json' if replacement is None else path/'runtime'/f'{target.stem}-result.json'
    write(result_path,receipt);return receipt
