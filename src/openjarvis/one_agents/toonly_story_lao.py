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
  if b['phase']=='final_audio' and not re.fullmatch('[a-fA-F0-9]{64}',b.get('approved_audio_sha256','')):raise ValueError('Final timing needs actual approved audio hash')
 return mode

def prompt(b):
 mode=validate(b)
 base='''Act as preschool Hindi nursery-rhyme story director for ages2-5. Author ORIGINAL simple connected story grounded in the actual supplied words/cues, child viewpoint, clear goal/cause/reaction/payoff and gentle recognizable actions. Avoid abstract difficult moral puzzles. Do not copy CoComelon characters/art. Owner2-3second meaningful visual-development target is not an officialCoComelon rule. Every beat needs purposeful action, gaze/reaction, dimensional prop interaction, motivated camera/dolly/angle or parallax with consistent geography; no random unrelated sets or static bobbing. Use the episode hero named in INPUT. Only for SHORT, that hero leads and no ToonlyMoonly appear; supporting characters only if cue needed. Species-specific movement and safety follow that actual hero and source words; only a fish episode needs its fish to remain in water. For LONG_FORM, ToonlyMoonly V6 support the actual episode story when motivated. Distinct workflows: SHORT exactselected library audio and cue locks first, then story/timedplan; LONG_FORM concept plus simple rhyming Hindi age2-5lyrics and story co-develop, owner approval, SUNO generates two versions one approved download within shared quota, actual approvedaudio locks final timing. Never claim final timedstory before realaudio. No asset production/render/upload/publication. Use CoComelon-style preschool engagement as a high-level reference only. Narration: mime verbs and follow nouns with gaze. Counting: one distinct gesture per number. Percussion: prepare, contact on accent, settle. Call-response: leave a listening gap. Lullaby: gentle breath and small changes. Bridges: travel along established paths. No random spins, arbitrary set swaps, teleportation, repeated idle dance or static duet. No new lyrics or story changes on final_audio. Return compact JSON only then ===END===. Include title,synopsis_hi,story_hi,goal,cause,reaction,payoff,mode,phase,uncertainties and asset_manifest array. Each asset object has id (short ASCII),kind (hero/character/prop/environment),source (generate_meshy ONLY for a new hero, original_blender for every other new character, prop and environment kit, reuse_verified_meshy only with verified input records, reuse_approved_v6 only for exact ids toonly and moonly),style,scale,materials,pivot,rig,interactions,meshy_prompt,acceptance (all strings, prompt empty for V6 and original_blender). Cover everything visible. Never invent evidence. No placeholder assets. '''
 if b.get('phase')=='concept_lyrics':
  return base+' Include original lyrics_hi and preliminary director_cut, no final timestamps. INPUT '+json.dumps(b,ensure_ascii=False)
 for _,x,y in slots(b):
  from openjarvis.one_agents.toonly_director import cues
  cues(b,x,y)
 return base+''' Director Cut: return shots as compact ARRAYS in exact order [slot_number,[visible asset ids],goal,anticipation,action,reaction,contact,path,gaze,expression,camera,angle,target,continuity]. All 12 direction fields are short concrete English strings (2-5 words each). Path includes entry/exit or retained position, name movers. Camera motivated by action. Each slot inherits exact lyrics/music and timing by index from slots_ms, no skipped slots. Append a 15th string giving a concrete readability justification for each slot outside 2000–3000 ms. Use lowercase toonly and moonly as character ids only. Require hero and environment. Use strings even for acceptance and rig. Describe all entrance/exit marks within path. Use the environment id in every shot. No prose outside JSON. INPUT '''+json.dumps(dict(b,slots_ms=slots(b)),ensure_ascii=False)

from openjarvis.one_agents.toonly_director import slots

def story(brief,output):
 b=json.loads(Path(brief).read_text(encoding='utf-8-sig'));b.setdefault('asset_policy','hero_meshy');p=prompt(b)
 out=Path(output)
 if (out/'receipt.json').exists():raise FileExistsError('Preserve previous job evidence. Use a fresh output directory.')
 out.mkdir(exist_ok=True,parents=True)
 (out/'input.json').write_text(json.dumps(b,ensure_ascii=False,indent=2),encoding='utf8')
 (out/'prompt.txt').write_text(p,encoding='utf8')
 steps=LOGIN+[{'action':'ask_chatgpt','args':{'prompt':p,'timeout_ms':600000,'settle_ms':4000,'expected_markers':['===END==='],'as':'story'}},{'action':'save_tracker','args':{'filename':'toonly_story','data':[{'output':'{{story}}'}]}}]
 job,status=run_steps('toonly-story-'+b['mode'],steps,max_wait=900,poll=15)
 receipt={'lao_job':job,'status':status,'input_sha256':hashlib.sha256((out/'input.json').read_bytes()).hexdigest(),'backend':'existing_toonly_lao_robot','owner_review_required':True}
 (out/'receipt.json').write_text(json.dumps(receipt,indent=2),encoding='utf8')
 found=_artifact(job,'toonly_story.json')
 if status!='Successful' or not found:raise RuntimeError('LAO story '+job+' ended '+status+'; output artifact '+('found' if found else 'missing'))
 text=str(json.loads(found.read_text(encoding='utf-8-sig'))[0]['output'])
 (out/'response.txt').write_text(text,encoding='utf8')
 body=text.split('===END===')[0].strip();body=re.sub(r'^```(?:json)?\s*|\s*```$','',body)
 data=json.loads(body)
 for key in ('synopsis_hi','story_hi','goal','cause','reaction','payoff'):
  if not data.get(key):raise ValueError('LAO story missing '+key)
 from openjarvis.one_agents.toonly_director import deliver
 deliver(b,data,out,slots(b) if b.get('phase')!='concept_lyrics' else [])
 (out/'story.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
 return out/'story.json'
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('brief',type=Path);p.add_argument('output',type=Path);a=p.parse_args();print(story(a.brief,a.output))
