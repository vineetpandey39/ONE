"""Declared semantic thumbnail diversity, bound to reviewed source artifacts.

This checks manual feature labels, not audience CTR or automated visual identity.
"""
from pathlib import Path
import re
from .core import read,write,digest,fingerprint,Blocked
VERSION='divya-semantic-thumbnail-freshness-v1'
DIMENSIONS=('camera','deity_position','story_action','story_prop','copy_zone','palette','layout')

def _path(root,value):
 p=Path(value);return p if p.is_absolute() else root/p

def _features(value):
 if not isinstance(value,dict) or any(not isinstance(value.get(k),str) or not value[k].strip() for k in DIMENSIONS):raise Blocked('Complete declared semantic thumbnail features required')
 return {k:re.sub(r'\s+','_',value[k].strip().casefold()) for k in DIMENSIONS}

def assess(root,brief,phase="candidate"):
 root=Path(root);stage=phase;report={'version':VERSION,'brief_sha256':fingerprint(brief),'stage':stage,'method':'Manual declared semantic features; deterministic label comparison, not image recognition or CTR prediction','automated_visual_certification':False,'ctr_guarantee':False}
 target=root/f'qa/thumbnail-freshness-{fingerprint(brief)[:16]}.json'
 try:
  if stage not in ('brief','candidate'):raise Blocked('Explicit brief or candidate freshness stage required')
  features=_features(brief.get('semantic_features'));ev=brief.get('semantic_features_evidence') or {}
  if not all(str(ev.get(k) or '').strip() for k in ('art_path','art_sha256','reviewer','review_reference')):raise Blocked('Source-bound manual feature evidence required')
  art=_path(root,ev['art_path'])
  if not art.is_file() or digest(art)!=ev['art_sha256']:raise Blocked('Candidate/reference artwork changed')
  if stage=='candidate' and ev.get('visual_review_approved') is not True:raise Blocked('Candidate requires actual manual semantic visual review')
  if stage=='brief' and ev.get('features_are_proposed') is not True:raise Blocked('Brief features must be honestly marked proposed')
  hp=_path(root,brief.get('freshness_history_path','qa/thumbnail-semantic-history.json'));history=read(hp);recent=history.get('recent') or []
  if len(recent)<5:raise Blocked('Five recent reviewed thumbnail descriptors required')
  rows=[]
  for old in recent[:5]:
   previous=_features(old.get('features'));prior=_path(root,old['art_path'])
   if not old.get('reviewer') or not old.get('review_reference') or not prior.is_file() or digest(prior)!=old.get('art_sha256'):raise Blocked('Recent semantic history source/evidence stale')
   changed=[k for k in DIMENSIONS if previous[k]!=features[k]]
   ok=len(changed)>=3 and ('story_action' in changed or 'camera' in changed)
   rows.append({'mission_id':old.get('mission_id'),'art_sha256':old['art_sha256'],'changed_dimensions':changed,'eligible':ok})
  report.update(features=features,art_sha256=ev['art_sha256'],history_sha256=digest(hp),comparisons=rows,manual_candidate_review=stage=='candidate',status='DECLARED_FEATURE_FRESHNESS_PASS' if all(x['eligible'] for x in rows) else 'REPEATED_SEMANTIC_COMPOSITION_REVIEW_REQUIRED',requires_generated_image_review=stage=='brief')
  write(target,report)
  if not all(x['eligible'] for x in rows):raise Blocked('Thumbnail repeats recent semantic composition; change at least3 dimensions including camera or story action')
  return {**report,'receipt_path':str(target)}
 except (Blocked,KeyError,FileNotFoundError) as exc:
  report.update(status='FRESHNESS_REVIEW_REQUIRED',reason=str(exc));write(target,report)
  if isinstance(exc,Blocked):raise
  raise Blocked('Thumbnail freshness evidence missing or malformed') from exc
