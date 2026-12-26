"""Channel-specific metadata and export packaging; no publishing side effects."""
import math
import json
import re
from .core import read, write, digest, artifact, Blocked
from .seo_tags import valid_tags, tag_characters
from . import thumbnail_bible

_CHANNEL_VIDEOS='https://www.youtube.com/@shlokabyshloka/videos'
_SUBSCRIBE='https://www.youtube.com/@shlokabyshloka?sub_confirmation=1'
_GENERIC_DESCRIPTION_MARKERS=('हर श्लोक में भक्ति','Explore bhajans, shlokas')
_DEITY_TERMS={
    'shiva':['shiv bhajan shorts','shiva shorts','mahadev shorts','hindi bhajan shorts','शिव भजन','महादेव','भोलेनाथ','shiv song 2026','powerful shiv bhajan','peaceful shiv bhajan','lord shiva','kailash','om namah shivaya'],
    'krishna':['krishna bhajan shorts','radha krishna shorts','kanha bhajan','कृष्ण भजन','राधा कृष्ण','हरे कृष्ण','vrindavan bhajan','lord krishna'],
    'hanuman':['hanuman bhajan shorts','hanuman chalisa shorts','bajrangbali bhajan','हनुमान भजन','बजरंगबली','jai hanuman'],
    'durga':['durga bhajan shorts','mata rani shorts','devi bhajan','दुर्गा भजन','माता रानी भजन','jai mata di'],
    'tulsi-vishnu':['tulsi vivah shorts','tulsi mata bhajan','shaligram bhajan','तुलसी विवाह भजन','तुलसी मैया','शालिग्राम','dev uthani ekadashi','shri hari bhajan'],
    'vishnu':['om jai jagdish hare','om jai jagdish hare aarti','vishnu aarti','vishnu bhajan shorts','shri hari bhajan','narayan bhajan','ॐ जय जगदीश हरे','विष्णु आरती','श्री हरि','नारायण','kartik purnima aarti','dev deepawali 2026'],
    'lakshmi':['lakshmi aarti shorts','om jai lakshmi mata','laxmi ji ki aarti','माँ लक्ष्मी आरती','लक्ष्मी माता की आरती','friday aarti','mahalakshmi aarti'],
    'ganesh':['ganesh bhajan shorts','ganpati bhajan','ganesh ji ke bhajan','बुधवार गणेश भजन','गणपति भजन','ganesh song 2026','lord ganesha'],
}
_DEITY_MARKERS={
    'shiva':('shiv','shiva','mahadev','भोलेनाथ','शिव','महादेव'),
    'krishna':('krishna','radha','kanha','कृष्ण','राधा','कान्हा'),
    'hanuman':('hanuman','bajrang','हनुमान','बजरंग'),
    'durga':('durga','mata rani','दुर्गा','माता रानी'),
    'tulsi-vishnu':('tulsi','shaligram','तुलसी','शालिग्राम'),
    'vishnu':('vishnu','jagdish','narayan','विष्णु','जगदीश','नारायण'),
    'lakshmi':('lakshmi','laxmi','mahalakshmi','लक्ष्मी'),
    'ganesh':('ganesh','ganpati','ganesha','गणेश','गणपति','गजानन'),
    'surya':('surya','सूर्य'),
}

_TRADITIONAL_TYPES={'traditional_aarti','traditional_mantra','traditional_stuti',
                    'traditional_stotram','traditional_chalisa'}

def _traditional(m):
    return m.get('composition_type') in _TRADITIONAL_TYPES

def _traditional_hybrid(m):
    if m.get('composition_type')=='traditional_stotram':
        return 'Full Sanskrit Stotram with Lyrics'
    if m.get('composition_type')=='traditional_chalisa':
        return 'Full Chalisa with Lyrics'
    if m.get('composition_type')=='traditional_mantra':
        return 'Full Mantra with Lyrics'
    if m.get('composition_type')=='traditional_stuti':
        return 'Full Stuti with Lyrics'
    return 'Full Hindi Aarti with Lyrics'

def _scripture_source_text(sources):
    # New scriptural missions retain edition, locator, URL and rights as
    # structured source records. Preserve that evidence in the ARES ledger.
    return '\n'.join(json.dumps(source,ensure_ascii=False,sort_keys=True)
                      if isinstance(source,dict) else str(source) for source in sources)

def _content_safe_tags(m,tags):
    """An original Hanuman song must not be advertised as the Chalisa."""
    tags=[tag for tag in tags if str(tag).strip().casefold() not in {'shloka by','by shloka'}]
    if (str(m.get('deity') or '').casefold()=='hanuman'
            and m.get('composition_type')=='original_bhajan'):
        return [tag for tag in tags if not re.search(r'chalisa|chaalisa|चालीसा',str(tag),re.I)]
    if str(m.get('deity') or '').casefold()=='lakshmi' and m.get('composition_type')=='original_bhajan':
        return [tag for tag in tags if not re.search(r'aarti|aarati|arati|आरती|om\s+jai\s+(?:lakshmi|laxmi)\s+mata',str(tag),re.I)]
    return tags


def _section_starts(sections):
    """Keep instrumental breaths and unequal composition chunks on their plan clock."""
    starts=[];cursor=0.0
    for section in sections:
        try:
            seconds=float(section['duration'])
        except (KeyError,TypeError,ValueError) as exc:
            raise Blocked('Chapter sections require explicit durations; equal spacing is not timing evidence') from exc
        if not math.isfinite(seconds) or seconds<=0:
            raise Blocked('Chapter section duration must be finite and positive')
        starts.append(cursor)
        cursor+=seconds
    return starts


def _topic_safe_tags(m,brief,generated):
    """Keep ARES discovery coverage while removing cross-deity leakage."""
    deity=str(m.get('deity') or '').casefold()
    forbidden=tuple(marker for key,markers in _DEITY_MARKERS.items() if key!=deity for marker in markers)
    safe=[tag for tag in generated if not any(marker in str(tag).casefold() for marker in forbidden)]
    keyword=str(brief.get('keyword') or '').strip()
    display=_clean_hook(m.get('display_title') or m.get('title','').split('|',1)[0])
    additions=[keyword,display,f'{keyword} hindi',f'{keyword} lyrics',f'{keyword} morning prayer',
               'hindi devotional song','bhakti songs','morning bhajan','devotional music',
               'Shloka By Shloka','shlokabyshloka']
    additions+=list(brief.get('tags') or [])+_DEITY_TERMS.get(deity,[])
    return valid_tags(_content_safe_tags(m,additions+safe))
def _clean_hook(value):
    return re.sub(r'\s+',' ',str(value or '')).strip().rstrip('।.!? ')

def _short_hook(root,m,number):
    cues_path=root/'edit/v2/caption-cues.json'
    plan_path=root/'edit/v2/vocals-first-plan.json'
    if cues_path.exists() and plan_path.exists():
        cues=read(cues_path);cuts=read(plan_path).get('shorts',[])
        if len(cuts)>=number:
            cut=cuts[number-1]
            hooks=cut.get('hook_overlays') or []
            if hooks:return re.sub(r'\s+',' ',str(hooks[0]['text'])).strip()
            inside=[c for c in cues if float(c['start'])>=float(cut['start'])-0.05 and float(c['start'])<float(cut['end'])]
            if inside:return _clean_hook(min(inside,key=lambda c:float(c['start']))['text'])
    brief_path=root/'review-package/thumbnail-brief.json'
    if brief_path.exists():
        hooks=read(brief_path).get('hooks') or []
        if len(hooks)>=number:
            text=re.sub(r'\s+',' ',str(hooks[number-1])).strip()
            if 1<=len(text.split())<=4 and not re.search(r'\bpart\s*\d+\b',text,re.I):
                return text
    lyrics=m.get('lyrics') or []
    if lyrics:return _clean_hook(lyrics[min(number-1,len(lyrics)-1)])
    return _clean_hook(m.get('display_title') or m['title'].split('|',1)[0])

def _short_title(hook,keyword,number,deity=''):
    deity_emoji={'shiva':'🔱','krishna':'🪈','hanuman':'🚩','durga':'🔴','lakshmi':'🪷','ganesh':'🪔','tulsi-vishnu':'🪷','vishnu':'🪷'}
    emoji=deity_emoji.get(str(deity).casefold(),'✨')
    candidates=[f'{hook} {emoji} | {keyword} #Shorts',
                f'{hook} | {keyword} #Shorts',
                f'{hook} #Shorts']
    for title in candidates:
        if len(title)<=100:return title
    suffix=' #Shorts'
    return hook[:100-len(suffix)].rstrip()+suffix

def _visible_hashtags(m):
    deity=str(m.get('deity','Shiva')).casefold()
    first={'shiva':'#ShivBhajan','krishna':'#KrishnaBhajan','hanuman':'#HanumanBhajan','durga':'#DurgaBhajan','lakshmi':'#LakshmiAarti','ganesh':'#GaneshBhajan','tulsi-vishnu':'#TulsiVivah','vishnu':'#VishnuAarti'}.get(deity,'#Bhakti')
    if deity=='lakshmi' and m.get('composition_type')=='original_bhajan':first='#LakshmiBhajan'
    second={'shiva':'#Mahadev','krishna':'#RadhaKrishna','hanuman':'#Bajrangbali','durga':'#MataRani','lakshmi':'#MaaLakshmi','ganesh':'#GanpatiBappa','tulsi-vishnu':'#TulsiMata','vishnu':'#OmJaiJagdishHare'}.get(deity,'#Devotional')
    return [first,second,'#Shorts']

def _long_visible_hashtags(m):
    """Return exactly three topic-correct discovery hashtags for long-form."""
    return [*_visible_hashtags(m)[:2], '#ShlokaByShloka']

def _replace_visible_hashtag_line(description, hashtags):
    """Replace only standalone hashtag lines; preserve the ARES description."""
    import unicodedata
    def hashtag(token):
        return token.startswith('#') and len(token)>1 and all(c.isalnum() or c=='_' or unicodedata.category(c).startswith('M') for c in token[1:])
    lines=[]
    for line in str(description or '').splitlines():
        tokens=line.split()
        if tokens and all(hashtag(token) for token in tokens):
            continue
        lines.append(line)
    return '\n'.join(lines).rstrip()+'\n\n'+' '.join(hashtags)

def _reviewed_copy(root,m,brief):
    """An explicit ARES copy artifact is valid only for this audio and cut plan."""
    relative=brief.get('reviewed_copy_path')
    if not relative:return None
    from .core import fingerprint,selected_music
    path=artifact(root,relative);copy=read(path)
    if (copy.get('owner')!='ARES' or copy.get('audio_sha256')!=digest(selected_music(root))
            or copy.get('lyrics_sha256')!=fingerprint(m['lyrics'])
            or copy.get('cue_sha256')!=digest(root/'lyrics-cues.json')):
        raise Blocked('Reviewed ARES copy source audio, lyrics or cues changed')
    plan=read(root/'edit/v2/vocals-first-plan.json')
    cuts=plan.get('shorts') or [];rows=copy.get('shorts') or []
    if len(cuts)!=2 or len(rows)!=2:
        raise Blocked('Reviewed ARES copy requires exactly two measured Shorts')
    for cut,row in zip(cuts,rows):
        if (cut.get('id')!=row.get('id') or any(abs(float(cut[k])-float(row[k]))>.000001 for k in ('start','end'))
                or cut.get('hook_overlays')!=row.get('hook_overlays')):
            raise Blocked('Reviewed ARES Short copy differs from the final cut or retention hooks')
    title=str(copy.get('long_title') or '')
    if not title or len(title)>100 or re.search(r'[<>]',title):
        raise Blocked('Reviewed ARES long title is invalid')
    if not str(copy.get('reviewed_description') or '').strip():
        raise Blocked('Reviewed ARES description is missing')
    return {**copy,'artifact_sha256':digest(path)}

def _ares_long_form(root,m,brief):
    """Adapt the devotional mission to the shared ARES SEO package contract."""
    from openjarvis.one_agents import youtube_seo
    from openjarvis.one_agents.youtube_channels import SHLOKA_BY_SHLOKA
    reviewed_copy=_reviewed_copy(root,m,brief)
    display=_clean_hook(m.get('display_title') or m['title'].split('|',1)[0])
    keyword=brief['keyword'].strip()
    deity=str(m.get('deity') or 'Devotional').strip()
    deity_key=deity.casefold()
    deity_emoji={'shiva':'🔱','krishna':'🪈','hanuman':'🚩','durga':'🔴','lakshmi':'🪷','ganesh':'🪔','tulsi-vishnu':'🪷','vishnu':'🪷'}.get(deity_key,'✨')
    worship_label={'shiva':'शिव आराधना','krishna':'कृष्ण भक्ति','hanuman':'हनुमान भक्ति',
                   'durga':'माता की आराधना','lakshmi':'लक्ष्मी आरती','ganesh':'गणपति आराधना',
                   'tulsi-vishnu':'तुलसी-श्रीहरि भक्ति','vishnu':'विष्णु आरती'}.get(deity_key,'भक्ति और आराधना')
    english_hybrid={'shiva':'Peaceful Mahadev Bhajan 2026','krishna':'Peaceful Krishna Bhajan 2026',
                    'hanuman':'Powerful Hanuman Bhajan 2026','durga':'Powerful Mata Bhajan 2026',
                    'lakshmi':'Full Lakshmi Aarti with Lyrics','ganesh':'Powerful Ganesh Bhajan 2026',
                    'tulsi-vishnu':'Peaceful Tulsi Vivah Bhajan 2026','vishnu':'Full Vishnu Aarti with Lyrics'}.get(deity_key,f'Peaceful {deity} Devotional 2026')
    traditional=_traditional(m)
    year_suffix='' if re.search(r'\b20\d{2}\b',keyword) else ' 2026'
    title=(f'{display} | संपूर्ण {keyword} | Shloka By Shloka' if traditional else
           f'{display} {deity_emoji} | मन की शांति के लिए Powerful {keyword}{year_suffix}')
    if reviewed_copy:title=reviewed_copy['long_title']
    sections=m.get('sections') or []
    duration=max(1,int(m.get('requested_duration_seconds') or 480))
    cues=[];scene_blocks=[]
    for index,(section,start) in enumerate(zip(sections,_section_starts(sections))):
        seconds=int(start)
        stamp=f'{seconds//60}:{seconds%60:02d}'
        body=' '.join(section.get('lines') or [])
        cues.append(f'[{stamp} – {section.get("name","Bhajan")} ]\n{body}')
        scene_blocks.append(f'{index+1}:\npurpose: {section.get("name","Devotional section")}\non_screen_text: "{_clean_hook((section.get("lines") or [display])[0])}"')
    if not cues:
        # The shared ARES contract requires searchable chapters even when an
        # older/minimal mission has no explicit section manifest.
        lyrics=' '.join(m.get('lyrics') or [display])
        cues=[f'[0:00 – आरंभ]\n{lyrics}',
              f'[{duration//6//60}:{duration//6%60:02d} – {worship_label}]\n{lyrics}',
              f'[{duration//3//60}:{duration//3%60:02d} – ध्यान और प्रार्थना]\n{lyrics}']
    core_promise=re.sub(r'(?<!\w)#\w+','',brief['description'].splitlines()[0]).strip()
    story_directions=thumbnail_bible.story_directions(m,brief)
    packaging='\n'.join([
        f'recommended_title: {title}',
        f'title_a_searchable: {title}',
        f'title_b_intriguing: {display} | पूजा, प्रार्थना और ध्यान के लिए {keyword}',
        (f'title_c_hybrid: {display} | {_traditional_hybrid(m)}' if traditional else
         f'title_c_hybrid: {display} {deity_emoji} | {english_hybrid}'),
        f'core_promise: {core_promise}',
        'audience: Hindi devotional listeners seeking prayer, Aarti, peace and meditation',
        f'thumbnail_concept_a: Text: "{story_directions[0]["text"]}"; {story_directions[0]["left_usp"]}',
        f'thumbnail_concept_b: Text: "{story_directions[1]["text"]}"; {story_directions[1]["left_usp"]}',
        f'creative_direction: {thumbnail_bible.BRIEF_DIRECTION}',
    ])
    source_note=("Traditional text verified against the listed source editions. This video uses a fresh original "
                 "recording and arrangement; no third-party sound recording was copied." if traditional else
                 "This is an original devotional composition, not a scripture quotation. Pronunciation and final audio require human review.")
    record={'brand':'shloka_by_shloka','language':'hi','video_title':title,
            'full_script':'\n\n'.join(cues),'scene_plan':'\n\n'.join(scene_blocks),
            'packaging':packaging,
            'claim_ledger':m.get('text_origin','')+'\n'+_scripture_source_text(m.get('scripture_sources') or []),
            'source_note':source_note,
            'original_footage_required':False,'thumbnail_style':'story-first golden-blue devotional cinematic'}
    master=root/'edit/unbranded/master.mp4'
    llm=None if reviewed_copy or m.get('seo_model') in {'deterministic_test','reviewed_brief'} else youtube_seo.ollama_json
    package=youtube_seo.build_package(record,master=master,plan_path=root/'mission.json',
                                      channel=SHLOKA_BY_SHLOKA,llm=llm)
    package=thumbnail_bible.apply_to_package(package,m,brief)
    if reviewed_copy:
        package['recommended_title']=reviewed_copy['long_title']
        package['title_variants']=list(dict.fromkeys([reviewed_copy['long_title'],*package.get('title_variants',[])]))[:3]
        package['primary_query']=keyword
        package['source_bound_reviewed_copy']={'owner':'ARES','sha256':reviewed_copy['artifact_sha256'],
            'audio_sha256':reviewed_copy['audio_sha256'],'cue_sha256':reviewed_copy['cue_sha256']}
    package['tags']=_topic_safe_tags(m,brief,list(package.get('tags') or []))
    description=str(package.get('description') or '')
    if brief.get('reviewed_description'):
        description=str(brief['reviewed_description'])
    if reviewed_copy:description=reviewed_copy['reviewed_description']
    deity_repairs={
        'vishnu': [('राम भक्ति','विष्णु भक्ति'),('Ram devotional','Vishnu devotional'),
                   ('Original devotional text reviewed for pronunciation',
                    'Traditional Aarti text; final sung pronunciation review pending')],
    }
    for wrong,correct in deity_repairs.get(deity_key,[]):
        description=description.replace(wrong,correct)
    package['description']=_replace_visible_hashtag_line(description,_long_visible_hashtags(m))[:5000]
    package['description_audit']=youtube_seo.description_audit(
        package['description'],package.get('primary_query',''),list(package.get('tags') or []),SHLOKA_BY_SHLOKA)
    if reviewed_copy:
        package['seo_strategy_audit']=youtube_seo.seo_strategy_audit(record,package['recommended_title'],
            {'primary_query':package['primary_query'],'secondary_queries':package.get('secondary_queries') or [],
             'intro':[package['description'].splitlines()[0]]},package['tags'],package['thumbnail']['text'])
    package['divya_seo_audit']=thumbnail_bible.audit_package(package)
    package.update(channel_id=m['channel_id'],content_format='long_form',contains_synthetic_media=True)
    if package.get('owner')!='ARES' or 'ECHO' not in package.get('handoff',''):
        raise Blocked('Shared ARES/ECHO SEO ownership was not preserved')
    if not package.get('description_audit',{}).get('ok') or not package.get('seo_strategy_audit',{}).get('ok'):
        failed=[]
        for audit_name in ('description_audit','seo_strategy_audit'):
            failed.extend(f'{audit_name}.{name}' for name,ok in package.get(audit_name,{}).get('checks',{}).items() if not ok)
        raise Blocked('Shared ARES SEO audit did not pass: '+', '.join(failed))
    if not package['divya_seo_audit']['ok']:
        failed=[name for name,ok in package['divya_seo_audit']['checks'].items() if not ok]
        raise Blocked('DIVYA story-first SEO audit did not pass: '+', '.join(failed))
    write(root/'publishing/youtube-seo-package.json',package)
    return package

def _short_description(m,keyword,hook,number):
    display=m.get('display_title') or m['title'].split('|',1)[0].strip()
    full_song=m.get('long_video_url') or _CHANNEL_VIDEOS
    hashtags=' '.join(_visible_hashtags(m))
    traditional=_traditional(m)
    format_line=('verified traditional devotional text की fresh recording' if traditional else
                 'हमारे मूल हिंदी devotional bhajan')
    rights_line=('यह पारंपरिक पाठ है; recording और arrangement नए हैं, किसी third-party audio को copy नहीं किया गया।' if traditional else
                 'यह मूल भक्ति-गीत है, धर्मग्रंथ का उद्धरण नहीं।')
    lyric_language='Sanskrit' if m.get('composition_type')=='traditional_stotram' else 'Hindi'
    return (f'{keyword} “{display}”\n'
            f'{hook} — {format_line} का यह beat-synced अंश सुनें।\n\n'
            f'पूरा गीत / Full song:\n{full_song}\n\n'
            f'{rights_line} AI-assisted music, vocals and imagery; '
            f'edited with {lyric_language} lyrics by Shloka By Shloka.\n\n'
            'कौन-सी पंक्ति आपके मन को छू गई?\n'
            f'Subscribe: {_SUBSCRIBE}\n\n{hashtags}')

def _short_tags(m,tags,keyword,hook,number):
    deity=str(m.get('deity','Shiva')).casefold()
    additions=[f'{keyword} shorts',hook,'devotional shorts','bhakti shorts','hindi devotional song',
               'morning bhajan','spiritual music','Shloka By Shloka','shlokabyshloka']
    additions+=_DEITY_TERMS.get(deity,[f'{deity} bhajan shorts','hindi bhajan shorts'])
    return valid_tags(_content_safe_tags(m,additions+tags))

def _validate_short_seo(item,hook,keyword,*,library_music=False):
    title=item['title'];description=item['description'];tags=item['tags']
    hashtags=[w for w in description.split() if w.startswith('#')]
    problems=[]
    if re.match(r'^short[\s_-]*\d',title,re.I):problems.append('raw filename title')
    if not title.startswith(hook):problems.append('title is not lyric-hook first')
    if keyword.casefold() not in title.casefold():problems.append('keyword missing from title')
    if title.casefold().count('#shorts')!=1:problems.append('title must contain one #Shorts')
    if re.search(r'\bpart\s*\d+\b',title+' '+description,re.I):problems.append('PART labels are forbidden')
    if hook not in description:problems.append('hook missing from description')
    if 'Subscribe:' not in description or (not library_music and 'Full song:' not in description):problems.append('conversion links missing')
    if library_music and ('Music:' not in description or 'YouTube Shorts music library' not in description):
        problems.append('official library attribution missing')
    if not 3<=len(hashtags)<=5:problems.append('visible hashtag count must be 3-5')
    if len(tags)<18 or tag_characters(tags)<300:problems.append('search tag coverage too thin')
    if any(marker.casefold() in description.casefold() for marker in _GENERIC_DESCRIPTION_MARKERS):problems.append('generic channel boilerplate')
    if problems:raise Blocked('Short SEO gate: '+', '.join(problems))

def library_short_metadata(root):
    """ARES package for official in-app music, without claiming a new recording."""
    m=read(root/'mission.json');brief=read(root/'review-package/metadata-brief.json')
    music=m.get('library_music') or {}
    if not music.get('title') or not music.get('artist') or music.get('attachment_route')!='youtube_create':
        raise Blocked('Library Short requires the selected recording, artist and official attachment route')
    keyword=brief['keyword'].strip();hook=_clean_hook(brief['hook'])
    question={'krishna':'आपको कान्हा की कौन-सी लीला सबसे प्रिय है?',
              'shiva':'शिव भक्ति के इन दृश्यों में कौन-सा भाव आपके मन को छू गया?',
              'hanuman':'हनुमान भक्ति की कौन-सी पंक्ति आपके मन को छू गई?'}
    comment_prompt=question.get(str(m.get('deity')).casefold(),'इस भक्ति गीत की कौन-सी पंक्ति आपके मन को छू गई?')
    hashtags=f'{brief["song_hashtag"]} {_visible_hashtags(m)[0]} #Shorts'
    description=(f'{keyword} — {hook}। {brief["summary"]}\n\n'
                 f'Music: {music["title"]} — {music["artist"]}. '
                 'YouTube Shorts music library से YouTube Create में जोड़ा गया official sound।\n'
                 'दृश्य AI-generated devotional illustrations हैं; motion और सुनहरा word-marker '
                 'Shloka By Shloka द्वारा संपादित हैं।\n\n'
                 f'{comment_prompt} Comment में बताइए।\n'
                 f'Subscribe: {_SUBSCRIBE}\n\n'
                 f'{hashtags}')
    tags=valid_tags([keyword,f'{keyword} {music["artist"]}',*brief.get('tags',[]),
                     *_DEITY_TERMS.get(str(m.get('deity')).casefold(),[]),
                     'Shloka By Shloka','shlokabyshloka'])
    item={'id':'library-short-01','title':_short_title(hook,keyword,1,m.get('deity')),
          'description':description,'tags':tags,'privacy':'private','language':'hi'}
    _validate_short_seo(item,hook,keyword,library_music=True)
    package={'owner':'ARES','handoff':'ARES → ECHO: official mobile music attachment, private upload, read-back verification',
             'source':'youtube_shorts_library','keyword':keyword,'channel_id':m['channel_id'],
             'shorts':[item],'tag_characters':tag_characters(tags),'status':'DRAFT',
             'audit':{'ok':True,'library_attribution':True,'search_coverage':len(tags),'no_full_song_claim':True}}
    write(root/'publishing/seo.json',package)
    write(root/'publishing/youtube-seo-package.json',package)
    return {'status':'DRAFT','files':[str(root/'publishing/seo.json')]}


def metadata(root):
    m=read(root/'mission.json')
    if m.get('music_source')=='youtube_shorts_library':return library_short_metadata(root)
    brief=read(root/'review-package/metadata-brief.json')
    keyword=brief['keyword'].strip()
    package=_ares_long_form(root,m,brief)
    reviewed_copy=_reviewed_copy(root,m,brief)
    title=package['recommended_title'];description=package['description'];tags=package['tags']
    p=root/'publishing/seo.json'
    short_metadata=[]
    for n in (1,2):
        hook=_short_hook(root,m,n)
        item={'id':f'short-0{n}','title':_short_title(hook,keyword,n,m.get('deity')),
            'description':_short_description(m,keyword,hook,n),
            'tags':_short_tags(m,tags,keyword,hook,n),'privacy':'private','language':'hi',
            'thumbnail':f'publishing/thumbnails/short-{n}-thumbnail-golden-blue-v2.jpg'}
        if reviewed_copy:
            row=reviewed_copy['shorts'][n-1]
            item['title']=row['title'];item['description']=row['description']
        _validate_short_seo(item,hook,keyword)
        short_metadata.append(item)
    write(p,{'title':title,'description':description,'tags':tags,'tag_characters':tag_characters(tags),
        'channel_id':m['channel_id'],'language':'hi','category_id':'10','made_for_kids':False,
        'contains_synthetic_media':True,'privacy':'private','keyword':keyword,'status':'DRAFT','shorts':short_metadata})
    return {'status':'DRAFT','files':[str(p)]}

def thumbnail_art(root):
    """Explicit ALANKAAR image request in the mission's existing reference chat."""
    from urllib.parse import urlsplit
    from . import providers
    from .core import fingerprint
    m=read(root/'mission.json');config=read(root/'config.json')
    b=read(root/'review-package/thumbnail-brief.json')
    if not b.get('composition_family'):
        if (root/b['art']).exists():
            b['composition_family']='legacy_portrait'
        else:
            history=[]
            for folder in root.parent.glob('shloka-daily-*'):
                if folder.resolve()==root.resolve():continue
                brief_path=folder/'review-package/thumbnail-brief.json'
                receipt=folder/'runtime/thumbnail-art.json'
                if not brief_path.exists() or not receipt.exists():continue
                try:
                    old=read(brief_path);binding=read(folder/'channel-binding.json')
                    if binding.get('channel_id')!=m['channel_id']:continue
                    history.append((receipt.stat().st_mtime,old.get('composition_family') or 'legacy_portrait'))
                except (OSError,ValueError,KeyError):continue
            history.sort(reverse=True)
            b['composition_family']=thumbnail_bible.choose_composition([family for _,family in history])
        write(root/'review-package/thumbnail-brief.json',b)
    context=str(config.get('image_context_url') or '')
    parsed=urlsplit(context)
    if parsed.scheme!='https' or parsed.netloc!='chatgpt.com' or not parsed.path.startswith('/c/'):
        raise Blocked('Thumbnail artwork requires the existing mission image conversation; generate the canonical scene first')
    if not m.get('scenes'):
        raise Blocked('Thumbnail artwork requires a canonical first scene')
    reference=artifact(root,m['scenes'][0]['image'])
    if not reference.is_file() or not reference.with_suffix('.json').is_file():
        raise Blocked('Canonical thumbnail reference and provenance are missing')
    if digest(reference)!=read(reference.with_suffix('.json')).get('sha256'):
        raise Blocked('Canonical thumbnail reference provenance mismatch')
    if b.get('reference_image'):
        reference=artifact(root,b['reference_image'])
        if (b.get('fresh_reference_context') is not True or not b.get('focused_art_edit_instruction')
                or not reference.is_file() or not reference.with_suffix('.json').is_file()
                or b.get('reference_image_sha256')!=digest(reference)
                or read(reference.with_suffix('.json')).get('sha256')!=digest(reference)):
            raise Blocked('Focused thumbnail layout edit needs an exact preserved source and fresh reference attachment')
    target=artifact(root,b['art'])
    if target==reference:
        raise Blocked('Thumbnail artwork must not replace the canonical deity reference')
    prompt=b.get('focused_art_edit_instruction') or thumbnail_bible.generation_prompt(m,b)
    scene={'id':'thumbnail-art-'+fingerprint({'art':b['art'],'prompt':prompt})[:12],
           'image':b['art'],'prompt':prompt,'reference_mode':'canonical',
           'force_reference_image':b.get('fresh_reference_context') is True}
    brief_path=root/'review-package/thumbnail-generation-brief.json'
    write(brief_path,{**b,'creative_bible':thumbnail_bible.VERSION,'generation_prompt':prompt,
                     'reference_sha256':digest(reference),'image_context_url':None if scene['force_reference_image'] else context,
                     'fresh_reference_context':scene['force_reference_image']})
    if not target.exists():
        from .thumbnail_freshness import assess
        assess(root,b,phase='brief')
    result=providers.generate_image(root,config,scene,reference)
    receipt_path=root/'runtime/thumbnail-art.json'
    receipt={'status':'REVIEW_READY','art':str(target),'sha256':digest(target),
             'composition_family':b.get('composition_family','legacy_portrait'),
             'reference_sha256':digest(reference),'image_context_url':None if scene['force_reference_image'] else context,
             'fresh_reference_context':scene['force_reference_image'],'actual_chat_url':result.get('chat_url'),
             'creative_bible':thumbnail_bible.VERSION,'visual_review':'PENDING',
             'reused':bool(result.get('reused')),'additional_music_credits':0}
    write(receipt_path,receipt)
    return {**receipt,'files':list(result.get('files') or [])+[str(brief_path),str(receipt_path)]}


def thumbnails(root):
    from .thumbnail_style import render_thumbnails
    b=read(root/'review-package/thumbnail-brief.json')
    art=artifact(root,b['art'])
    if digest(art)!=read(art.with_suffix('.json'))['sha256']:
        raise Blocked('Thumbnail artwork provenance mismatch')
    from .thumbnail_freshness import composition_gate
    composition_gate(root,b,art)
    hooks=[_short_hook(root,read(root/'mission.json'),n) for n in (1,2)]
    mission=read(root/'mission.json')
    b=dict(b)
    b['creative_bible']=thumbnail_bible.VERSION
    b['story_directions']=thumbnail_bible.story_directions(mission,b)
    b['generation_prompt']=thumbnail_bible.generation_prompt(mission,b)
    write(root/'review-package/thumbnail-generation-brief.json',b)
    result=render_thumbnails(read(root/'config.json'),art,root/'publishing/thumbnails',b['title_lines'],b['subtitle'],hooks,
                             creative=b, landscape_hook=(b.get('hooks') or [None])[0])
    return {'status':'REVIEW_READY','manifest':result,'visual_review':'PENDING'}

def assemble(root):
    from .release_quality import require_no_hold
    require_no_hold(root)
    qa=read(root/'edit/unbranded/qa.json')
    labels=read(root/'edit/unbranded/short-labels-qa.json')
    if qa.get('shorts_plan_sha256')!=digest(root/'edit/v2/vocals-first-plan.json'):
        raise Blocked('Exports were not rendered from the current vocal-first plan')
    for n,item in enumerate(labels,1):
        if item.get('source_sha256')!=digest(root/f'edit/unbranded/short-0{n}-v2.mp4'):
            raise Blocked('Labels belong to an old Short export')
    files={}
    # Prefer labelled Shorts; retain source exports only as QA evidence.
    for item in [qa['outputs'][0]]+labels:
        p=artifact(root,item['path'])
        if item['full_decode']!='PASS' or digest(p)!=item['sha256']:
            raise Blocked('Missing, changed or unverified export')
        files[str(p.relative_to(root))]=item['sha256']
    for p in [root/'publishing/seo.json',root/'edit/unbranded/lyrics.hi.srt']:
        files[str(p.relative_to(root))]=digest(p)
    thumb=root/'publishing/thumbnails'
    covers=[thumb/'thumbnail-golden-blue-v2.jpg']+[thumb/f'short-{i}-thumbnail-golden-blue-v2.jpg' for i in (1,2)]
    for p in covers:files[str(p.relative_to(root))]=digest(p)
    plan=read(root/'edit/v2/vocals-first-plan.json')
    from .core import selected_music
    if plan['source_sha256']!=digest(selected_music(root)):
        raise Blocked('Stale song in Shorts plan')
    p=root/'publishing/package.json'
    mission=read(root/'mission.json')
    pronunciation_review='USER_APPROVED' if qa.get('listening_review')=='USER_APPROVED' else 'PENDING'
    visual_review=mission.get('visual_review',{}).get('status','PENDING')
    binding_path=root/'channel-binding.json'
    channel_id=(read(binding_path)['channel_id'] if binding_path.exists() else mission['channel_id'])
    write(p,{'brand':'shloka_by_shloka','channel_id':channel_id,
        'outputs':files,'status':'AWAITING_REVIEW','privacy':'private','pronunciation_review':pronunciation_review,
        'visual_review':visual_review,'published':False,'additional_music_credits':0})
    if not (root/'publishing/platform-seo.json').exists():
        draft_platform_seo(root, p, mission)
    return {'status':'AWAITING_REVIEW','files':[str(p)]}


def draft_platform_seo(root, package, mission):
    """Use the reviewed channel copy to make platform-native, episode-bound captions."""
    from openjarvis.one_agents import universe

    source = root/'publishing/seo.json'
    seo = read(source)
    shorts = []
    for item in seo['shorts']:
        title = re.sub(r'\s*#Shorts\b', '', item['title'], flags=re.I).strip()
        lines = [line.strip() for line in item['description'].splitlines() if line.strip()]
        body = [line for line in lines if not any(word in line.casefold() for word in ('subscribe', 'http://', 'https://', 'full song', 'पूरा गीत')) and not line.startswith('#')]
        tags = [tag for tag in universe.TAG.findall(item['description']) if tag.casefold() not in ('#shorts', '#ytshorts')]
        rows = {'id': item['id']}
        for platform, lead, tag_limit in (('facebook', body[:2], 3), ('instagram', [title, *body[1:2]], 5)):
            caption = '\n\n'.join([*lead, ' '.join(dict.fromkeys(tags[:tag_limit]))]).strip()
            rows[platform] = {'title': title, 'caption': universe.fit(platform, caption, title)[0]}
        shorts.append(rows)
    hook = mission.get('display_title') or mission['title'].split('|', 1)[0].strip()
    opening = seo['description'].split('\n\n', 1)[0]
    write(root/'publishing/platform-seo.json', {
        'mission_id': mission['mission_id'], 'package_sha256': digest(package),
        'youtube': {'seo_path': 'publishing/seo.json', 'seo_sha256': digest(source)},
        'long_facebook': {'hook': hook, 'caption': f'{opening}\n\n{{youtube_url}}\n\nMade with the help of AI.'},
        'shorts': shorts, 'music_library_route': 'phone', 'original_music_route': 'api'})
