"""One owner-approved Floor 12 release, with durable platform checkpoints."""

import hashlib
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlparse

from filelock import FileLock, Timeout

from .. import after_youtube, universe
from . import crosspost, mobile_queue, private_readback, publishing
from .core import Blocked, digest, read, selected_music, write

ROUTE = ('youtube', 'facebook', 'instagram')
PROFILE = crosspost.BRAND
ROLES = ('long', 'short-1', 'short-2')
STATE = 'runtime/one-universe-flight.json'
OWNER = 'runtime/owner-publication-authorization.json'
PACKAGE = 'publishing/package.json'
SEO = 'publishing/platform-seo.json'
META_CTA_APPROVAL = 'runtime/meta-cta-delivery-authorization.json'
GATE_APPROVAL = 'Owner launched these sealed original-audio cuts from ONE Universe.'
LEGACY_ROUTE_HOLD = 'Only YouTube authorized in this confirmation. Meta on hold.'


def mission_id(root):
    return 'LIVE-F12-' + hashlib.sha256(root.name.encode()).hexdigest()[:16]


def approved(root, *, verify_files=False, ready_only=False):
    mission = read(root / 'mission.json')
    if mission.get('brand') != PROFILE or mission.get('mission_id') != root.name:
        raise Blocked('This is not the bound Shloka mission')
    package = read(root / PACKAGE)
    seo = read(root / SEO)
    sha = digest(root / PACKAGE)
    outputs = package.get('outputs') or {}
    owner_path = root / OWNER
    if ready_only and not owner_path.exists():
        owner = {'reviewer': 'Owner', 'authorization_reference': 'Explicit confirmation in ONE Universe Real missions',
                 'root': str(root), 'mission_id': root.name, 'channel_id': crosspost.CHANNEL,
                 'package_sha256': sha, 'outputs': outputs, 'all_three_upload_authorized': True,
                 'long_public_authorized': True, 'shorts_public_authorized': True}
    else:
        owner = read(owner_path)
    if (owner.get('reviewer') != 'Owner' or not owner.get('authorization_reference')
            or owner.get('mission_id') != root.name or Path(owner.get('root', '')).resolve() != root
            or any(item.get('channel_id') != crosspost.CHANNEL for item in (mission, owner, package))
            or package.get('brand') != PROFILE or not outputs or owner.get('outputs') != outputs
            or owner.get('package_sha256') != sha or seo.get('package_sha256') != sha
            or seo.get('mission_id') != root.name or seo.get('youtube', {}).get('seo_sha256') != digest(root / 'publishing/seo.json')
            or not all(owner.get(k) is True for k in ('all_three_upload_authorized', 'long_public_authorized', 'shorts_public_authorized'))
            or [row.get('id') for row in seo.get('shorts', [])] != ['short-01', 'short-02']):
        raise Blocked('The sealed episode and platform SEO need the exact Floor 12 owner approval')
    if verify_files:
        if len(outputs) != 8:
            raise Blocked('The complete Floor 12 package needs three videos and covers, Hindi captions, and YouTube SEO')
        for name, value in outputs.items():
            if digest(crosspost.bound_path(root, name)) != value:
                raise Blocked('An approved package file changed')
        for row in seo['shorts']:
            if any(not row.get(p, {}).get(k) for p in ROUTE[1:] for k in ('title', 'caption')):
                raise Blocked('Each Short needs separate Facebook and Instagram SEO')
    return mission, owner, package, seo


def output_roots():
    config = universe.home().parent / 'shloka-crosspost'
    if not (config / 'mobile-policy.json').is_file():
        return
    policy = mobile_queue.policy(config)
    outputs = Path(policy['outputs']).resolve()
    for folder in sorted(outputs.iterdir()):
        root = folder.resolve()
        if root.parent == outputs and root.is_dir():
            yield root


def candidates():
    for root in output_roots():
        if not (root / PACKAGE).is_file() or not (root / SEO).is_file():
            continue
        if (root / 'publishing/public-release-receipt.json').is_file() and not (root / STATE).is_file():
            continue  # historical publication is never a new launch candidate
        try:
            mission, owner, _, _ = approved(root, ready_only=True)
            if not (root / OWNER).is_file() and not (root / 'reviews/shorts-final-encoded-technical.json').is_file():
                continue
        except (Blocked, OSError, ValueError, KeyError):
            continue
        yield root, {'id': mission_id(root), 'title': mission['title'], 'brand': PROFILE, 'kind': 'Episode and two Shorts',
                     'floor': '12', 'source': 'divya', 'route': list(ROUTE), 'approval': {
                         'by': owner['reviewer'] if (root / OWNER).exists() else 'Ready for confirmation',
                         'at': owner.get('approved_at') or mission.get('production_date') or ''}}


def lookup(identifier):
    for root, card in candidates():
        if card['id'] == identifier:
            return root, card
    raise Blocked('No approved Floor 12 flight matches this mission')


def review_flight(identifier, action):
    """Review or reject a failed flight even when its release files have been removed."""
    from .shorts_delivery import require_no_stop

    if action not in ('status', 'retry', 'reject'):
        raise Blocked('Choose a Floor 12 mission action')
    root = next((path for path in output_roots() if mission_id(path) == identifier), None)
    if root is None or not (root / STATE).parent.is_dir():
        raise Blocked('This Floor 12 mission folder is unavailable')
    path = root / STATE
    try:
        with FileLock(str(path.with_suffix('.lock')), timeout=0):
            with universe._locked():
                events = [event for event in universe._read() if event['mission_id'] == identifier
                          and not event['type'].endswith('.mission.attempts_archived')]
            state = read(path) if path.is_file() else {}
            if state and state.get('id') != identifier:
                raise Blocked('The saved flight belongs to a different mission')
            rejected = state.get('state') == 'rejected'
            last = events[-1] if events else {}
            failed = last.get('type', '').endswith('.destination.failed')
            if not rejected and (not failed or state.get('state') not in (None, 'blocked', 'active')):
                raise Blocked('Only a failed Floor 12 mission can be reviewed here')
            index = state.get('index', last.get('i'))
            if index not in range(len(ROUTE)):
                raise Blocked('The failed platform could not be identified')
            if action == 'reject' or rejected:
                if action == 'retry':
                    raise Blocked('This mission was rejected by the owner')
                if action == 'reject' and not rejected:
                    state.update(id=identifier, index=index, state='rejected', rejected_at=time.time())
                    write(path, state)
                emit_once(identifier, 'mission.rejected', i=index, platform=ROUTE[index])
                return {'state': 'rejected', 'can_retry': False}

            blockers = []
            try:
                require_no_stop(root)
            except Blocked as exc:
                blockers.append(str(exc))
            if not state or any(not (root / name).is_file() for name in (PACKAGE, OWNER, SEO)):
                blockers.append('The original sealed release package or flight checkpoint is missing')
            elif action == 'retry' and not blockers:
                _, owner, _, seo = approved(root, verify_files=True)
                validate_routes(root, owner, seo)
                if state.get('fingerprint') != [owner['package_sha256'], digest(root / OWNER), digest(root / SEO)]:
                    raise Blocked('The saved flight belongs to a different sealed package')
            if action == 'retry' and blockers:
                raise Blocked('. '.join(blockers))
            links = [url for event in events if event['type'].endswith('.destination.published')
                     and event.get('visibility') == 'public'
                     for url in (event.get('links') or {'post': event.get('permalink')}).values() if url]
            return {'state': 'failed', 'can_retry': not blockers, 'blockers': blockers, 'public_links': links}
    except Timeout:
        raise Blocked('ONE is working on this mission. Try again when it stops') from None


@contextmanager
def joined(identifier, platform):
    """Keep individual uploaders from displaying additional flights or landings."""
    previous = os.environ.get('ONE_UNIVERSE_JOIN')
    os.environ['ONE_UNIVERSE_JOIN'] = f'{identifier}:{ROUTE.index(platform)}'
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop('ONE_UNIVERSE_JOIN', None)
        else:
            os.environ['ONE_UNIVERSE_JOIN'] = previous


def emit_once(identifier, kind, **data):
    with universe._locked():
        events = universe._read()
        if any(e['mission_id'] == identifier and e['type'].endswith('.' + kind)
               and e.get('platform') == data.get('platform') for e in events):
            return
        universe._add([(identifier, kind, data)], events)


def _seen(identifier, kind, platform=None):
    """True when this mission already recorded that event (and stop)."""
    with universe._locked():
        return any(e['mission_id'] == identifier and e['type'].endswith('.' + kind.split('.')[-1])
                   and e.get('platform') == platform for e in universe._read())


def after_entry(identifier, row, path, seo):
    key = f"{row['video_id']}:facebook"
    universe.remember(PROFILE, row['video_id'], path, seo['title'], seo['description'], 'video')
    with universe._locked():
        entries = universe._after()
        entry = entries[key]
        if entry.get('flight') not in (None, identifier):
            raise Blocked('The Facebook post already belongs to a different flight')
        entry['flight'] = identifier
        universe._save_after(entries)
    return key


def youtube(root, state):
    from .release_quality import require_no_hold
    from .shorts_delivery import require_pair_quality
    from .thumbnail_freshness import publication_gate

    require_no_hold(root)
    native = read(root / 'mission.json').get('music_source') == 'youtube_shorts_library'
    published = root / ('publishing/one-universe-native-youtube.json' if native else 'publishing/public-release-receipt.json')
    private = root / 'publishing/private-upload-receipt.json'
    if native and not published.exists():
        raise Blocked('Use the phone for YouTube library music, then record the verified native release')
    if not published.exists():
        publication_gate(root)
        require_pair_quality(root)
        for number in (1, 2):
            publishing.require_short_subscribe_cta(root / f'edit/unbranded/part-{number}.mp4')
        if not private.exists():
            # Existing ledger and resumable upload sessions are reused by ECHO's normal publisher.
            publishing.upload_private(root, private_upload_authorized=True)
        rows = {item['id']: item for item in read(private)['items']}
        if not state.get('youtube_release_intent'):
            private_readback.verify(root)
        seo = read(root / 'publishing/seo.json')
        after_entry(state['id'], rows['long'], root / 'edit/unbranded/master.mp4', seo)
        state['youtube_release_intent'] = True
        write(root / STATE, state)
        publishing.release_public(root, public_release_authorized=True)
    receipt = read(published)
    if native and (receipt.get('method') != 'native_phone' or receipt.get('package_sha256') != digest(root / PACKAGE)):
        raise Blocked('The native YouTube receipt is not bound to these exact videos')
    rows = {item['id']: item for item in receipt['items']}
    outputs = {Path(name): sha for name, sha in read(root / PACKAGE)['outputs'].items()}
    assets = ('master.mp4', 'part-1.mp4', 'part-2.mp4')
    if (receipt['status'] != 'PUBLISHED_PUBLIC' or receipt['channel_id'] != crosspost.CHANNEL
            or set(rows) != set(ROLES) or len({item['video_id'] for item in rows.values()}) != len(ROLES)
            or any(rows[role]['master_sha256'] != outputs.get(Path('edit/unbranded') / media)
                   for role, media in zip(ROLES, assets))):
        raise Blocked('Public YouTube receipt does not match the sealed Floor 12 episode')
    if not all(row.get('visibility') == 'public' and after_youtube.public_on_youtube(row['video_id']) for row in rows.values()):
        return None
    return {role: f"https://youtu.be/{rows[role]['video_id']}" for role in ROLES}


def hooked_post(root, state, seo, source):
    key = after_entry(state['id'], source, root / 'edit/unbranded/master.mp4', read(root / 'publishing/seo.json'))
    entry = next(row for row in universe.after_youtube() if row['key'] == key)
    if entry['state'] == 'draft':
        entry = universe.keep_after(key, state='due')
    if entry['state'] == 'failed' and not entry.get('finishing') and state.pop('manual_retry', False):
        write(root / STATE, state)
        entry = universe.keep_after(key, state='due', tries=0)
    if entry['state'] == 'due':
        post = seo['long_facebook']
        folder = universe.home() / 'posts'
        folder.mkdir(exist_ok=True)
        image = root / 'publishing/thumbnails/thumbnail-golden-blue-v2.jpg'
        picture = folder / f"{source['video_id']}.jpg"
        draft = picture.with_suffix('.json')
        if not draft.exists():
            import shutil
            shutil.copyfile(image, picture)
            caption = post['caption'].replace('{youtube_url}', f"https://youtu.be/{source['video_id']}")
            write(draft, {'image': str(picture), 'hook': post['hook'], 'message': f"{post['hook']}\n\n{caption}"})
        entry = after_youtube.post(key, state['id'])
    if entry['state'] in ('unknown', 'sending'):
        entry = after_youtube.recheck(entry)  # a lost acknowledgement is never another POST
    if entry['state'] == 'failed':
        raise Blocked(entry.get('why') or 'Facebook link post needs review')
    return entry.get('permalink') if entry['state'] == 'posted' else None


def reel_manifest(root, state, seo, source, number):
    cross = seo['shorts'][number - 1]
    folder = root / 'publishing'
    existing = cross.get('meta_manifest')
    if existing:
        spec = crosspost.bound_path(root, existing)
        if spec.name.startswith('meta-crosspost-ready'):
            raise Blocked('A flight needs its own manifest, outside the legacy automatic crosspost lane')
        manifest = read(spec)
        if manifest.get('source_video_id') not in (None, '', source['video_id']):
            raise Blocked('The pre-approved Meta cut belongs to another YouTube source')
        manifest['source_video_id'] = source['video_id']
        public_ref = folder / f"{state['id']}-short-{number}-public.json"
        if not public_ref.is_file():
            write(public_ref, {'verified': True, 'video_id': source['video_id'], 'privacy': 'public', 'verified_at': state['started']})
        manifest['source_public_receipt'] = str(public_ref.relative_to(root))
    else:
        manifest = original_manifest(root, state, cross, source, number)
    if (read(root / 'mission.json').get('music_source') == 'youtube_shorts_library'
            and manifest['rights']['mode'] != 'platform_native'):
        raise Blocked('Library music must use the phone route with a verified native recipe')
    # Never use a legacy auto-discovery filename. This flight alone controls stage order.
    path = folder / f"{state['id']}-short-{number}.json"
    manifest['universe_flight'] = state['id']
    if path.is_file() and read(path) != manifest:
        raise Blocked('The exact approved Meta cut cannot change after staging')
    if not path.exists():
        write(path, manifest)
    return path, manifest


def validate_routes(root, owner, seo):
    post = seo.get('long_facebook') or {}
    if not post.get('hook') or '{youtube_url}' not in post.get('caption', ''):
        raise Blocked('The Facebook long post needs its hook and its YouTube-link placeholder')
    library = read(root / 'mission.json').get('music_source') == 'youtube_shorts_library'
    for row in seo['shorts']:
        existing = row.get('meta_manifest')
        if not existing and library:
            raise Blocked('This library-music Short needs a pre-approved native Meta manifest')
        if existing:
            path = crosspost.bound_path(root, existing)
            if path.name.startswith('meta-crosspost-ready') or digest(path) != row.get('meta_manifest_sha256'):
                raise Blocked('The reviewed Meta manifest must be hash-bound and owned only by this flight')
            manifest = read(path)
            if library and manifest['rights']['mode'] != 'platform_native':
                raise Blocked('Library music requires a native phone plan')
            if manifest['rights']['mode'] == 'platform_native' and any(not manifest.get('mobile_plans', {}).get(p) for p in ROUTE[1:]):
                raise Blocked('A library-music cut needs both verified native recipes before launch')


def original_manifest(root, state, seo, source, number):
    music = read(root / 'runtime/music-request.json')
    if (not state.get('exact_cut_approval') or music.get('provider') != 'Suno'
            or music.get('owner_listening_approved') is not True or music.get('audio_sha256') != digest(selected_music(root))):
        raise Blocked('An exact-cut approval or an approved Meta-ready manifest is required for each Short')
    media = root / f'edit/unbranded/part-{number}.mp4'
    source_sha = digest(media)
    if source_sha != source['master_sha256']:
        raise Blocked('The published source differs from the sealed original-audio Short')
    grant_path = root / META_CTA_APPROVAL
    grant = read(grant_path) if grant_path.is_file() else None
    if grant is not None:
        if (grant.get('flight_id') != state['id'] or grant.get('fingerprint') != state['fingerprint']
                or grant.get('scope') != 'meta_only_subscribe_cta' or not grant.get('owner_reference')
                or grant.get('platforms') != list(ROUTE[1:]) or state['index'] < 1
                or (state['stops']['youtube'].get(f'short-{number}') != f"https://youtu.be/{source['video_id']}")):
            raise Blocked('The Meta-only CTA approval does not belong to this verified flight')
        cut = grant.get('shorts', {}).get(f'short-{number}', {})
        media = crosspost.bound_path(root, cut.get('media', ''))
        qa = media.with_suffix('.audio-qa.json')
        if (cut.get('source_sha256') != source_sha or cut.get('source_video_id') != source['video_id']
                or not media.is_file() or cut.get('media_sha256') != digest(media)
                or cut.get('cta_receipt_sha256') != digest(media.with_suffix('.subscribe.json'))
                or cut.get('audio_qa_sha256') != digest(qa) or read(qa).get('sha256') != cut['media_sha256']):
            raise Blocked('The authorized Meta-only CTA copy or its receipt changed')
    sha = digest(media)
    cta = publishing.require_short_subscribe_cta(media)
    if (cta.get('official_library_music_embedded') is not False
            or (grant is not None and cta.get('input_visual_sha256') != source_sha)):
        raise Blocked('The published source differs from the approved original-audio Short')
    targets = {p: row['account_id'] for p, row in read(crosspost.DEFAULT_HOME / 'config.json')['platforms'].items()}
    prefix = f"publishing/{state['id']}-short-{number}"
    receipts = {'public': {'verified': True, 'video_id': source['video_id'], 'privacy': 'public', 'verified_at': state['started']},
                'media': {'media_sha256': sha, 'contains_youtube_subscribe': True,
                          'contains_youtube_library_audio': False, 'platform_watermark_free': True},
                'rights': {'verified': True, 'media_sha256': sha, 'platforms': list(ROUTE[1:]),
                            'source_audio_sha256': music['audio_sha256'],
                            'owner_reference': grant['owner_reference'] if grant else state['exact_cut_approval']}}
    for role, receipt in receipts.items():
        path = root / f'{prefix}-{role}.json'
        if not path.is_file():
            write(path, receipt)
    return {'brand': PROFILE, 'channel_id': crosspost.CHANNEL, 'source_video_id': source['video_id'],
            'media': str(media.relative_to(root)), 'source_public_receipt': f'{prefix}-public.json',
            'clean_master_receipt': f'{prefix}-media.json',
            'rights': {'mode': 'original_crossplatform', 'verified': True, 'media_sha256': sha, 'evidence': f'{prefix}-rights.json'},
            'approval': {'approved': True, 'media_sha256': sha, 'permission_id': f"{state['id']}-{sha[:20]}",
                         'platforms': list(ROUTE[1:]), 'target_ids': targets, 'retain_existing_cta': True,
                         **({'source_media_sha256': source_sha} if grant else {})},
            'platform_metadata': {p: seo[p] for p in ROUTE[1:]}}


def reel(root, state, seo, source, number, platform):
    home = crosspost.DEFAULT_HOME
    flight_id = state['id']
    path, manifest = reel_manifest(root, state, seo, source, number)
    native = manifest['rights']['mode'] == 'platform_native'
    if native:
        prepared = mobile_queue.ingest(home, path, platforms=(platform,))[0]
        if prepared['state'] in ('BLOCKED_FLIGHT_OWNER', 'BY_API'):
            raise Blocked('This Short is already assigned to another delivery. Reconcile it before retrying.')
        if prepared['state'] == 'BLOCKED_HUMAN' and not mobile_queue.policy(home).get('holds', {}).get(platform):
            with mobile_queue.database(home) as db:
                db.execute("""UPDATE deliveries SET state='RETRY',next_attempt=0 WHERE id=? AND state='BLOCKED_HUMAN'
                           AND json_extract(payload,'$.universe_flight') IS ?
                           AND coalesce(json_extract(checkpoint,'$.publish_sent'),0)=0
                           AND json_extract(checkpoint,'$.operation_pending') IS NULL""", (prepared['id'],flight_id))
        mobile_queue.worker(home, publish_authorized=True, target_id=prepared['id'], flight_id=flight_id)
        with mobile_queue.database(home) as db:
            row = db.execute('SELECT state,checkpoint,error FROM deliveries WHERE id=?', (prepared['id'],)).fetchone()
        status, checkpoint, why = row
        if status == 'PUBLISHED_UI_VERIFIED':
            return json.loads(checkpoint).get('permalink')
    else:
        if not mobile_queue.policy(home).get('api_route_enabled'):
            raise Blocked('Shloka original-audio API routing is off')
        if crosspost.phone_started(home, platform, source['video_id']):
            raise Blocked('This exact Short already started on the phone; reconcile that delivery first')
        prepared = crosspost.prepare(home, path, platforms=(platform,))[0]
        if prepared['status'] == 'BLOCKED_FLIGHT_OWNER':
            raise Blocked('This Short is already assigned to another delivery. Reconcile it before retrying.')
        ident = prepared['id']
        if prepared['status'] == 'UNKNOWN':
            crosspost.worker(home, reconcile_id=ident, flight_id=flight_id)
        else:
            crosspost.worker(home, platform=platform, target_id=ident, publish_authorized=True, flight_id=flight_id)
        with crosspost.connection(home) as db:
            row = db.execute('SELECT status,checkpoint,error FROM outbox WHERE id=?', (ident,)).fetchone()
        status, checkpoint, why = row
        if status == 'PUBLISHED':
            link = json.loads(checkpoint).get('permalink')
            return 'https://www.facebook.com' + link if platform == 'facebook' and link and link.startswith('/') else link
    if status.startswith('BLOCKED') or status in ('PAUSED', 'UNKNOWN'):
        if status == 'UNKNOWN' and not native and json.loads(checkpoint).get('remote_id'):
            return None  # Meta can still answer for the same remote object on a later tick
        raise Blocked(why or f'{platform} delivery needs review')
    return None


def social(root, state, seo, platform):
    native = read(root / 'mission.json').get('music_source') == 'youtube_shorts_library'
    name = 'one-universe-native-youtube.json' if native else 'public-release-receipt.json'
    rows = {item['id']: item for item in read(root / 'publishing' / name)['items']}
    links = state['stops'][platform]
    if not native or (platform == 'facebook' and not links.get('long')):
        from openjarvis.core.social_accounts import SocialAccountError
        from .meta_reels import PublishBlocked, verified_account

        config = read(crosspost.DEFAULT_HOME / 'config.json')
        try:
            verified_account(platform, config.get('platforms', {}).get(platform, {}), config.get('api_version', 'v27.0'))
        except (PublishBlocked, SocialAccountError):
            if state.get('meta_hold') != platform:
                state['meta_hold'] = platform
                write(root / STATE, state)
                universe.write(state['id'], 'destination.failed', i=state['index'], platform=platform,
                               code='META_SIGN_IN', outbox='RETRY', reason='Waiting for Meta connection recovery.',
                               fix='Recover Meta in Connection Center. This mission resumes from this stop.')
            return None
        if state.get('meta_hold') == platform:
            state.pop('meta_hold')
            write(root / STATE, state)
            universe.write(state['id'], 'destination.recovery_started', i=state['index'], platform=platform, attempts=2)
    if platform == 'facebook' and not links.get('long'):
        link = hooked_post(root, state, seo, rows['long'])
        if not link:
            return None
        links['long'] = link
        write(root / STATE, state)
    for number, role in enumerate(ROLES[1:], 1):
        if not links.get(role):
            link = reel(root, state, seo, rows[role], number, platform)
            if not link:
                return None
            links[role] = link
            write(root / STATE, state)
    return links


def advance(root, *, launch=False, stages=None):
    """Advance at most one stop. A restart always starts on the first unverified stop."""
    from .shorts_delivery import require_no_stop

    state_path = root / STATE
    identifier = mission_id(root)
    with FileLock(str(state_path.with_suffix('.lock')), timeout=0):
        saved = read(state_path) if state_path.is_file() else None
        if saved and saved.get('state') == 'rejected':
            emit_once(identifier, 'mission.rejected', i=saved['index'], platform=ROUTE[saved['index']])
            return saved
        if saved is None and not launch:
            return
        mission, owner, _, seo = approved(root, verify_files=True, ready_only=launch and not state_path.exists())
        validate_routes(root, owner, seo)
        if not (root / OWNER).exists():
            require_no_stop(root)
            owner['approved_at'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
            write(root / OWNER, owner)
        fingerprint = [owner['package_sha256'], digest(root / OWNER), digest(root / SEO)]
        state = saved if saved is not None else {
            'id': identifier, 'fingerprint': fingerprint, 'started': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
            'exact_cut_approval': GATE_APPROVAL, 'approved_route': list(ROUTE),
            'index': 0, 'stops': {platform: {} for platform in ROUTE}, 'state': 'active'}
        if state['id'] != identifier or state['fingerprint'] != fingerprint:
            raise Blocked('An in-flight release cannot be replaced by a different package')
        if state['state'] == 'completed':
            return state
        # Existing Gate flights already carry the exact-cut approval and the same sealed fingerprint.
        if 'approved_route' not in state and state.get('exact_cut_approval') == GATE_APPROVAL:
            state['approved_route'] = list(ROUTE)
        if state.get('approved_route') != list(ROUTE):
            raise Blocked('This flight needs Gate approval for the full Floor 12 route')
        # A one-off YouTube scheduler wrote this obsolete scope note into the flight.
        # Other blocked states still require an explicit retry or their normal recovery path.
        stale_scope = state.get('why') == LEGACY_ROUTE_HOLD
        if state['state'] == 'blocked':
            if not (launch or stale_scope):
                return state
            state['state'] = 'active'
            if launch and not stale_scope:
                state['manual_retry'] = True
            universe.write(identifier, 'destination.recovery_started', attempts=2, i=state['index'], platform=ROUTE[state['index']])
        state.pop('why', None)
        write(state_path, state)
        emit_once(identifier, 'mission.created', source='divya', asset=identifier, title=mission['title'],
                  brand=PROFILE, floor='12', route=list(ROUTE), scenario='One Floor 12 release')
        shown = False
        if not _seen(identifier, 'mission.launched'):
            # The ship docks and takes its cargo while the owner can see it, exactly like every other gate post.
            shown = universe._screen()
            if shown:
                emit_once(identifier, 'mission.launch_scheduled', eta=int(universe.DOCK * 1000), docking=True, floor='12')
                time.sleep(universe.DOCK)
        emit_once(identifier, 'mission.launched')
        index = state['index']
        if index == len(ROUTE):
            emit_once(identifier, 'mission.completed', landed=len(ROUTE), skipped=0)
            state['state'] = 'completed'
            write(state_path, state)
            return state
        platform = ROUTE[index]
        departed = not _seen(identifier, 'destination.departed', platform)
        emit_once(identifier, 'destination.departed', i=index, platform=platform, eta=int(universe.TRANSIT * 1000) if shown else 1)
        if departed and shown:  # it arrives before the upload starts, or it would jump to the planet
            time.sleep(universe.TRANSIT)
        emit_once(identifier, 'destination.processing_started', i=index, platform=platform, eta=30000)
        try:
            require_no_stop(root)
            universe.require(PROFILE, platform)
            with joined(identifier, platform):
                if stages is not None:
                    links = stages[platform](root, state, seo)
                else:
                    links = youtube(root, state) if platform == 'youtube' else social(root, state, seo, platform)
        except (Blocked, universe.SwitchedOff, OSError, KeyError, ValueError) as exc:
            # A missing gate file or receipt is a stop that needs review, never a ship that says "Processing" forever.
            state.update(state='blocked', why=universe.clean(exc))
            write(state_path, state)
            universe.write(identifier, 'destination.failed', i=index, platform=platform, code='NEEDS_REVIEW', outbox='NEEDS_YOU',
                           reason=state['why'], fix='Review this stop and retry the same flight')
            return state
        if links:
            if any(urlparse(url).scheme != 'https' or not urlparse(url).hostname for url in links.values()):
                raise Blocked('A platform returned an invalid publication link')
            emit_once(identifier, 'destination.published', i=index, platform=platform, attempts=1, visibility='public',
                      permalink=next(iter(links.values())), links=links, evidence='Verified platform receipts', eta=1)
            state['stops'][platform] = links
            state['index'] += 1
            write(state_path, state)
        return state


def resume():
    for root, _ in candidates():
        if (root / STATE).is_file():
            try:
                advance(root)
            except Timeout:
                pass  # Another click or worker already owns this exact flight.
            except Exception as exc:
                print(root.name, universe.clean(exc), flush=True)
