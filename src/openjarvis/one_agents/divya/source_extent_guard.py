"""Source-observed essential prop/body containment; never encoded QA approval."""
import math
from pathlib import Path
from .core import read,digest,artifact,Blocked

def observed_fullframe_sources(root,mission):
 root=Path(root);path=root/'qa/landscape-essential-extent-observations.json'
 if not path.exists():return {}
 report=read(path)
 if not str(report.get('reviewer') or '').strip() or not str(report.get('scope') or '').strip():raise Blocked('Actual source containment reviewer/scope required')
 if report.get('owner_approval_claimed') is True or report.get('model_approval_claimed') is True or report.get('actual_camera_consumption_verified') is True:raise Blocked('Source-only extent observation cannot claim model/Owner/encoded approval')
 rows=report.get('rows')
 if not isinstance(rows,list):raise Blocked('Explicit containment rows required')
 scenes={s['id']:s for s in mission['scenes']};out={}
 for row in rows:
  scene_id=row.get('scene_id')
  if scene_id not in scenes or scene_id in out:raise Blocked('Unknown/duplicate essential-extent scene ID')
  if row.get('image')!=scenes[scene_id]['image'] or digest(artifact(root,row['image']))!=row.get('image_sha256'):raise Blocked('Essential-extent source image changed')
  zoom=row.get('landscape_max_zoom')
  if row.get('landscape_preserve_full_frame') is not True or type(zoom) not in (int,float) or zoom!=1.0 or not str(row.get('reason') or '').strip():raise Blocked('Extent override may only preserve entire source at zoom1.0 with reason')
  fraction=row.get('observed_essential_top_fraction_estimate')
  if fraction is not None and (type(fraction) not in (int,float) or not math.isfinite(fraction) or not 0<=fraction<=1):raise Blocked('Invalid observed essential extent estimate')
  if row.get('owner_approval_claimed') is True or row.get('model_approval_claimed') is True:raise Blocked('Containment row is not Owner/model approval')
  out[scene_id]={**row,'reviewer':report['reviewer'],'scope':report['scope'],'observation_receipt_sha256':digest(path),'camera_containment_requirement_only':True,'encoded_visual_qc_claimed':False}
 return out