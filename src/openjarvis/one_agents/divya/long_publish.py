"""Exact owner-authorized long-only upload/publication; Shorts are never targets."""
from pathlib import Path
from datetime import datetime,timezone
from .core import read,write,digest,fingerprint,Blocked
from .floor12 import CHANNEL
from .private_readback import verify_snippet


def authorization(root):
 p=root/'reviews/long-public-owner-authorization.json';a=read(p);package=read(root/'publishing/package.json')
 mode=a.get('authorization_mode')
 if mode is None:
  if a.get('authorization_reference')!='Long form ko final kardo and live kardo':raise Blocked('Exact owner long-only authorization required')
 elif mode=='owner_upload_according_to_strategy':
  mission=read(root/'mission.json')
  if (a.get('public_intent_basis')!='current_upload_request_plus_standing_public_strategy'
      or a.get('scope')!='long_only' or not str(a.get('authorization_reference') or '').strip()
      or a.get('mission_id')!=mission.get('mission_id') or not mission.get('mission_id')
      or not str(a.get('root') or '').strip() or Path(a['root']).resolve()!=root.resolve()
      or mission.get('brand')!='shloka_by_shloka' or mission.get('channel_id')!=CHANNEL):
   raise Blocked('Current episode long-only strategy authorization scope changed')
 else:raise Blocked('Unsupported long-only owner authorization mode')
 # Shorts=False describes this operation's scope, never an assertion that the
 # owner denied separate Shorts publication authorized through its own route.
 if a.get('channel_id')!=CHANNEL or a.get('reviewer')!='Owner' or a.get('long_upload_authorized') is not True or a.get('long_public_authorized') is not True or a.get('shorts_upload_authorized') is not False or a.get('shorts_public_authorized') is not False:raise Blocked('Exact owner long-only authorization required')
 if a.get('package_sha256')!=digest(root/'publishing/package.json') or a.get('outputs')!=package['outputs'] or len(package['outputs'])!=8:raise Blocked('Owner package binding changed')
 if any(digest(root/path)!=sha for path,sha in package['outputs'].items()):raise Blocked('Authorized output changed')
 for key,path in [('master_sha256','edit/unbranded/master.mp4'),('thumbnail_sha256','publishing/thumbnails/thumbnail-golden-blue-v2.jpg'),('seo_sha256','publishing/seo.json')]:
  if a.get(key)!=digest(root/path):raise Blocked('Owner long media/SEO binding changed')
 handoff=root/a.get('handoff_path','runtime/ganesh-production-final-handoff.json')
 if not handoff.resolve().is_relative_to(root.resolve()) or a.get('handoff_sha256')!=digest(handoff):raise Blocked('Owner handoff binding changed')
 return digest(p)


def _target(root):
 receipt=read(root/'publishing/private-upload-long-receipt.json');items=receipt.get('items') or []
 if receipt.get('status')!='UPLOADED_PRIVATE' or len(items)!=1 or items[0].get('id')!='long' or receipt.get('channel_id')!=CHANNEL:raise Blocked('Only one verified long upload may be targeted')
 expected=read(root/'publishing/upload-long.json');item=items[0];seo=read(root/'publishing/seo.json')
 if (expected.get('channel_id')!=CHANNEL or expected.get('content_format')!='long_form' or expected.get('recommended_title')!=seo['title'] or expected.get('description')!=seo['description'] or set(expected.get('tags') or [])!=set(seo['tags'])):raise Blocked('Long upload body differs from current owner-bound SEO')
 if item['master_sha256']!=digest(root/'edit/unbranded/master.mp4') or Path(expected['master']).resolve()!=(root/'edit/unbranded/master.mp4').resolve():raise Blocked('Long target media changed')
 return item,expected


def _inspect(root,module,access,scopes,channel,privacy):
 if channel.get('id')!=CHANNEL or 'https://www.googleapis.com/auth/youtube.force-ssl' not in scopes:raise Blocked('Authorized long publishing channel/scope required')
 item,expected=_target(root);vid=item['video_id'];ledger=module.ledger_load().get(item['master_sha256']) or {}
 if ledger.get('video_id')!=vid or ledger.get('thumbnail_set') is not True or not ledger.get('caption_hi'):raise Blocked('Long ledger/caption/thumbnail acknowledgement required')
 auth={'Authorization':'Bearer '+access};data=module._json('https://www.googleapis.com/youtube/v3/videos?part=snippet,status,processingDetails&id='+vid,headers=auth);videos=data.get('items') or []
 if len(videos)!=1 or videos[0].get('id')!=vid:raise Blocked('Exact long video missing')
 actual=videos[0];verify_snippet(actual,expected,privacy)
 if actual.get('processingDetails',{}).get('processingStatus')!='succeeded' or actual['status'].get('publishAt'):raise Blocked('Long must finish processing and remain unscheduled')
 captions=module._json('https://www.googleapis.com/youtube/v3/captions?part=snippet&videoId='+vid,headers=auth).get('items') or []
 hindi=[c for c in captions if c.get('snippet',{}).get('videoId')==vid and c['snippet'].get('language')=='hi' and c['snippet'].get('status')=='serving']
 if not hindi:raise Blocked('Actual serving Hindi caption evidence required')
 if isinstance(ledger['caption_hi'],str) and not any(c.get('id')==ledger['caption_hi'] for c in hindi):raise Blocked('Hindi caption differs from uploaded ledger')
 return item,expected,actual,auth,{'hindi_caption_serving':True,'caption_ids':[c['id'] for c in hindi]}


def _remote_visual(root,vid):
 rb=read(root/'publishing/private-upload-long-readback.json');rows=rb.get('items') or []
 if len(rows)!=1 or rows[0].get('video_id')!=vid or not rows[0].get('thumbnail_upload_ack'):raise Blocked('Long private CDN readback required')
 row=rows[0]
 if row.get('upload_body_sha256')!=digest(root/'publishing/upload-long.json'):raise Blocked('Long CDN readback metadata binding changed')
 review=read(root/'reviews/long-remote-thumbnail.json')
 if review.get('approved') is not True or review.get('video_id')!=vid or review.get('remote_thumbnail_sha256')!=row['remote_thumbnail_sha256'] or digest(Path(row['remote_thumbnail_path']))!=row['remote_thumbnail_sha256'] or review.get('local_thumbnail_sha256')!=digest(root/'publishing/thumbnails/thumbnail-golden-blue-v2.jpg'):raise Blocked('Exact CDN thumbnail visual review required before public release')
 return row['remote_thumbnail_sha256']


def run(root,payload):
 root=Path(root);phase=payload.get('phase')
 if phase not in ('upload','verify_private','release','verify_public'):raise Blocked('Unsupported long-only publishing phase')
 from .publishing import client,upload_private,require_continuous_lyrics_release,require_subscribe_cta
 from .private_readback import verify
 from .release_quality import require_no_hold
 from filelock import FileLock
 with FileLock(str(root/'runtime/long-publish.lock'),timeout=0):
  owner_sha=authorization(root);require_no_hold(root);require_continuous_lyrics_release(root);require_subscribe_cta(root/'edit/unbranded/master.mp4')
  if phase=='upload':return upload_private(root,private_upload_authorized=True,output_role='long')
  if phase=='verify_private':
   result=verify(root,expected_privacy='private',output_role='long');module,access,scopes,channel=client(root);item,expected,actual,auth,caption=_inspect(root,module,access,scopes,channel,'private');write(root/'publishing/private-long-delivery-readiness.json',{'status':'PRIVATE_LONG_METADATA_PROCESSING_CAPTIONS_VERIFIED','video_id':item['video_id'],**caption,'owner_authorization_sha256':owner_sha});return result
  module,access,scopes,channel=client(root);item,expected=_target(root);vid=item['video_id'];receipt=root/'publishing/public-release-long-receipt.json';state=read(receipt) if receipt.exists() else {'owner':'ECHO','channel_id':CHANNEL,'video_id':vid,'owner_authorization_sha256':owner_sha,'master_sha256':item['master_sha256'],'shorts_modified':False}
  if state.get('video_id')!=vid or state.get('owner_authorization_sha256')!=owner_sha or state.get('master_sha256')!=item['master_sha256']:raise Blocked('Long release operation binding changed')
  # A fresh GET determines whether a prior uncertain PUT succeeded. Never retry it.
  video=module._own_video(access,vid);privacy=video.get('status',{}).get('privacyStatus')
  if privacy not in ('private','public'):raise Blocked('Unexpected long visibility')
  item,expected,actual,auth,caption=_inspect(root,module,access,scopes,channel,privacy)
  remote_sha=_remote_visual(root,vid)
  if phase=='release' and privacy=='private':
   if state.get('publish_intent_utc'):raise Blocked('Uncertain prior long-public outcome; do not repeat mutation')
   state.update(publish_intent_utc=datetime.now(timezone.utc).isoformat(),status='PUBLISHING_LONG_ONLY');write(receipt,state)
   mutable={k:actual['status'][k] for k in ('license','embeddable','publicStatsViewable','selfDeclaredMadeForKids','containsSyntheticMedia') if k in actual['status']};mutable['privacyStatus']='public'
   module._json('https://www.googleapis.com/youtube/v3/videos?part=status',headers=auth,method='PUT',data={'id':vid,'status':mutable})
   item,expected,actual,auth,caption=_inspect(root,module,access,scopes,channel,'public');privacy='public'
  if privacy!='public' or not state.get('publish_intent_utc'):raise Blocked('No verified long-only public publication')
  state.update(status='PUBLISHED_LONG_PUBLIC',published=True,uploaded=True,items=[{'id':'long','video_id':vid,'visibility':'public','master_sha256':item['master_sha256'],'channel_id':CHANNEL}],remote_thumbnail_sha256=remote_sha,hindi_caption_serving=True,independent_phonetic_certification=False,checked_at_utc=datetime.now(timezone.utc).isoformat(),url='https://youtu.be/'+vid);write(receipt,state)
  if phase=='verify_public':
   result=verify(root,expected_privacy='public',output_role='long');write(root/'publishing/long-only-delivery-receipt.json',{**state,'remote_readback_status':result['status'],'shorts_uploaded':False,'shorts_published':False});return result
  return state
