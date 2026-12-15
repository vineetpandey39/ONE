"""ALANKAAR adopts reviewed fresh assets without generating or publishing."""
from pathlib import Path
from .core import read,write,digest,fingerprint,selected_music,Blocked
from .scene_overlays import spec,scene_context

ORDER=((5,6,7),(1,2,3),(4,8,19),(15,16,18),(17,22,23),(9,10,14),(11,12,13),(20,21,24))
HEADS={1:(.34,.0,.50,.27),2:(.40,.02,.58,.34),3:(.55,.15,.72,.39),4:(.39,.15,.58,.48),5:(.39,.10,.58,.42),6:(.34,.09,.54,.45),7:(.18,.07,.40,.44),8:(.18,.08,.40,.44),9:(.62,.10,.82,.47),10:(.16,.09,.36,.44),11:(.54,.04,.74,.44),12:(.60,.14,.85,.56),13:(.06,.09,.26,.45),14:(.57,.09,.77,.47),15:(.11,.02,.35,.48),16:(.15,.05,.40,.48),17:(.29,.10,.42,.32),18:(.23,.05,.47,.47),19:(.18,.08,.42,.47),20:(.15,.03,.40,.48),21:(.21,.03,.46,.47),22:(.16,.06,.40,.46),23:(.19,.10,.36,.38),24:(.26,.06,.45,.43)}

def prepare(root,payload):
 root=Path(root);m=read(root/'mission.json');brief=read(root/'review-package/hanuman-visual-preproduction.json')
 if m['deity']!='Hanuman' or fingerprint(m['lyrics'])!=brief['lyrics_sha256']:raise Blocked('Approved Hanuman lyrics changed')
 audio=selected_music(root)
 if payload.get('audio_sha256')!=digest(audio):raise Blocked('Exact accepted native audio required')
 from .render import _probe
 total=float(_probe(audio)['format']['duration'])
 cues=read(root/'lyrics-cues.json');effective=read(root/'qa/effective-word-timing.json')
 if effective['audio_sha256']!=digest(audio) or len(cues)!=30:raise Blocked('Technically adopted complete measured cues required')
 shorts=read(root/'review-package/original-hanuman-bhajan/ares-cut-hooks.json')['shorts']
 owner=read(root/'reviews/today-short-cadence-owner-exception.json')
 if not owner.get('approved') or owner['audio_sha256']!=digest(audio):raise Blocked('Owner same-source cadence exception required')
 by={i+1:s for i,s in enumerate(brief['scenes'])};scenes=[];annotations=[];cursor=0
 for section,numbers in enumerate(ORDER):
  start=0 if section==0 else cues[cursor]['start'];cursor+=len(m['sections'][section]['lines'])
  end=cues[cursor]['start'] if cursor<len(cues) else total
  for n in numbers:
   path=('images-hanuman-v1/canonical-reference-v1.png' if n==1 else f'images-hanuman-v1/scene-{n:02d}'+('-v2' if n in (17,23) else '')+'.png')
   p=root/path
   if not p.is_file():raise Blocked('Missing fresh scene '+path)
   sidecar=p.with_suffix('.json');provenance=read(sidecar)
   sha=provenance.get('sha256',provenance.get('image_sha256'))
   if sha!=digest(p):raise Blocked('Fresh image provenance changed')
   if 'sha256' not in provenance:write(sidecar,{**provenance,'sha256':sha})
   # All contextual Ram-shrine/service scenes preserve the narrative. Canonical
   # near-edge crown is always full-art fit; no missing pixels are invented.
   preserve=n not in (3,7,8)
   scene={**by[n],'image':path,'prompt':by[n]['prompt'],'duration':12,
    'narrative_section':section,'section_start':start,'section_end':end,
    'portrait_preserve_full_frame':preserve,'visual_story_role':m['sections'][section]['name']}
   scenes.append(scene);annotations.append({'image':path,'image_sha256':digest(p),'head_bounds':HEADS[n],
    'preserve_full_frame':preserve,'review':'Codex actual contact-sheet inspection; repaired17/23 additionally full-image inspected',
    'anatomy_scope':'Visible anatomy plausible; hidden fingers/limbs not independently certified'})
 m.update(scenes=scenes,visual_consistency_bible=brief['bible'],word_highlighter_required=True,
  safe_landscape_deity_camera=True,devotional_overlay_policy='scene-rich-v1',reviewed_short_windows=shorts)
 write(root/'mission.json',m)
 write(root/'reviews/portrait-framing.json',{'reviewer':'Codex agent visual inspection','images':annotations,
  'source_crown_limitations':'Canonical/source02 have modest topmargin; preservewholeart anddo notzoomintotop',
  'scope':'Visible framing/anatomy contact-sheet technical review; no phonetic or owner image approval claim'})
 write(root/'qa/hanuman-final-visual-review.json',{'status':'TECHNICAL_REVIEW_READY','images':annotations,
  'rejected_preserved':['images-hanuman-v1/scene-17.png','images-hanuman-v1/scene-23.png'],
  'repair_reason':'Generator invented unrequested water-rescue; replacementv2 quietprayer scenes inspected',
  'actual_distinct_source_hashes':len({a['image_sha256'] for a in annotations}),
  'scene_overlays':[{'id':s['id'],**spec(scene_context(s,m))} for s in scenes]})
 write(root/'review-package/thumbnail-brief.json',{'art':'images-hanuman-v1/thumbnail-story-v2.png',
  'title_lines':['राम से','मिला दो'],'subtitle':'हनुमान भजन','hooks':['राम से मिला दो'],
  'composition_family':'foreground_detail_story','story_moments':['Large Hanuman face and joined hands at left turn toward a separate Rama shrine in center; clean sapphire rightcopylane'],
  'layout':'Large deterministic boldHindiRIGHT; both deityfacesclear; fullcrownfinial preserved'})
 metadata=read(root/'review-package/original-hanuman-bhajan/ares-metadata-brief.json')
 metadata['reviewed_copy_path']='review-package/original-hanuman-bhajan/ares-measured-copy.json'
 write(root/'review-package/metadata-brief.json',metadata)
 return {'status':'HANUMAN24_REVIEWED_ASSETS_ADOPTED','scene_count':24,'audio_sha256':digest(audio),
  'raw_transcript_unchanged':True,'new_provider_requests':0,'shorts_gate':'OWNER_DIRECTED_SAME_SOURCE_CADENCE_EXCEPTION_NOT_GLOBAL_V3_PASS'}
