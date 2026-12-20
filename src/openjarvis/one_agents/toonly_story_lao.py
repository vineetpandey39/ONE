"""Actual LAO story direction via the existing authenticated Toonly robot service."""
import argparse,hashlib,json,re
from pathlib import Path
from openjarvis.one_agents.toonly_lao import LOGIN,run_steps,_artifact

def validate(b):
 mode=b.get('mode')
 if mode not in ('short','long_form'):raise ValueError('Choose short or long_form')
 if mode=='short':
  for k in ('title','artist','recording_id','offset_ms','duration_ms','cues'):
   if k not in b:raise ValueError('Lock exact library recording and timestamped cues: '+k)
  if not isinstance(b['cues'],list) or not b['cues']:raise ValueError('Cue evidence required')
  if type(b['offset_ms']) is not int or b['offset_ms']<0 or type(b['duration_ms']) is not int or not 0<b['duration_ms']<=180000:raise ValueError('Invalid clip interval')
  for cue in b['cues']:
   interval=cue.get('clip_ms',[])
   if len(interval)!=2 or any(type(t) is not int for t in interval) or not 0<=interval[0]<interval[1]<=b['duration_ms']:raise ValueError('Cue outside selected clip')
 else:
  if b.get('phase') not in ('concept_lyrics','final_audio'):raise ValueError('Long-form phase required')
  if b['phase']=='final_audio' and not b.get('approved_audio_sha256'):raise ValueError('Final timing needs actual approved audio hash')
 return mode

def prompt(b):
 mode=validate(b)
 return '''Act as preschool Hindi nursery-rhyme story director for ages2-5. Author ORIGINAL simple connected story grounded in the actual supplied words/cues, child viewpoint, clear goal/cause/reaction/payoff and gentle recognizable actions. Avoid abstract difficult moral puzzles. Do not copy CoComelon characters/art. Owner2-3second meaningful visual-development target is not an officialCoComelon rule. Every beat needs purposeful action, gaze/reaction, dimensional prop interaction, motivated camera/dolly/angle or parallax with consistent geography; no random unrelated sets or static bobbing. Use the episode hero named in INPUT. Only for SHORT, that hero leads and no ToonlyMoonly appear; supporting characters only if cue needed. Species-specific movement and safety follow that actual hero and source words; only a fish episode needs its fish to remain in water. For LONG_FORM, ToonlyMoonly V6 support the actual episode story when motivated. Distinct workflows: SHORT exactselected library audio and cue locks first, then story/timedplan; LONG_FORM concept plus simple rhyming Hindi age2-5lyrics and story co-develop, owner approval, SUNO generates two versions one approved download within shared quota, actual approvedaudio locks final timing. Never claim final timedstory before realaudio. No asset production/render/upload/publication. Return one JSON object then ===END=== with schema {title,synopsis_hi,story_hi,goal,cause,reaction,payoff,mode,phase,shots:[{start_ms,end_ms,cue,action,reaction,asset,camera,continuity}],uncertainties}. For SHORT supply20-30beats covering entireselectedduration continuously, simple Hindi story, exact locked cues remainunaltered. Provide new thoughtful story, not merely extra cuts added to oldreedbell. Final ownerstoryreview required before scene/assets/render. INPUT:\n'''+json.dumps(b,ensure_ascii=False)

def story(brief,output):
 b=json.loads(Path(brief).read_text(encoding='utf-8-sig'));p=prompt(b)
 out=Path(output);out.mkdir(exist_ok=True,parents=True)
 (out/'input.json').write_text(json.dumps(b,ensure_ascii=False,indent=2),encoding='utf8')
 (out/'prompt.txt').write_text(p,encoding='utf8')
 steps=LOGIN+[{'action':'ask_chatgpt','args':{'prompt':p,'timeout_ms':240000,'settle_ms':4000,'expected_markers':['===END==='],'as':'story'}},{'action':'save_tracker','args':{'filename':'toonly_story','data':[{'output':'{{story}}'}]}}]
 job,status=run_steps('toonly-story-'+b['mode'],steps,max_wait=900,poll=15)
 receipt={'lao_job':job,'status':status,'input_sha256':hashlib.sha256((out/'input.json').read_bytes()).hexdigest(),'backend':'existing_toonly_lao_robot','owner_review_required':True}
 (out/'receipt.json').write_text(json.dumps(receipt,indent=2),encoding='utf8')
 found=_artifact(job,'toonly_story.json')
 if status!='Successful' or not found:raise RuntimeError('LAO story '+job+' ended '+status+'; output artifact '+('found' if found else 'missing'))
 text=str(json.loads(found.read_text(encoding='utf-8-sig'))[0]['output'])
 (out/'response.txt').write_text(text,encoding='utf8')
 body=text.split('===END===')[0].strip();body=re.sub(r'^```(?:json)?\s*|\s*```$','',body)
 data=json.loads(body)
 for key in ('synopsis_hi','story_hi','goal','cause','reaction','payoff','shots'):
  if not data.get(key):raise ValueError('LAO story missing '+key)
 if b['mode']=='short':
  cursor=0
  if not 20<=len(data['shots'])<=30:raise ValueError('Require20-30purposefulbeats')
  for shot in data['shots']:
   span=shot['end_ms']-cursor
   if shot['start_ms']!=cursor or not 0<span<=3500:raise ValueError('Discontinuous or longshot')
   if not 2000<=span<=3000 and not shot.get('motivated_hold'):raise ValueError('Off-target duration needs motivated_hold explanation')
   for key in ('cue','action','reaction','asset','camera','continuity'):
    if not isinstance(shot.get(key),str) or not shot[key].strip():raise ValueError('Missing story shot '+key)
   cursor=shot['end_ms']
  if cursor!=b['duration_ms']:raise ValueError('Storydurationmismatch')
 (out/'story.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
 return out/'story.json'
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('brief',type=Path);p.add_argument('output',type=Path);a=p.parse_args();print(story(a.brief,a.output))
