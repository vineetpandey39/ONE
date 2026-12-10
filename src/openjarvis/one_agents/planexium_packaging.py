"""Episode-specific packaging, separate from unvalidated audience predictions."""
import re

from openjarvis.one_agents import planexium_thumbnail_bible


_THUMBNAIL_FILLER = {
    'A', 'AN', 'THE', 'AND', 'OR', 'BUT', 'HOW', 'WHY', 'WHAT', 'WHERE',
    'WHEN', 'WHO', 'DOES', 'DO', 'IS', 'ARE', 'THIS', 'THAT', 'IN', 'ON',
    'OF', 'TO', 'FOR', 'WITH',
}

_GENERIC_PROMISE_WORDS = {
    'a', 'an', 'and', 'are', 'does', 'for', 'from', 'here', 'how', 'in', 'is',
    'it', 'of', 'on', 'the', 'this', 'to', 'up', 'what', 'why', 'with',
}


def _promise_words(text):
    return {word for word in re.findall(r'[a-z0-9]+', str(text).casefold())
            if word not in _GENERIC_PROMISE_WORDS}


def _compact_thumbnail_hook(text):
    """Reduce a model-authored hook to the validator's three-word contract.

    Editorial generation is probabilistic, so a harmless fourth connective
    must not abort an otherwise valid production.  Only display filler is
    removed; the remaining words retain their original order and wording.
    """
    words = str(text or '').upper().split()
    if len(words) <= 3:
        return str(text or '')
    content = [word for word in words if re.sub(r'[^A-Z0-9]', '', word) not in _THUMBNAIL_FILLER]
    compact = content[:3]
    return ' '.join(compact) if compact else ' '.join(words[:3])


def _hook_key(text):
    """Duplicate-hook identity, ignoring case and trailing punctuation."""
    return str(text).casefold().strip('?!. ')


def _grounded_number_hook(concept, title, science):
    """Prefer the episode's own number + consequence over a pseudo-question."""
    # 'composition' is pure layout instruction ("Left 30 percent contains...")
    # and never an episode fact; scanning it here produces hooks built from
    # layout percentages instead of the episode's own numbers.
    evidence = ' '.join(str(value or '') for value in (
        title, concept.get('left_usp'), concept.get('visual_direction'),
        science.get('video_title'),
    ))
    numbers = re.findall(r'(?<![A-Za-z])\d+(?:\.\d+)?', evidence)
    found = {word.casefold() for word in re.findall(
        r'\b(hidden|missing|found|lost|gone|first|last|closest|farthest|oldest|largest|biggest|fastest)\b',
        evidence, re.IGNORECASE,
    )}
    priority = ('hidden', 'missing', 'lost', 'gone', 'closest', 'farthest',
                'oldest', 'largest', 'biggest', 'fastest', 'first', 'last', 'found')
    consequence = next((word for word in priority if word in found), '')
    if numbers and consequence:
        return f'{numbers[0]} {consequence.upper()}'
    return ''


def repair_thumbnail_hooks(value, science):
    """Repair generic or title-repeating hooks with literal episode words.

    The editorial model is asked to author complementary title/thumbnail
    promises, but an otherwise grounded response can still repeat a short
    title phrase verbatim.  Keep the blocking validator and deterministically
    replace only that display hook from the concept/focus evidence already in
    the sealed science plan.
    """
    if not isinstance(value, dict):
        return value
    titles = value.get('titles') or []
    scene = value.get('focus_scene')
    focus = science['scenes'][scene-1].get('screen_text', '') if type(scene) is int and 1 <= scene <= len(science['scenes']) else ''
    episode = set(re.findall(r'[a-z0-9]+', ' '.join([science.get('video_title',''), *titles, focus]).casefold()))
    generic = {'the','and','why','how','where','what','times','every','one','does','this','new','two','up',
               'its','it','his','her','our','was','were','did','has','had','saw','go','at','back','on','in',
               'to','of','is','are','a','an','for','with','from'}
    eligible = episode - generic
    used_hooks = set()
    for index, concept in enumerate(value.get('concepts') or []):
        original = str(concept.get('text') or '')
        compact = _compact_thumbnail_hook(original)
        if compact != original:
            concept['text'] = compact
            concept['text_repair'] = {'from': original, 'to': compact,
                                      'policy': 'remove display filler and keep at most three literal words'}
        else:
            concept['text'] = original
        evidence = ' '.join(str(concept.get(field) or '') for field in
                            ('visual_direction','left_usp','name','composition'))
        current = str(concept.get('text') or '')
        hook = _promise_words(current)
        title = titles[index] if index < len(titles) else ''
        title_promise = _promise_words(title)
        names_episode = bool(hook & eligible)
        repeats_title = bool(hook) and hook <= title_promise
        if names_episode and not repeats_title and _hook_key(current) not in used_hooks:
            used_hooks.add(_hook_key(current))
            continue
        chosen = []
        # Prefer this concept's own authored visual contract, then the sealed
        # focus scene and episode title.  Other title candidates are last-resort
        # factual vocabulary; no new claim is synthesized here.
        sources = [evidence, focus, science.get('video_title', ''), *titles]
        for word in re.findall(r'[A-Za-z0-9]+', ' '.join(sources)):
            lowered = word.casefold()
            if (len(lowered) >= 3 and lowered in eligible and lowered not in title_promise
                    and lowered not in {w.casefold() for w in chosen}):
                chosen.append(word.upper())
            if len(chosen) == 2:
                break
        if not chosen:
            continue
        repaired = ' '.join(chosen)
        if _hook_key(repaired) in used_hooks:
            alternate = next((word.upper() for word in re.findall(r'[A-Za-z0-9]+', ' '.join(sources))
                              if len(word) >= 3 and word.casefold() in eligible
                              and word.casefold() not in title_promise
                              and word.casefold() not in {w.casefold() for w in chosen}), None)
            if alternate:
                repaired = alternate
        concept['text'] = repaired
        concept['text_repair'] = {'from': original, 'to': repaired,
                                  'policy': ('literal complementary episode term from concept/focus evidence'
                                             if repeats_title else 'literal episode term from this concept brief')}
        used_hooks.add(_hook_key(repaired))
    for concept in value.get('concepts') or []:
        current = str(concept.get('text') or '')
        if planexium_thumbnail_bible.usable_hook(current):
            continue
        index = (value.get('concepts') or []).index(concept)
        title = titles[index] if index < len(titles) else science.get('video_title', '')
        grounded = _grounded_number_hook(concept, title, science)
        punched = grounded or planexium_thumbnail_bible.add_story_punch(current)
        if current and punched != current:
            concept['text'] = punched
            prior = concept.get('text_repair') or {}
            policy = ('grounded number plus episode consequence'
                      if grounded else 'caption-like hook converted to a curiosity question')
            concept['text_repair'] = {'from': prior.get('from', current), 'to': punched,
                                      'policy': (prior['policy'] + '; ' + policy) if prior.get('policy') else policy}
    return value


def readable_thumbnail_hook(text):
    """Apply narrow, meaning-preserving display abbreviations before generation."""
    replacements = {"MINUTES": "MINS", "MINUTE": "MIN", "WHERE'S": "WHERE"}
    words = [replacements.get(word, word) for word in str(text).upper().split()]
    # Keep hooks phone-readable without banning normal topic words such as
    # SUNRISES, ASTRONAUT or JUPITER. The previous six-character ceiling made
    # valid episode-specific hooks fail after a successful 20-minute render.
    # Twelve characters still fits a two/three-word 16:9 hook and admits
    # episode-defining science terms such as METALLICITY and CONDITIONS?.
    # Reject truly long prose tokens rather than blocking factual vocabulary.
    if not 1 <= len(words) <= 3 or any(len(word) > 12 for word in words):
        raise ValueError('Thumbnail hook needs one to three short readable words')
    return ' '.join(words)


def check_thumbnail_diversity(paths):
    """Catch duplicated or nearly identical layouts, including color-only changes."""
    from PIL import Image, ImageOps
    fingerprints = []
    for path in paths:
        with Image.open(path) as image:
            pixels = list(ImageOps.grayscale(image).resize((33, 32)).tobytes())
        bits = [pixels[y*33+x] > pixels[y*33+x+1] for y in range(32) for x in range(32)]
        if any(sum(a != b for a, b in zip(bits, previous)) <= 30 for previous in fingerprints):
            raise ValueError('Thumbnail images have near-identical layouts; revise the visual concepts')
        fingerprints.append(bits)
    return {'candidates': len(paths), 'near_duplicate_layouts': 0, 'method': 'grayscale difference hash; not semantic or CTR validation'}


def validate_packaging(value, science):
    if not isinstance(value, dict):
        raise ValueError('Episode packaging strategy is required')
    claims = {c['id'] for c in science['claims']}
    if not value.get('claim_ids') or not set(value['claim_ids']).issubset(claims):
        raise ValueError('Packaging hook must reference supported science claims')
    scene = value.get('focus_scene')
    if type(scene) is not int or not 1 <= scene <= len(science['scenes']):
        raise ValueError('Packaging must identify its strongest episode visual')
    if not str(value.get('viewer_question', '')).strip():
        raise ValueError('Packaging needs a concrete viewer question')
    if not str(value.get('description_opening','')).strip():
        raise ValueError('Packaging needs an episode-specific description opening')
    titles = value.get('titles', [])
    concepts = value.get('concepts', [])
    if len(titles) != 3 or any(not isinstance(t, str) or not 15 <= len(t.strip()) <= 100 for t in titles):
        raise ValueError('Provide three concise episode-specific title candidates')
    if len(set(t.casefold().strip() for t in titles)) != 3:
        raise ValueError('Title candidates must differ')
    if len(concepts) != 3:
        raise ValueError('Provide three distinct thumbnail concepts')
    archetypes = [str(concept.get('archetype') or '').strip() for concept in concepts]
    required_archetypes = {'phenomenon_closeup', 'human_consequence', 'scale_relationship'}
    if any(archetypes) and set(archetypes) != required_archetypes:
        raise ValueError('Thumbnail concepts require the three PLANEXIUM visual archetypes')
    episode_words = set()
    for text in [science.get('video_title', ''), *titles,
                 science['scenes'][scene-1].get('screen_text', '')]:
        episode_words.update(re.findall(r'[a-z0-9]+', text.casefold()))
    aliases = {'mins': 'minutes', 'min': 'minute'}
    episode_words = {aliases.get(word, word) for word in episode_words}
    generic = {'the','and','why','how','where','what','times','every','one','does','this'}
    for index, concept in enumerate(concepts):
        concept['text'] = readable_thumbnail_hook(concept.get('text', ''))
        if not planexium_thumbnail_bible.usable_hook(concept['text']):
            raise ValueError('Thumbnail hook must add a specific question, scale or consequence')
        hook_words = {aliases.get(word, word) for word in re.findall(r'[a-z0-9]+', concept['text'].casefold())
                      if not word.isdigit()} - generic
        if not hook_words or not hook_words & (episode_words - generic):
            raise ValueError('Thumbnail hook must name a specific promise from this episode')
        for field in ['name', 'visual_direction', 'composition', 'left_usp']:
            if not isinstance(concept.get(field), str) or not concept[field].strip():
                raise ValueError('Thumbnail concepts need a subject, composition and visual direction')
        visual_contract = ' '.join(str(concept.get(field) or '') for field in
                                   ('left_usp', 'composition', 'visual_direction')).casefold()
        if not planexium_thumbnail_bible.usable_story_visual(visual_contract):
            raise ValueError('Thumbnail concept must depict one episode-specific story moment')
        if re.search(r'\b(collage|contact sheet|grid of|mosaic|many tiny|small tiles)\b', visual_contract):
            raise ValueError('Thumbnail needs one phone-readable visual sentence, not an evidence grid or collage')
        # ARES later requires title and thumbnail to share the same concrete
        # promise. Reject only a verbatim headline duplicate here; rejecting
        # all shared promise words forced the model into awkward synonyms and
        # pseudo-questions merely to pass two contradictory gates.
        hook_line = re.sub(r'[^a-z0-9]+', ' ', concept['text'].casefold()).strip()
        title_line = re.sub(r'[^a-z0-9]+', ' ', titles[index].casefold()).strip()
        if hook_line and hook_line == title_line:
            raise ValueError('Thumbnail hook must not duplicate the full title')
    for field in ['name', 'composition', 'visual_direction', 'text']:
        if len({c[field].casefold().strip() for c in concepts}) != 3:
            raise ValueError('Color/style-only thumbnail variants are insufficient')
    return value


def apply_packaging(package, strategy, science):
    # Cached editorial plans may predate a compositor-safe repair. Apply the
    # same grounded normalization at packaging time so a thumbnail-only fix
    # never mutates the render checkpoint or invalidates a verified master.
    strategy = repair_thumbnail_hooks(strategy, science)
    strategy = validate_packaging(strategy, science)
    package['recommended_title'] = strategy['titles'][0]
    package['title_variants'] = strategy['titles']
    description=package.get('description','')
    chapters=description.find('CHAPTERS')
    package['description']=strategy['description_opening'].strip()+'\n\n'+(description[chapters:] if chapters>=0 else description)
    base = package['thumbnail']['variants'][0]
    package['thumbnail']['variants'] = [{**base, **c} for c in strategy['concepts']]
    package['thumbnail_strategy'] = {
        **strategy, 'mode': 'episode_specific_concepts',
        'creative_system': 'planexium_story_first_v4',
        'creative_bible': planexium_thumbnail_bible.VERSION,
        'channel_family': {
            'system': 'planexium_story_palette_family_v2',
            'constant_elements': ['dark navy/black low-detail headline lane',
                                  'large readable sans-serif hook',
                                  'one dominant factual science visual', 'one story action or relationship'],
            'variable_elements': ['hero subject', 'left or right hero placement', 'episode-specific semantic highlight',
                                  'phenomenon-led gold, magenta, red, green, neutral or cyan palette'],
            'forbidden': ['random typography system', 'boxed label treatment', 'unrelated accent palette',
                          'catalog-number-only hook', 'generic cosmic wallpaper', 'automatic blue/cyan palette'],
        },
        'visual_archetypes': ['phenomenon_closeup', 'human_consequence', 'scale_relationship'],
        'mobile_rules': {'hero_frame_share':[0.45,0.65], 'left_hook_lane':[0.0,0.40],
                         'phone_size_test':'recognizable at 10 percent size',
                         'forbidden':['generic space wallpaper','sterile minimalism','collage','tiny explanatory details']},
        'selection': 'editorial first choice, provisional until audience testing',
        'internal_score_role': 'design_readiness_only',
        'audience_winner': None,
        'measurement_plan': {
            'preferred': 'YouTube native concurrent title/thumbnail test when available',
            'success_metric': 'watch time with CTR and retention context',
            'required_context': ['impressions', 'traffic_sources', 'first_30_seconds_retention', 'average_view_duration'],
            'small_sample_policy': 'No verdict or causal claim from sparse impressions; no guaranteed CTR target',
            'manual_rotation': 'Do not treat sequential title/thumbnail changes as a controlled experiment',
        },
    }
    return package
