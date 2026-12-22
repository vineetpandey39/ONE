"""Measured source-native model ROI annotations; never fabricated human review."""
import json
import math
from pathlib import Path
from .core import Blocked, artifact, digest, fingerprint, read, write
from .daily_lyrics_provider import DraftPending, DraftStopped, _ready

VERSION = 'shloka-native-roi-visible-local-source-v2'


def rectangle(value):
    if not isinstance(value, list) or len(value) != 4:
        raise Blocked('Four normalized head coordinates required')
    if any(type(x) not in (int, float) or not math.isfinite(x) for x in value):
        raise Blocked('Head coordinates must be finite numbers')
    x0, y0, x1, y1 = value
    if not 0 <= x0 < x1 <= 1 or not 0 <= y0 < y1 <= 1:
        raise Blocked('Head rectangle must be nonempty and normalized')
    return value


def validate(value, width, height):
    if value.get('verdict') != 'OBSERVED' or not value.get('evidence'):
        raise Blocked('Uncertain or missing observed deity head needs review')
    if value.get('complete_head_observed') is not True:
        raise Blocked('Clipped or hidden deity head cannot provide portrait annotation')
    bounds = rectangle(value.get('head_bounds'))
    regions = value.get('protected_regions')
    if not isinstance(regions, list) or not regions:
        raise Blocked('Observed deity face/crown protection regions required')
    for region in regions:
        rectangle(region)
    if not any(r[0] <= bounds[0] and r[1] <= bounds[1] and r[2] >= bounds[2] and r[3] >= bounds[3] for r in regions):
        raise Blocked('Protection must include complete head annotation')
    # The renderer uses top-anchored 1.02..1.08 motion. Reject eligibility,
    # rather than inventing another face position or introducing matte padding.
    max_zoom = 1.08
    eligible = (bounds[2]-bounds[0])*width*1.28 <= height*9/16/max_zoom
    eligible = eligible and bounds[3] <= 1/max_zoom
    return {'portrait_eligible': eligible, 'hook_headroom_eligible': eligible and bounds[1] >= .16}


def files(root, image):
    root = Path(root)
    if image not in {s['image'] for s in read(root/'mission.json')['scenes']}:
        raise Blocked('ROI source is not in selected mission images')
    source = artifact(root, image)
    key = fingerprint({'version': VERSION, 'image': image, 'sha256': digest(source)})
    return source, root/'qa/portrait-roi'/key


def review(root, payload, *, provider=None):
    from PIL import Image
    root = Path(root); image = payload['image']; source, base = files(root, image)
    sha = digest(source)
    if payload.get('image_sha256', sha) != sha:
        raise Blocked('ROI requested source has changed')
    with Image.open(source) as im:
        width, height = im.size
    response = base.with_suffix('.response.json'); checkpoint = base.with_suffix('.provider.json')
    intent = base.with_suffix('.intent.json'); receipt = base.with_suffix('.review.json')
    if response.exists():
        record = read(response)
    else:
        _ready(Path('E:/ONE-Suite/data/cdp_session_status.json'))
        if intent.exists() and not checkpoint.exists():
            raise DraftStopped('ROI dispatch ambiguous; reconcile saved intent, no duplicate')
        if checkpoint.exists() and read(checkpoint).get('terminal_status'):
            raise DraftStopped('ROI provider terminal; no automatic repeat')
        intent.parent.mkdir(parents=True, exist_ok=True)
        if not intent.exists():
            try:
                with intent.open('x', encoding='utf-8') as stream:
                    json.dump({'source_sha256': sha, 'version': VERSION}, stream)
            except FileExistsError:
                raise DraftPending('ROI review owned by another actor', checkpoint)
        begin, end = 'BEGIN_SHLOKA_ROI_JSON', 'END_SHLOKA_ROI_JSON'
        prompt = ('Inspect EXACT attached full-native image. Locate the principal devotional deity. '
                  'Return normalized ORIGINAL image coordinates [left,top,right,bottom] for complete head '
                  'including crown/hair/crescent/ears, not face alone. Include every visible deity, human devotee, '
                  'child and animal face/head in protected_regions so overlays avoid each of them, including '
                  'clearly depicted deity heads in paintings, framed pictures and statues. '
                  'Complete head means the complete VISIBLE crown/finial/hair outer silhouette and principal face '
                  'are inside the native frame. An opposite ear naturally hidden by hair, ornaments or head angle '
                  'remains unverified; do not invent its geometry or reject an otherwise complete visible silhouette '
                  'solely for that natural occlusion. A genuinely cropped crown/face, obstructed principal identity '
                  'or uncertain visible boundary MUST remain HOLD. '
                  'The source SHA is local correlation metadata only. Uploads may be transcoded/resized: do not '
                  'compute or certify original byte equality from a mounted attachment, and do not reject visible '
                  'ROI merely for processed-image byte differences. Local code independently verifies the original '
                  'source SHA before and after review and binds the actual upload/job/response. '
                  'Do not provide anatomy approval or human approval. JSON between '+begin+' and '+end+
                  ': {verdict:"OBSERVED|HOLD",head_bounds:[0,0,1,1],protected_regions:[[0,0,1,1]],'
                  'complete_head_observed:true,evidence:"actual observed location and boundaries"}. '
                  'Deity: '+str(read(root/'mission.json').get('deity'))+'; sourceSHA '+sha)
        steps = [{'action':'open_browser'}, {'action':'open_tab','args':{'name':'shloka_native_roi','url':'https://chatgpt.com/'}},
                 {'action':'upload_image_to_chatgpt','args':{'path':str(source),'as':'native_roi_source'}},
                 {'action':'ask_chatgpt','args':{'prompt':prompt,'expected_markers':[begin,end],'timeout_ms':240000,'as':'roi_review'}}]
        if provider is None:
            from openjarvis.one_agents.planexium_adapters import LaoDraft
            from openjarvis.tools.lao_orchestrator import LaoOrchestratorTool
            provider = LaoDraft(LaoOrchestratorTool(), '446427d7-5722-4d59-a487-8de321325cbc', (Path('E:/ONE-Suite/lao-robot/worker'),))
        try:
            result, job = provider.run('SHLOKA - native ROI '+sha[:16], steps, {}, checkpoint, timeout=45)
        except TimeoutError as exc:
            raise DraftPending('ROI WAITING same provider checkpoint', checkpoint) from exc
        except Exception as exc:
            raise DraftStopped('ROI provider stopped/ambiguous; no new request') from exc
        raw = str(result.get('roi_review') or '')
        write(base.with_suffix('.raw.json'), {'raw_response':raw,'job_id':job,'source_sha256':sha})
        from openjarvis.one_agents.planexium_adapters import _marked_json
        try:
            verdict = _marked_json(raw, begin, end)
        except Exception as exc:
            raise DraftStopped('Malformed actual ROI response archived; no repeat') from exc
        record = {'verdict':verdict,'job_id':job,'source_sha256':sha,'image':image,'version':VERSION}
        write(response, record)
    if record.get('source_sha256') != sha or record.get('image') != image or record.get('version') != VERSION or digest(source) != sha:
        raise Blocked('ROI response source binding changed')
    geometry = validate(record['verdict'], width, height)
    row = {'image':image,'image_sha256':sha,'head_bounds':record['verdict']['head_bounds'],
           'protected_regions':record['verdict']['protected_regions'], 'evidence':record['verdict']['evidence'],
           **geometry,'provider_job_id':record['job_id'],'response_sha256':digest(response),'human_owner_approval_claimed':False}
    write(receipt, row)
    return row


def assemble(root):
    """Only actual source-bound model observations become renderer annotations."""
    root = Path(root); rows = []
    for scene in read(root/'mission.json')['scenes']:
        source, base = files(root, scene['image'])
        response = base.with_suffix('.response.json')
        if not response.exists():
            raise Blocked('Missing actual native ROI observation: '+scene['image'])
        rows.append(review(root, {'image':scene['image'],'image_sha256':digest(source)}))
    if not rows:
        raise Blocked('Cannot assemble empty framing manifest')
    result = {'version':VERSION,'reviewer':'Dedicated Shloka ChatGPT full-native model ROI observation',
              'images':rows,'human_owner_approval_claimed':False,
              'scope':'Observed source coordinates; encoded moving crops still require visual proof'}
    write(root/'reviews/portrait-framing.json', result)
    return result
