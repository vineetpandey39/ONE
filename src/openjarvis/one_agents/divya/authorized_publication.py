"""Owner-bound fixed delivery graph through existing role-scoped ECHO guards."""
from pathlib import Path
from .core import read,write,digest,Blocked
from .production_continuation import advance

def initialize(root,payload,enqueue,get_job):
 root=Path(root).resolve();authpath=(root/payload.get('authorization_path','runtime/owner-publication-authorization.json')).resolve()
 if not authpath.is_relative_to(root):raise Blocked('Owner authorization outside current mission')
 auth=read(authpath);pack=read(root/'publishing/package.json');mission=read(root/'mission.json')
 if (auth.get('reviewer')!='Owner' or auth.get('root')!=str(root) or auth.get('mission_id')!=mission['mission_id'] or auth.get('channel_id')!=mission['channel_id'] or not auth.get('authorization_reference') or auth.get('all_three_upload_authorized') is not True or auth.get('long_public_authorized') is not True or auth.get('shorts_public_authorized') is not True or auth.get('shorts_gap_minutes')!=15 or auth.get('package_sha256')!=digest(root/'publishing/package.json') or auth.get('outputs')!=pack['outputs']):raise Blocked('Exact owner current-episode upload/public/gap authorization required')
 if payload.get('authorization_sha256',digest(authpath))!=digest(authpath):raise Blocked('Owner authorization changed')
 if len(pack['outputs'])!=8 or any(digest(root/name)!=h for name,h in pack['outputs'].items()):raise Blocked('Authorized sealed package changed')
 bindings={**pack['outputs'],str(authpath.relative_to(root)):digest(authpath)}
 steps=[{'action':'long_publish','payload':{'phase':'upload'}},{'action':'private_upload','payload':{'output_role':'shorts','private_upload_authorized':True}},{'action':'long_publish','payload':{'phase':'verify_private'},'wait_for_server':'long'},{'action':'verify_private_uploads','payload':{'output_role':'shorts'},'wait_for_server':'shorts'},{'action':'review_remote_thumbnail','payload':{'role':'long'}},{'action':'review_remote_thumbnail','payload':{'role':'shorts'}},{'action':'long_publish','payload':{'phase':'release'},'wait_for':[{'path':'reviews/long-remote-thumbnail.json','approved':True},{'path':'reviews/shorts-remote-thumbnail-technical.json','approved':True}]},{'action':'long_publish','payload':{'phase':'verify_public'}},{'action':'shorts_release_schedule','payload':{'profile':'standing_new_episode','gap_minutes':15}},{'action':'authorized_publication_finalize','payload':{'authorization_path':str(authpath.relative_to(root))}}]
 for step in steps:step['bindings']=bindings
 packet=root/'runtime/production-stage-admissions.json';value={'approved':True,'reviewer':'Owner authorization validated by ECHO','mission_id':mission['mission_id'],'root':str(root),'owner_authorization_sha256':digest(authpath),'owner_authorization_path':str(authpath.relative_to(root)),'scope':'OWNER_AUTHORIZED_CURRENT_PUBLICATION_ONLY','steps':steps}
 seed=payload.get('existing_long_upload_head')
 if seed:
  task=__import__('json').loads(get_job(seed)['task'])
  if task.get('root')!=str(root) or task.get('channel_id')!=auth['channel_id'] or task.get('mission_id')!=mission['mission_id'] or task.get('action')!='long_publish' or task.get('phase')!='upload':raise Blocked('Existing upload seed belongs to another operation')
 if packet.exists():
  if read(packet)!=value:raise Blocked('Existing stage packet differs; reconcile without duplicate mutation')
 else:write(packet,value)
 statepath=root/'runtime/production-continuation.json'
 if seed and not statepath.exists():
  task=__import__('json').loads(get_job(seed)['task'])
  if task.get('root')!=str(root) or task.get('action')!='long_publish' or task.get('phase')!='upload':raise Blocked('Existing upload seed belongs to another operation')
  write(statepath,{'admission_sha256':digest(packet),'steps':{'0':{'head':seed,'status':'QUEUED'}},'seed_scope':'Existing exact current-episode Long upload; uploader ledger remains authoritative'})
 return {'status':'AUTHORIZED_PUBLICATION_GRAPH_ADMITTED','packet_sha256':digest(packet),'owner_authorization_sha256':digest(authpath),'mutations_performed_by_initializer':0,'native_gap_minutes':15,'automatic_worker_continuation':True}


def finalize(root,payload):
 root=Path(root);auth=read(root/payload['authorization_path']);pack=read(root/'publishing/package.json')
 if auth['package_sha256']!=digest(root/'publishing/package.json') or auth['outputs']!=pack['outputs']:raise Blocked('Published package differs from owner scope')
 long=read(root/'publishing/public-release-long-receipt.json');pair=read(root/'publishing/shorts-standing-release-receipt.json')
 if long.get('status')!='PUBLISHED_LONG_PUBLIC' or pair.get('status') not in ('FIRST_SHORT_PUBLIC_SECOND_NATIVE_SCHEDULE_VERIFIED','BOTH_SHORTS_PUBLIC_VERIFIED') or pair.get('gap_minutes')!=15:raise Blocked('Actual Long/public Short/native schedule readbacks required')
 ids=[long['video_id'],pair['short1']['video_id'],pair['short2']['video_id']]
 if len(set(ids))!=3:raise Blocked('Three distinct current video IDs required')
 result={'status':'OWNER_AUTHORIZED_LONG_SHORT1_PUBLIC_SHORT2_NATIVE_GAP_VERIFIED','owner_authorization_sha256':digest(root/payload['authorization_path']),'package_sha256':digest(root/'publishing/package.json'),'channel_id':pack['channel_id'],'long':{'video_id':ids[0],'url':'https://youtu.be/'+ids[0],'visibility':'public'},'short1':{**pair['short1'],'url':'https://youtu.be/'+ids[1]},'short2':{**pair['short2'],'url':'https://youtu.be/'+ids[2]},'gap_minutes':15,'long_readback_sha256':digest(root/'publishing/public-release-long-receipt.json'),'pair_native_schedule_sha256':digest(root/'publishing/shorts-standing-release-receipt.json'),'uploaded':True,'published':True,'no_local_timer_used':True}
 write(root/'publishing/authorized-publication-receipt.json',result);return result


def admitted_current_publication(root):
 root=Path(root);packet=root/'runtime/production-stage-admissions.json'
 if not packet.exists():return False
 value=read(packet)
 if value.get('scope')!='OWNER_AUTHORIZED_CURRENT_PUBLICATION_ONLY':return False
 authpath=(root/value.get('owner_authorization_path','')).resolve()
 if not authpath.is_relative_to(root.resolve()) or not authpath.is_file() or digest(authpath)!=value.get('owner_authorization_sha256'):return False
 auth=read(authpath)
 return auth.get('root')==str(root.resolve()) and auth.get('mission_id')==read(root/'mission.json').get('mission_id') and auth.get('package_sha256')==digest(root/'publishing/package.json')
