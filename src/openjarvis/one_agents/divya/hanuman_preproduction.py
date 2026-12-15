"""ALANKAAR local-only visual pitch; no mission/provider mutation or spending."""
from pathlib import Path
import re
from difflib import SequenceMatcher
from .core import read,write,digest,fingerprint,Blocked
from .premium_visuals import PREMIUM_DIRECTION,OVERLAY_GROUPS
from .thumbnail_bible import BRIEF_DIRECTION

IDENTITY=('Canonical Hanuman with a dignified recognisable vanara face, warm natural tawny fur, clear expressive eyes, '
 'natural short muzzle and traditional red lips, vermilion tilak, restrained golden crown, saffron silk dhoti and sacred ornaments. '
 'One continuous body with exactly two arms, two legs and one naturally attached tail, plausible hands and fingers, '
 'coherent knee-to-ankle connections and natural feet; no extra limbs, stacked duplicated feet or human substitute face. '
 'One grounded gada placed beside him when relevant, never floating through a hand. Hanuman is Ram-bhakta, '
 'never worships his own image. No invented scriptural episode, victory miracle or guaranteed material benefit. ')

# Representative devotional tableaux, explicitly not claims of historical incidents.
SCENES=[
 ('dawn','golden_rays','Low floor-level view along dew-covered temple threshold: Hanuman pauses at the opened door facing first saffron light, full standing silhouette with one attached tail visible.'),
 ('dawn','water_glints','Side-on medium-wide Hanuman at a brass water basin on a temple porch; reflected dawn warms his face while the real figure remains dominant and no duplicate deity appears in reflection.'),
 ('dawn','cloud_drift','View from inside a shadowed carved bell pavilion: Hanuman stands beyond the unstruck bell under a narrow dawn sky, generous complete crown and foot margins.'),
 ('dawn','incense_ribbons','One human devotee opens wooden temple shutters in near foreground; Hanuman is clearly visible across the courtyard in warm backlight, depicting the beginning of prayer rather than a miracle.'),
 ('ram_lagan','flower_petals','A long diagonal garland leads from a human devotee in foreground to Hanuman turned toward a separate small Rama shrine, both devotional direction and spatial separation unmistakable.'),
 ('ram_lagan','golden_rays','Over-shoulder view behind Hanuman with complete crown: a clearly separate Rama shrine lies beyond a screen of carved lattice, a narrow gold light path joins the two planes.'),
 ('ram_lagan','incense_ribbons','Three-quarter kneeling Hanuman at an empty prayer mat before a separate Rama shrine, one foot naturally tucked and the other plausibly connected, palms joined and eyes attentive.'),
 ('ram_lagan','water_glints','Hanuman in profile on a stone causeway beside a lotus reservoir, looking toward a distant Rama temple doorway; water carries light rather than a duplicate reflected deity.'),
 ('daily_offering','golden_rays','A human craftsperson places a finished plain clay vessel at a temple-side workbench; Hanuman stands farther back facing the Rama shrine, illustrating work offered with humility, not a mythological event.'),
 ('daily_offering','flower_petals','Human hands arrange a modest basket of fresh flowers at the courtyard edge; Hanuman remains full-height in the middle plane, the daily act occupying a large readable foreground.'),
 ('daily_offering','water_glints','Human devotees carry water along a carved colonnade toward a communal garden; Hanuman watches compassionately from the far end, grounded feet and clear complete head.'),
 ('daily_offering','incense_ribbons','A human sweeps fallen leaves from the Rama temple steps; Hanuman is present beside a different pillar in a side view, service shown through an ordinary task rather than supernatural intervention.'),
 ('daily_offering','cloud_drift','High oblique courtyard composition: two human devotees share the load of a small flower basket; Hanuman is positioned on a spacious side terrace, no deity duplicated across the image.'),
 ('daily_offering','golden_rays','Close low foreground of a human tying a simple cloth around a work basket, Hanuman recognisable beyond a broad carved arch; imagery connects intention with daily action without literal modern office props.'),
 ('sustained_sitaram','flower_petals','Hanuman and one human devotee walk on different depth planes through a flowering cloister toward a Rama shrine, full limbs visible and no hand-holding or invented rescue incident.'),
 ('sustained_sitaram','incense_ribbons','Hanuman seated on a broad prayer platform seen three-quarter from above, both knees coherent beneath the saffron drape, a human devotee farther away maintains quiet prayer toward Rama.'),
 ('sustained_sitaram','water_glints','A still pond occupies the near half of the frame; Hanuman remains clearly full-figure on the far stepped bank beside a small Rama shrine, no mirrored duplicate body.'),
 ('sustained_sitaram','cloud_drift','Hanuman in a breezy open-sided temple corridor as afternoon clouds shade the distant valley; moving cloth and one curved tail provide motion while the attentive expression remains steady.'),
 ('sustained_sitaram','golden_rays','Medium environmental view through intricate stone jali: Hanuman gently joins palms toward Rama outside the frame; clear face and complete crown remain unobscured by lattice.'),
 ('sustained_sitaram','flower_petals','A human devotee rests a flower basket after service; Hanuman appears beside a carved doorway in the middle plane, quiet companionship and continuous devotion rather than spectacle.'),
 ('closing','diya_bloom','An evening lamp is lit by a human at the near edge of a Rama shrine courtyard; Hanuman stands off-axis in respectful prayer, one clearly grounded pair of feet.'),
 ('closing','incense_ribbons','Rear three-quarter Hanuman with complete crown silhouette in a wide pavilion faces a separate Sita-Rama shrine; shrine figures have distinct coherent bodies and modest natural iconography.'),
 ('closing','water_glints','A single chain of warm lamp reflections runs across a stone-lined reservoir toward Hanuman on a side platform, attentive face visible in profile and no isolated portrait backdrop.'),
 ('closing','cloud_drift','Final deep-perspective view down the same devotional journey from a new elevated angle: Hanuman at a side doorway, human devotee heading toward the illuminated Rama shrine, sapphire twilight beyond.')
]

def prepare(root,payload):
 root=Path(root);m=read(root/'mission.json');before=digest(root/'mission.json')
 if str(m.get('deity','')).casefold()!='hanuman':raise Blocked('Hanuman mission required')
 if payload.get('provider_requests_authorized') is not False:raise Blocked('Preproduction must explicitly prohibit provider requests')
 lyrics=m['lyrics'];history=[];old_prompts=[]
 for path in sorted(root.parent.glob('*/mission.json')):
  if path.parent==root:continue
  old=read(path)
  if str(old.get('deity','')).casefold()!='hanuman':continue
  scenes=old.get('scenes',[])
  history.append({'mission':path.parent.name,'mission_sha256':digest(path),'scene_count':len(scenes)})
  old_prompts.extend((path.parent.name,str(s.get('prompt','')),s.get('image')) for s in scenes)
 def tokens(t):return set(re.findall(r'[a-z]{4,}',t.casefold()))
 scenes=[];comparisons=[]
 for i,(theme,effect,story) in enumerate(SCENES,1):
  scores=[(len(tokens(story)&tokens(p))/max(1,len(tokens(story)|tokens(p))),name,p,image) for name,p,image in old_prompts]
  nearest=max(scores,default=(0,None,'',None),key=lambda a:a[0])
  needles={'dawn':('भोर','उठकर','दिन महकाऊँ'),'ram_lagan':('रामदूत','लगन','तुमने अपना'),'daily_offering':('काम सँवारूँ','हृदय में धारूँ','चरणों में चढ़ाऊँ'),'sustained_sitaram':('धड़कन','सीताराम','हर स्वर'),'closing':('साँझ','दिन ढल','मन सीताराम')}[theme]
  support=list(dict.fromkeys(line for line in lyrics if any(needle in line for needle in needles)))
  scenes.append({'lyric_support':support,'id':f'hanuman-15dec-{i:02d}','theme':theme,'story_concept':story,
   'prompt':PREMIUM_DIRECTION+IDENTITY+story,'proposed_image':f'images-hanuman-v1/scene-{i:02d}.png',
   'reference_mode':'fresh_canonical_first' if i==1 else 'approved_new_canonical_only',
   'overlay_group':effect,'overlay_layers':list(OVERLAY_GROUPS[effect]),
   'portrait_plan':'Measured deity-follow crop with full crown/face/limbs; use whole-frame fit when human task or Rama shrine would be lost. Never center-crop blindly.'})
  comparisons.append({'scene_id':scenes[-1]['id'],'nearest_old_mission':nearest[1],
   'nearest_old_image':nearest[3],'shared_english_token_jaccard':round(nearest[0],4),
   'exact_prompt_reuse':any((PREMIUM_DIRECTION+IDENTITY+story)==p for _,p,_ in old_prompts),
   'editorial_difference':'Service/daily-work foreground or directional Ram-bhakti spatial story; avoid prior generic heroic poster, flying/ocean/mountain-lifting or heart-opening imagery'})
 brief={'owner':'ALANKAAR','status':'PREPRODUCTION_ONLY_REFERENCE_NOT_REQUESTED','mission_id':m['mission_id'],
  'lyrics_sha256':fingerprint(lyrics),'approved_lyrics':lyrics,'history':history,
  'bible':PREMIUM_DIRECTION+IDENTITY,'scenes':scenes,'scene_count':24,
  'interpretation':'Representative prayer imagery, not invented scripture incidents; final line-to-shot timing waits for accepted audio.',
  'canonical_gate':'Generate one fresh reference only after explicit next-step authorization; do not reuse old deity image/chat identity silently. Inspect face, full head, connected limbs, two feet and one tail before the rest.',
  'thumbnail':{'bible':BRIEF_DIRECTION,'family':'foreground_detail_story',
   'story':'Large human joined hands and modest service basket in near foreground; Hanuman in three-quarter full-head prayer directs gaze toward a separate distant Rama shrine. Strong diagonal depth, new camera/pose; no frontal gada poster.',
   'proposed_hook':['राम से','मिला दो'],'subtitle':'हनुमान भजन','brand':'Shloka By Shloka',
   'type':'Large deterministic bold Hindi on low-detail right lane, mobile proof, no face coverage; ARES confirms title alignment later'},
  'mandates':{'shorts_policy':'audio_opening_v3; two diverse eligible whole sections or terminal source review, no forced slow Antara',
   'captions':'Measured word/group gold marker; transparent layout, no black lyrics panel',
   'cta':'Visible subscribe, cursor click, bell with audible sound; Shorts after10seconds, actual encoded QA',
   'overlays':'24explicit scene-directed groups, three layers each, face/lyrics protected; do not infer all effects from incidental lamps'},
  'new_provider_requests':0,'downloads':0,'audio_generated':False,'upload_authorized':False}
 write(root/'review-package/hanuman-visual-preproduction.json',brief)
 write(root/'qa/hanuman-preproduction-freshness.json',{'status':'PROPOSED_CONCEPTS_COMPARED','history':history,'rows':comparisons,
  'asset_reuse':False,'semantic_limit':'Token overlap is a diagnostic only; fresh exact prompts do not prove image-level novelty. Canonical and contact-sheet visual QC still required.'})
 write(root/'review-package/hanuman-next-reference-prompt.json',{'status':'NOT_SUBMITTED','lyrics_sha256':brief['lyrics_sha256'],
  'prompt':scenes[0]['prompt'],'reference_images':[],'explicit_authorization_required_before_request':True})
 assert digest(root/'mission.json')==before
 return {'status':brief['status'],'owner':'ALANKAAR','scene_count':24,'lyrics_sha256':brief['lyrics_sha256'],
  'brief':'review-package/hanuman-visual-preproduction.json','freshness':'qa/hanuman-preproduction-freshness.json',
  'next_reference_prompt':'review-package/hanuman-next-reference-prompt.json','historical_hanuman_missions':len(history),
  'new_provider_requests':0,'mission_unchanged':True,'music_untouched':True}


def intake_reference(root,payload):
    import shutil
    from PIL import Image
    root=Path(root);source=Path(payload['artifact_path']).resolve()
    allowed=Path('C:/Users/pc/.codex/generated_images').resolve()
    if not source.is_relative_to(allowed) or digest(source)!=payload['artifact_sha256']:
        raise Blocked('Exact official imagegen artifact required')
    brief=read(root/'review-package/hanuman-visual-preproduction.json')
    if brief['lyrics_sha256']!=fingerprint(read(root/'mission.json')['lyrics']):raise Blocked('Approved lyrics changed')
    target=root/'images-hanuman-v1/canonical-reference-v1.png'
    if target.exists() and digest(target)!=digest(source):raise Blocked('Preserve existing canonical revision')
    target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
    with Image.open(target) as im:
        size=im.size;im.thumbnail((400,225));im.save(target.with_name('canonical-mobile-proof-v1.png'))
    receipt={'status':'REFERENCE_READY_PARENT_REVIEW','provider':'Official built-in image_gen, fresh generation without referenced images',
        'artifact':str(source),'image':str(target),'image_sha256':digest(target),'dimensions':list(size),
        'lyrics_sha256':brief['lyrics_sha256'],'owner_exact_reference_approval':False,
        'technical_review':'Tawny vanara identity and coherent limbs visible; modest crown-to-top margin flagged for parent decision, not a comfortable-headroom certification',
        'full_batch_authorized_by_this_intake':False,'new_provider_requests_by_intake':0,'music_mission_unchanged':True}
    write(target.with_suffix('.json'),receipt)
    write(root/'qa/hanuman-canonical-reference-v1.json',receipt)
    return receipt
