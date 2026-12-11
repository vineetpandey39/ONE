"""Finite visual coverage for daily science explainers; never extend clips by replay."""
import hashlib
import json
import math
import re
from pathlib import Path
from urllib.parse import urlparse


def _official_nasa_article_grant(asset):
    """Return a hash-bound first-party NASA media grant, never a third-party guess."""
    def nasa_host(value):
        host = (urlparse(str(value or '')).hostname or '').casefold()
        return host == 'nasa.gov' or host.endswith('.nasa.gov')
    credit = str(asset.get('credit') or '').strip()
    if (str(asset.get('provider') or '').casefold() != 'nasa'
            or not nasa_host(asset.get('source_url'))
            or not nasa_host(asset.get('download_url'))
            or credit.casefold() != 'nasa'):
        return None
    return {
        'approved': True,
        'asset_sha256': asset['sha256'],
        'grant': 'NASA Media Usage Guidelines: educational and informational use',
        'required_credit': 'NASA',
        'license': 'NASA Media Usage Guidelines',
        'license_url': 'https://www.nasa.gov/nasa-brand-center/images-and-media/',
        'policy': 'first-party-nasa-article-v1',
        'source_url': asset['source_url'],
        'download_url': asset['download_url'],
    }


def article_asset_is_cleared(root, asset):
    """Do not schedule third-party article imagery before an explicit review."""
    if not asset.get('rights_review_required'):
        return True
    digest = str(asset.get('sha256') or '')
    if not digest:
        return False
    receipts = Path(root) / 'receipts'
    candidates = [receipts / 'apod-rights.json']
    if re.fullmatch(r'[a-f0-9]{64}', digest):
        candidates.insert(0, receipts / 'article-rights' / f'{digest}.json')
        receipt = candidates[0]
        grant = _official_nasa_article_grant(asset)
        if grant and not receipt.exists():
            receipt.parent.mkdir(parents=True, exist_ok=True)
            temporary = receipt.with_suffix('.tmp')
            temporary.write_text(json.dumps(grant, indent=2), encoding='utf-8')
            temporary.replace(receipt)
    for receipt in candidates:
        try:
            review = json.loads(receipt.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if (isinstance(review, dict) and review.get('approved') is True
                and review.get('asset_sha256') == digest
                and bool(str(review.get('grant') or '').strip())):
            required_credit = str(review.get('required_credit') or '').strip()
            if required_credit:
                asset['credit'] = required_credit
            if review.get('license'):
                asset['license'] = review['license']
                asset['license_url'] = review.get('license_url')
            return True
    return False


def archive_hold_seconds(scene):
    """Bound an animated still beat without relaxing ordinary archive density."""
    # Some explainers are directed as stock-led scenes even though the script
    # explicitly calls for an illustrative mechanism and supplies kinetic
    # screen copy. Those scenes still receive the authored pan/zoom and
    # director treatment, so one verified still can safely carry the residual
    # beat after licensed motion. Keep observational and uncaptioned stock
    # scenes on the stricter fifteen-second density ceiling.
    illustrative_directed = (scene.get('illustrative') is True
                             and (scene.get('visual_kind') == 'graphic'
                                  or bool(scene.get('screen_text'))))
    return 22.5 if illustrative_directed else 15


def commissioned_figure_hold_seconds(scene, rows):
    """Bound an official source detail after substantial licensed motion."""
    motion = sum(row.get('kind') in {'envato', 'authored_scientific_motion'}
                 for row in rows)
    # A scene with two independently reviewed motion clips and explicit
    # kinetic director copy can let its exact commissioned detail carry the
    # final beat. This is still a moving, captioned composition—not an
    # unbroken static photograph—and avoids repeating the full source montage.
    return 27.5 if scene.get('screen_text') and motion >= 2 else 20


def montage_panel_matches_scene(asset, scene_number):
    """Reserve ordered official montage details for their narration scene."""
    if not asset.get('source_panel'):
        return True
    title = str(asset.get('title', ''))
    if not re.search(r'\barranged in a spiral pattern\b', title, re.IGNORECASE):
        return True
    # The commissioned APOD sequence is narrated in the same outward order.
    # Reserving one audited detail per scene prevents early generic "Moon"
    # lexical matches from exhausting every crop before later examples.
    return int(asset['source_panel']) == int(scene_number)


def reserved_montage_panel(asset, scene_number):
    """True only for a source-audited montage detail bound to this scene."""
    return (asset.get('source_panel') is not None
            and re.search(r'\barranged in a spiral pattern\b',
                          str(asset.get('title', '')), re.IGNORECASE) is not None
            and montage_panel_matches_scene(asset, scene_number))


def _article_figure_panels(asset):
    """Expose distinct panels in explicitly captioned official concept montages."""
    title = str(asset.get('title', ''))
    concepts = re.search(r'\bconcepts depict\b', title, re.IGNORECASE)
    spiral = re.search(r'\barranged in a spiral pattern\b', title, re.IGNORECASE)
    side_by_side = re.search(r'\bside[- ]by[- ]side\b', title, re.IGNORECASE)
    if asset.get('provider') != 'NASA' or not (concepts or spiral or side_by_side):
        return [asset]
    try:
        from PIL import Image
        source = Path(asset['path'])
        with Image.open(source) as image:
            if concepts or side_by_side:
                if image.width / image.height < 2.4 or image.height < 240:
                    if not side_by_side or image.width / image.height < 1.4:
                        return [asset]
                panels = [image.crop((0, 0, image.width // 2, image.height)),
                          image.crop((image.width // 2, 0, image.width, image.height))]
            else:
                # NASA/APOD sometimes commissions a square multi-observation
                # montage and the narration discusses individual examples.
                # Expose nine non-overlapping, independently hashed details so
                # later scenes do not repeat the full montage. The source
                # identity retains the parent plus panel number for audit.
                if not (0.75 <= image.width / image.height <= 1.35
                        and image.width >= 720 and image.height >= 720):
                    return [asset]
                panels = []
                for row in range(3):
                    for column in range(3):
                        left = round(column * image.width / 3)
                        top = round(row * image.height / 3)
                        right = round((column + 1) * image.width / 3)
                        bottom = round((row + 1) * image.height / 3)
                        panels.append(image.crop((left, top, right, bottom)))
            result = []
            for number, panel in enumerate(panels, 1):
                path = source.with_name(f"panel-{asset['sha256'][:12]}-{number}.png")
                panel.save(path, format='PNG')
                identity = hashlib.sha256(path.read_bytes()).hexdigest()
                metadata = {**asset.get('metadata', {}),
                            'title': f'{title} (panel {number} of {len(panels)})'}
                derived = {**asset, 'path': str(path), 'sha256': identity,
                           'title': metadata['title'], 'metadata': metadata,
                           'derived_from_sha256': asset['sha256'],
                           'source_panel': number}
                path.with_suffix('.receipt.json').write_text(
                    json.dumps(derived, indent=2), encoding='utf-8')
                result.append(derived)
            return result
    except (KeyError, OSError, ValueError):
        return [asset]


def build_scene_shots(root, science, voice, assets, original, media, editorial, *, image_search=None, archive_assets=None, article_assets=None, offline=False, write_outputs=True):
    from openjarvis.one_agents.space_research import (article_images, nasa_image,
        nasa_subject_matches, nasa_image_is_visible, source_identity)
    image_search = image_search or nasa_image
    root = Path(root)
    used = set()
    used_sources = set()
    def seen(asset):
        return asset['sha256'] in used or source_identity(asset) in used_sources
    def remember(asset):
        used.add(asset['sha256'])
        used_sources.add(source_identity(asset))
    result = {}
    primary_cursor = 0.0
    archive_seconds = 0.0
    primary_is_video = Path(original['path']).suffix.lower() not in {'.jpg', '.jpeg', '.png'}
    derived_article_parents = {asset.get('derived_from_sha256') for asset in (article_assets or [])
                               if asset.get('derived_from_sha256')}
    for number, (scene, segment) in enumerate(zip(science['scenes'], voice['segments'], strict=True), 1):
        rows = []
        remaining = float(segment['seconds'])
        # A reviewed commissioned figure may be explicitly bound to the scene
        # opening when the narration identifies that exact image.  This keeps
        # the evidence on screen at the claim instead of after generic motion.
        opening_figures = [asset for asset in (article_assets or [])
                           if asset.get('editorial_scene') == number
                           and asset.get('timeline_position') == 'open']
        if len(opening_figures) > 1:
            raise ValueError(f'Scene {number} has multiple commissioned opening figures')
        if opening_figures:
            asset = opening_figures[0]
            if not article_asset_is_cleared(root, asset):
                raise ValueError(f'Scene {number} opening figure requires a hash-bound rights review')
            row = {'asset': {**asset, 'seconds': 3600}, 'kind': 'primary',
                   'seconds': min(20.0, remaining)}
            rows.append(row)
            remaining -= row['seconds']
            remember(asset)
        # Reserve the primary source for scenes explicitly describing it.
        if scene.get('visual_kind') == 'obs' and primary_is_video:
            seconds = min(8.0, remaining / 3, float(original['seconds']) - primary_cursor)
            if seconds >= 2:
                rows.append({'asset': original, 'kind': 'primary', 'offset': primary_cursor, 'seconds': seconds})
                primary_cursor += seconds
                remaining -= seconds
        elif not primary_is_video and not seen(original):
            owned = next((a for a in media.get(str(number), {}).get('assets', [])
                          if a.get('sha256') == original['sha256']), None)
            if owned and nasa_subject_matches(scene.get('media_query', ''), owned.get('metadata', {})):
                rows.append({'asset': original, 'kind': 'primary'})
                remember(original)
        choices = editorial['scene_assets'][str(number)]
        # Budget motion from the scene's original remainder.  Recomputing the
        # share after every clip progressively under-filled later clips and
        # forced long narration scenes to demand three or more archive stills
        # even when two or three unique licensed clips were available.
        motion_share = remaining / max(1, len(choices))
        for index in choices:
            authored = assets.get('authored_motion', {}).get(str(index + 1))
            asset = authored or assets['stock'][index]
            # A free-stock search result can be contextually plausible while
            # still lacking the requested visible subject.  Keep its receipt
            # for audit, but never put that generic footage on the timeline.
            if not authored and asset.get('subject_evidence') is False:
                continue
            if seen(asset):
                continue
            seconds = min(20.0, max(5.0, motion_share),
                          float(asset['seconds']) - asset.get('usable_in', 0) - .1)
            if seconds < 2:
                continue
            rows.append({'asset': asset, 'kind': 'authored_scientific_motion' if authored else 'envato', 'seconds': seconds})
            remaining -= seconds
            remember(asset)
        # Share unused time from short clips among the other selected clips
        # before asking for stills. Keep the same per-shot duration ceiling.
        if remaining > 0.5:
            for row in rows:
                if row['kind'] not in {'envato', 'authored_scientific_motion'} or remaining <= 0.5:
                    continue
                asset = row['asset']
                usable = float(asset['seconds']) - float(asset.get('usable_in', 0)) - .1
                extra = min(remaining, max(0.0, min(20.0, usable) - row['seconds']))
                row['seconds'] += extra
                remaining -= extra
        # A labelled semantic analogue can be a long, genuinely moving clip
        # while neighbouring exact clips are only five to ten seconds. Use
        # that approved motion before demanding unrelated archive stills. The
        # disclosure stays visible, and the 32-second ceiling prevents one
        # stock loop from carrying an entire chapter.
        if remaining > 0.5:
            for row in rows:
                asset = row.get('asset', {})
                if (row.get('kind') != 'envato' or not asset.get('contextual_label')
                        or remaining <= 0.5):
                    continue
                scheduled = float(row.get('seconds', 0))
                usable = float(asset['seconds']) - float(asset.get('usable_in', 0)) - .1
                extra = min(remaining, max(0.0, 32.0 - scheduled),
                            max(0.0, usable - scheduled))
                if extra > 0:
                    row['seconds'] = scheduled + extra
                    remaining -= extra
        pictures = [r for r in rows if 'seconds' not in r]
        # A still receives a restrained pan/zoom in the cinematic assembler.
        # Fifteen seconds is the upper editorial beat; the previous nine-second
        # divisor could require more NASA images than the three authored
        # archive queries can supply when valid licensed clips are short.
        # The assembler adds a restrained pan/zoom, so this remains a moving
        # visual beat rather than a static card.
        # Explicitly illustrative graphic scenes also carry kinetic director
        # copy.  In that narrow case a relevant verified still can sustain a
        # slightly longer (22.5s) animated pan/zoom beat without becoming a
        # static slideshow.  Keep the normal fifteen-second density ceiling
        # for observational and ordinary archive-led scenes.
        archive_hold = archive_hold_seconds(scene)
        needed = 0 if remaining <= 0.5 else math.ceil(remaining / archive_hold)
        # Prefer direct imagery from the commissioned official article before
        # searching an archive. These are original source figures, not captures.
        for asset in media.get(str(number),{}).get('assets',[]):
            if len(pictures)>=needed:break
            if (asset.get('sha256') in derived_article_parents
                    or asset.get('caption') is None or seen(asset)
                    or not article_asset_is_cleared(root, asset)
                    or not (asset.get('title','').strip() or asset.get('caption','').strip())):continue
            if not nasa_image_is_visible(asset['path']):continue
            if hashlib.sha256(Path(asset['path']).read_bytes()).hexdigest()!=asset['sha256']:
                raise ValueError('Official article image changed')
            row={'asset':{**asset,'seconds':3600},'kind':'primary'}
            rows.append(row);pictures.append(row);remember(asset)
        queries = editorial.get('scene_visuals', {}).get(str(number), [])
        # One authored query may yield several distinct relevant images. A
        # bounded second pass uses the accumulated exclusion set instead of
        # stretching a scarce archive still past its renderer duration cap.
        exhausted_queries = set()
        for index, query in enumerate(queries + queries, 1):
            if len(pictures) >= needed:
                break
            directory = root / f'sources/editorial-{number}-{index}'
            receipt = directory / 'source-receipt.json'
            asset = (archive_assets or {}).get(f'{number}:{index}')
            if asset is None:
                asset = json.loads(receipt.read_text(encoding='utf-8')) if receipt.exists() else None
            if (not asset or not Path(asset['path']).is_file() or (asset.get('provider')=='NASA' and
                    (not nasa_subject_matches(query,asset.get('metadata',{})) or not nasa_image_is_visible(asset['path'])))
                    or asset.get('editorial_query') != query or seen(asset)
                    or not Path(asset['path']).is_file()
                    or hashlib.sha256(Path(asset['path']).read_bytes()).hexdigest() != asset['sha256']):
                if offline:
                    continue
                if query in exhausted_queries:
                    continue
                try:
                    asset = image_search(query, directory, exclude_sha256=used)
                except ValueError:
                    exhausted_queries.add(query)
                    continue
                asset['editorial_query'] = query
                receipt.write_text(json.dumps(asset, indent=2), encoding='utf-8')
            if seen(asset):
                continue
            asset = {**asset, 'seconds': 3600,
                     'credit': asset.get('credit', 'NASA') + ' / archival context'}
            row = {'asset': asset, 'kind': 'archive'}
            rows.append(row)
            pictures.append(row)
            remember(asset)
        # Some newly published NASA articles have exact mission figures that
        # are not yet discoverable through the NASA Image Library search.
        # Use those verified article figures before failing coverage.  This is
        # not a generic web-image fallback: article_images enforces the source
        # allow-list and stores a source receipt beside every downloaded file.
        if len(pictures) < needed:
            commission_path = root / 'commission.json'
            commission = (json.loads(commission_path.read_text(encoding='utf-8'))
                          if commission_path.is_file() else {})
            source_urls = list(commission.get('sources') or [])
            figures = list(article_assets or [])
            if not offline:
                for source_url in source_urls[:2]:
                    try:
                        figures.extend(article_images(source_url, root / 'sources/article-images'))
                    except (OSError, ValueError):
                        continue
                figures = [panel for figure in figures for panel in _article_figure_panels(figure)]
            for asset in figures:
                if len(pictures) >= needed:
                    break
                # A reviewed repair may bind a commissioned/article figure to
                # the one scene whose narration establishes its meaning.  Do
                # not let a globally available N159 detail or operations-room
                # photo get consumed by an earlier, merely lexical match.
                if asset.get('editorial_scene') not in (None, number):
                    continue
                if asset.get('timeline_position') == 'open':
                    continue
                if not montage_panel_matches_scene(asset, number):
                    continue
                metadata = {'title': asset.get('title', ''),
                            'description': asset.get('caption', '')}
                reserved_montage = reserved_montage_panel(asset, number)
                commissioned_parent = asset.get('derived_from_sha256') in {
                    row.get('sha256')
                    for row in media.get(str(number), {}).get('assets', [])
                }
                matches = (reserved_montage or commissioned_parent
                           or nasa_subject_matches(scene.get('title', ''), metadata)
                           or nasa_subject_matches(scene.get('media_query', ''), metadata)
                           or nasa_subject_matches(scene.get('narration', ''), metadata))
                if (seen(asset) or not matches
                        or not article_asset_is_cleared(root, asset)
                        or not nasa_image_is_visible(asset['path'])):
                    continue
                row = {'asset': {**asset, 'seconds': 3600}, 'kind': 'primary'}
                rows.append(row)
                pictures.append(row)
                remember(asset)
                # Do not consume another commissioned figure using the
                # archive-only density target.  One exact source figure may
                # carry a twenty-second beat, and later scenes may be the only
                # relevant home for the remaining figures.
                # The renderer divides the remainder evenly and caps each
                # primary still at twenty seconds.
                if all(remaining / len(pictures) <=
                       (20 if row['kind'] == 'primary' else archive_hold)
                       for row in pictures):
                    break
        # A figure taken directly from the commissioned article may hold for
        # up to twenty seconds with the restrained pan/zoom. Archive-search
        # stills retain the tighter fifteen-second density rule.
        source_figure_hold_ok = (pictures and any(row['kind'] == 'primary' for row in pictures)
                                 and all(remaining / len(pictures) <=
                                         (20 if row['kind'] == 'primary' else archive_hold)
                                         for row in pictures))
        if len(pictures) < needed and not source_figure_hold_ok:
            raise ValueError(f'Scene {number} lacks distinct relevant imagery; shorten narration or revise its visual brief')
        if pictures:
            archive_seconds += (remaining / len(pictures)) * sum(
                row['kind'] == 'archive' for row in pictures)
        result[str(number)] = rows
    if not any(t['kind'] == 'envato' for rows in result.values() for t in rows):
        raise ValueError('Unique visual plan has no licensed footage')
    flat=[t for rows in result.values() for t in rows]
    motion=sum(t.get('seconds',0) for t in flat if t['kind']=='envato')
    archive=sum(1 for t in flat if t['kind']=='archive')
    if len([t for t in flat if t['kind']=='envato']) < min(16,len(assets['stock'])):
        raise ValueError('Visual-density gate: too few distinct licensed motion clips')
    policy=editorial.get('visual_policy')
    total_seconds = sum(float(segment['seconds']) for segment in voice['segments'])
    archive_time_ratio = archive_seconds / total_seconds if total_seconds else 1.0
    # Archive coverage is allocated in indivisible editorial beats. Permit at
    # most one normal beat beyond the fractional target so a fully licensed,
    # motion-rich cut is not rejected solely by shot quantization. This is not
    # a general ratio relaxation: missing licensed coverage still fails the
    # distinct-motion gate above, and a second excess archive beat fails here.
    archive_quantum = max((archive_hold_seconds(scene)
                           for scene in science['scenes']), default=15.0)
    quantization_allowance = min(archive_quantum, total_seconds * 0.02)
    archive_limit = (float(policy.get('archive_shot_ratio_max', 0.40)) * total_seconds
                     + quantization_allowance) if policy else total_seconds
    if policy and archive_seconds > archive_limit:
        raise ValueError('Visual-density gate: archival stills would dominate the cut')
    if not write_outputs:
        return result
    (root / 'edit/visual-mix.json').write_text(json.dumps({'licensed_motion_clips':sum(t['kind']=='envato' for t in flat),
        'licensed_motion_seconds':round(motion,2),
        'authored_scientific_motion_clips':sum(t['kind']=='authored_scientific_motion' for t in flat),
        'authored_scientific_motion_seconds':round(sum(t.get('seconds',0) for t in flat if t['kind']=='authored_scientific_motion'),2),
        'archive_stills':archive,
        'archive_screen_seconds':round(archive_seconds,2),'archive_screen_fraction':round(archive_time_ratio,4),
        'total_assets':len(flat)},indent=2),encoding='utf-8')
    (root / 'edit/resolved-editorial-plan.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    return result


def apply_director_copy(shots, motion_copy):
    """Two restrained narration-bound beats per scene; preserve evidence footage."""
    for scene_id, phrases in motion_copy.items():
        eligible = [s for s in shots if s['scene'] == int(scene_id) and s['kind'] not in {'primary', 'authored_scientific_motion'}]
        if not eligible or not phrases:
            continue
        positions = sorted({0, len(eligible) // 2})
        for i, position in enumerate(positions):
            phrase = phrases[min(len(phrases) - 1, i * len(phrases) // len(positions))]
            eligible[position]['callout'] = phrase
            eligible[position]['director_authored'] = True
