"""Explicit current-owner lyrics approval; no listening or paid-account claims."""
from pathlib import Path
from .core import read,write,digest,fingerprint,Blocked,mission_lock

def approve(root,payload):
 from .worker import lyrics_binding
 root=Path(root).resolve()
 with mission_lock(root):
  m=read(root/'mission.json');preview=root/'review-package/lyrics-preview.txt'
  if payload.get('owner_lyrics_approved') is not True or not payload.get('authorization_reference') or payload.get('preview_sha256')!=digest(preview) or payload.get('lyrics_binding_sha256')!=fingerprint(lyrics_binding(m)):
   raise Blocked('Exact owner-approved current lyrics and preview required')
  if m.get('composition_type')!='original_bhajan':raise Blocked('Original lyrics intake only')
  review={'approved':True,'reviewer':'Owner','authorization_reference':payload['authorization_reference'],'binding_sha256':fingerprint(lyrics_binding(m)),'preview_sha256':digest(preview),'scope':'Approved authored lyrics and pronunciation plan; NOT recorded singing approval','text_accuracy_checked':True,'source_rights_checked':True,'pronunciation_plan_checked':True,'owner_listening_approved':False}
  p=root/'reviews/lyrics.json'
  if p.exists() and read(p)!=review:raise Blocked('Existing different review requires reconciliation')
  write(p,review)
  return {'status':'OWNER_LYRICS_APPROVED_AUDIO_LISTENING_PENDING','review_sha256':digest(p),'paid_attempts':0}
