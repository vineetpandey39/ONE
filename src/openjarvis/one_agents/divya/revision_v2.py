"""Editorial repair: expanded scene bank, shaped Devanagari and musical Shorts."""
import argparse,json,math,subprocess,threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import cv2,numpy as np
from .local_finish import Motion,W,H,FPS
from .core import read,write,digest,fingerprint
from .render import loudness
from .shorts_lyrics import TOP as SHORT_LYRIC_TOP
from openjarvis.one_agents.chandan_render import _run,_probe,_ffmpeg_env,_timestamp

class Revision(Motion):
    @property
    def _portrait_follow_active(self):return getattr(getattr(self,'_portrait_local',None),'active',False)

    @_portrait_follow_active.setter
    def _portrait_follow_active(self,value):
        if not hasattr(self,'_portrait_local'):self._portrait_local=threading.local()
        self._portrait_local.active=value

    def _portrait_visual(self,t):
        cut=getattr(self,'active_short',None)
        if not self._portrait_follow_active or not cut or not cut.get('portrait_visuals'):return None
        explicit=getattr(self._portrait_local,'output_offset',None)
        if explicit is not None:offset=explicit
        elif cut.get('_render_edit'):
            from .short_audio_edit import forward
            offset=forward(t,cut['_render_edit'])
        else:offset=t-cut['start']
        rows=cut['portrait_visuals']
        if not math.isfinite(offset) or offset<rows[0]['start_offset']-.000001 or offset>rows[-1]['end_offset']+.000001:
            raise ValueError('Portrait output clock is outside its approved timeline')
        n=max(i for i,row in enumerate(rows) if offset>=row['start_offset']-.000001)
        return rows,n,offset

    def __init__(self,root,brand_label='D I V Y A',*,long_motion=False):
        self.long_motion=long_motion
        self.brand_label=brand_label
        self._portrait_local=threading.local()
        self.hook_root=root
        self._emotion_hooks={}
        self._hook_source_sizes={}
        self.mission=read(root/'mission.json')
        treatments=('petals','rays','mist','stars','flame','rays','petals','mist')
        for index,scene in enumerate(self.mission['scenes']):
            scene.setdefault('motion_treatment',treatments[index%len(treatments)])
            prompt=scene.get('prompt','').casefold()
            if any(name in prompt for name in ('krishna portrait','vishnu presence','krishna and radha')):
                scene.setdefault('portrait_focus_x',.76)
            elif any(name in prompt for name in ('tulsi plant','tulsi leaves','tulsi altar','tulsi portrait','tulsi mandap')):
                scene.setdefault('portrait_focus_x',.36)
            else:
                scene.setdefault('portrait_focus_x',.5)
        self.atlas={}
        for item in read(root/'edit/v2/caption-atlas.json'):
            tile=cv2.imread(str(root/item['file']),cv2.IMREAD_UNCHANGED)
            self.atlas[item['text']]=tile
        super().__init__(root,self.mission,read(root/'edit/v2/caption-cues.json'))
        self.portrait_scenes=self.mission['scenes']
        self.word_marker=None;self.marker_tiles={};self._short_marker_tiles={}
        if self.mission.get('word_highlighter_required'):
            self.word_marker=read(root/'edit/v2/word-marker-atlas.json')
            if self.word_marker['master_sha256']!=digest(root/'audio/master.wav') or self.word_marker['cue_sha256']!=digest(root/'lyrics-cues.json'):
                raise ValueError('Measured word marker is stale')
            self.marker_tiles={row['key']:cv2.imread(str(root/row['file']),cv2.IMREAD_UNCHANGED) for row in self.word_marker['tiles']}
            self._short_marker_tiles={row['key']:cv2.imread(str(root/row.get('short_file',row['file'])),cv2.IMREAD_UNCHANGED) for row in self.word_marker['tiles']}
        from .scene_overlays import scene_context
        self.overlay_scenes=[scene_context(s,self.mission) for s in self.portrait_scenes]
        self.portrait_follow={}
        follow_path=root/'reviews/portrait-framing.json'
        if follow_path.exists():
            for item in read(follow_path).get('images',[]):
                path=root/item['image']
                if item.get('image_sha256')==digest(path):
                    self.portrait_follow[item['image']]=item.get('head_bounds')
        self.short_layout=None
        layout=root/'reviews/short-layout-overrides.json'
        if layout.is_file():
            from .core import selected_music,Blocked
            value=read(layout)
            if value.get('audio_sha256')!=digest(selected_music(root)) or value.get('plan_sha256')!=digest(root/'edit/v2/vocals-first-plan.json') or any(digest(root/p)!=sha for p,sha in value.get('source_images',{}).items()):raise Blocked('Short layout source binding changed')
            self.short_layout=value
        self.profile=read(root/'edit/v2/editorial-profile.json') if (root/'edit/v2/editorial-profile.json').exists() else None
        if root.name!='shiva-pilot' and not self.profile:
            from .core import Blocked
            raise Blocked('New missions require a reviewed editorial profile; pilot defaults are forbidden')
        self.display_title=self.mission.get('display_title','भक्ति संगीत')
        if self.profile:
            from .core import artifact, Blocked
            self.bank=[artifact(root,s['image']) for s in read(root/'mission.json')['scenes']]
            if self.profile['audio_sha256']!=digest(root/'audio/master.wav') or self.profile['image_sha256']!=[digest(p) for p in self.bank]:
                raise Blocked('Editorial profile is stale')
            self.duration=float(self.profile['duration'])
            shots=self.profile['shots']
            self.bounds=[s['start'] for s in shots]+[shots[-1]['end']]
            self.order=[self.bank.index(artifact(root,s['image'])) for s in shots]
            if long_motion and len(self.order)>1 and self.cues and self.bounds[1]>self.cues[0]['start']>=10:
                # Establish the shore, show the encouragement, then return on the first sung line.
                first_lyric=float(self.cues[0]['start'])
                self.bounds[1:1]=[round(first_lyric*.48,3),first_lyric]
                self.order[1:1]=[self.order[1],self.order[0]]
            self.beats=np.array(read(root/'edit/v2/beat-map.json')['beats'])
            self.smallgray=np.zeros((270,480),np.float32)
            return
        self.duration=180.0
        self.bank=[root/f'images/shiva-{i:02}.png' for i in range(1,4)]
        for item in read(root/'review-package/v2-image-prompts.json'):
            p=root/item['image'];assert p.exists(),f'Missing new scene {p.name}'
            assert digest(p)==read(p.with_suffix('.json'))['sha256']
            self.bank.append(p);self.images.append(cv2.resize(cv2.imread(str(p)),(W,H),interpolation=cv2.INTER_LANCZOS4))
        beatmap=read(root/'edit/v2/beat-map.json');self.beats=np.array(beatmap['beats'])
        proposed=[0,6.7,13.3,18,25,31,38,45,51,58,65,71,78,85,88,95,101,108,115,122,128,135,141,149,156,164,172,180]
        self.bounds=[0]+[float(self.beats[np.argmin(abs(self.beats-t))]) for t in proposed[1:-1]]+[180]
        # 0 mountain, 1 portrait, 2 dawn, 3 lamp, 4 river, 5 bell, 6 trident, 7 lotus, 8 sanctum.
        self.order=[3,5,0,8,3,4,7,0,6,1,8,4,5,6,8,7,4,3,0,6,8,1,2,7,3,5,2]
        self.smallgray=np.zeros((270,480),np.float32)

    def long_camera_options(self,asset):
        scene=self.portrait_scenes[asset]
        regions=list(scene.get('reviewed_source_face_regions') or [])
        if scene['id']=='scene-01':
            # Keep the full standing pose in the opening coastal establishing shot.
            regions.append((.08,.5,.34,.98))
        return {'max_zoom':1.20,'protected_regions':regions,'prominent_motion':True}

    def camera(self,index,t):
        if getattr(self,'long_motion',False) and not self._portrait_follow_active:
            from .portrait_follow import landscape_camera
            asset=self.order[index]
            scene=self.portrait_scenes[asset]
            return landscape_camera(self.images[asset],self.portrait_follow.get(scene['image']),
                *self.bounds[index:index+2],t,index,**self.long_camera_options(asset))
        # Landscape source safety is independent of portrait camera defaults.
        # Tight native crown margins cannot be restored after a zoom crop.
        if not self._portrait_follow_active:
            source_index=self.order[index]
            scene=self.portrait_scenes[source_index]
            if (scene.get('landscape_preserve_full_frame') is True
                    or scene.get('landscape_max_zoom')==1.0):
                return self.images[source_index].copy()
        short=getattr(self,'active_short',None)
        if short and getattr(self,'_portrait_follow_active',False):
            offset=getattr(self._portrait_local,'output_offset',None)
            if offset is None:offset=t-short['start']
            if 0<=offset<10 and not short.get('dynamic_portrait_story'):
                from .devotional_hooks import resolve,binding
                from .core import artifact,Blocked
                key=binding(short,self.cues)
                if key not in self._emotion_hooks:self._emotion_hooks[key]=resolve(self.hook_root,short,self.cues)
                hook=next(h for h in self._emotion_hooks[key] if h['start_offset']<=offset<h['end_offset'])
                shot=hook.get('fullbleed_scene')
                if not shot:raise Blocked('Hook needs approved real-headroom image for full-bleed top type')
                cache=getattr(self,'_hook_scene_cache',None)
                if cache is None:self._hook_scene_cache=cache={}
                scene_key=(shot['image'],shot['image_sha256'],shot.get('center_x',.5))
                if scene_key not in cache:
                    path=artifact(self.hook_root,shot['image'])
                    if digest(path)!=shot['image_sha256']:raise Blocked('Hook image source changed')
                    image=cv2.imread(str(path));ih,iw=image.shape[:2]
                    self._hook_source_sizes[shot['image']]=(iw,ih)
                    # Immutable source-bound crop admitted once per render job.
                    wide=cv2.resize(image,(round(iw*1920/ih),1920),interpolation=cv2.INTER_LANCZOS4)
                    left=max(0,min(wide.shape[1]-1080,round(wide.shape[1]*shot.get('center_x',.5)-540)))
                    cache[scene_key]=cv2.resize(wide[:,left:left+1080],(W,H),interpolation=cv2.INTER_LINEAR)
                return cache[scene_key].copy()
        selection=self._portrait_visual(t)
        if selection:
            from .portrait_follow import tracked_camera
            rows,n,offset=selection
            def view(k):
                row=rows[k];asset=next(i for i,scene in enumerate(self.portrait_scenes) if scene['image']==row['image'])
                if short and short.get('dynamic_portrait_story'):
                    from .portrait_story_motion import view as story_view
                    subject=row['head_bounds'] if row.get('focus_region_index') is not None else self.portrait_follow[row['image']]
                    return cv2.resize(story_view(self.images[asset],subject,row['start_offset'],row['end_offset'],offset,k),(W,H),interpolation=cv2.INTER_LINEAR)
                return cv2.resize(tracked_camera(self.images[asset],self.portrait_follow.get(row['image']),row['start_offset'],row['end_offset'],offset,asset,fullbleed=True),(W,H),interpolation=cv2.INTER_LINEAR)
            current=view(n)
            if short and short.get('dynamic_portrait_story'):return current
            u=(offset-rows[n]['start_offset'])/.55
            return cv2.addWeighted(view(n-1),1-u,current,u,0) if n and 0<=u<1 else current
        if getattr(self,'_portrait_follow_active',False):
            from .portrait_follow import tracked_camera
            scene=self.portrait_scenes[self.order[index]]
            preserve=bool(scene.get('portrait_preserve_full_frame') or
                (self.profile and self.profile.get('camera_modes',['motion']*len(self.images))[self.order[index]]=='preserve_full_frame'))
            short=getattr(self,'active_short',None)
            if short and self.short_layout and short['id'] in self.short_layout['short_ids'] and scene['image'] in self.short_layout['follow_images']:preserve=False
            if preserve:
                from .portrait_follow import follow
                if short:raise ValueError('Short full-bleed scene requires deity annotation; preserve_full_frame matte is forbidden')
                return cv2.resize(follow(self.images[self.order[index]],None),(W,H),interpolation=cv2.INTER_LINEAR)
            bounds=self.portrait_follow.get(scene['image'])
            if short and self.short_layout and short['id'] in self.short_layout['short_ids']:
                bounds=self.short_layout.get('head_bounds_overrides',{}).get(scene['image'],bounds)
            source=tracked_camera(self.images[self.order[index]],bounds,
                                  *self.bounds[index:index+2],t,index,preserve=preserve,fullbleed=bool(short))
            # Both sides of a dissolve are independently centered. Interpolating
            # landscape crop centers between shots clips both faces mid-change.
            return cv2.resize(source,(W,H),interpolation=cv2.INTER_LINEAR)
        if self.profile and self.mission.get('safe_landscape_deity_camera'):
            scene=self.portrait_scenes[self.order[index]]
            if scene.get('portrait_preserve_full_frame'):return self.images[self.order[index]].copy()
            from .portrait_follow import landscape_camera
            options={}
            if scene.get('landscape_max_zoom') is not None:
                options={'max_zoom':scene['landscape_max_zoom'],'protected_regions':scene.get('reviewed_source_face_regions')}
            return landscape_camera(self.images[self.order[index]],self.portrait_follow.get(scene['image']),*self.bounds[index:index+2],t,index,**options)
        if self.profile and self.profile.get('camera_modes',['motion']*len(self.images))[self.order[index]]=='preserve_full_frame':
            return self.images[self.order[index]].copy()
        if not self.profile and self.order[index]==6:
            # Preserve all three trident tips: the source framing has no zoom headroom.
            return self.images[6].copy()
        return super().camera(index,t)

    def _active_portrait_hook(self,t):
        cut=getattr(self,'active_short',None)
        if not self._portrait_follow_active or not cut:return None
        offset=getattr(self._portrait_local,'output_offset',None)
        if offset is None:offset=t-cut['start']
        if not 0<=offset<10:return None
        from .devotional_hooks import binding,resolve
        key=binding(cut,self.cues)
        if key not in self._emotion_hooks:self._emotion_hooks[key]=resolve(self.hook_root,cut,self.cues)
        return next(h for h in self._emotion_hooks[key] if h['start_offset']<=offset<h['end_offset'])

    def _scene_overlay_context(self,asset,index,t,selection):
        if not self._portrait_follow_active:
            context=self.overlay_scenes[asset]
            scene=self.portrait_scenes[asset]
            identity=(scene.get('landscape_preserve_full_frame') is True or scene.get('landscape_max_zoom')==1.0 or scene.get('portrait_preserve_full_frame') is True)
            prominent=getattr(self,'long_motion',False)
            if prominent or (getattr(self,'profile',None) and self.mission.get('safe_landscape_deity_camera') and scene.get('landscape_max_zoom') is not None and not identity):
                from .portrait_follow import landscape_affine
                from .core import Blocked
                head=self.portrait_follow.get(scene['image']);regions=scene.get('reviewed_source_face_regions') or ([head] if head else [])
                if not head or not regions:raise Blocked('Capped landscape overlays require observed head regions')
                height,width=self.images[asset].shape[:2]
                options=(self.long_camera_options(asset) if prominent else
                         {'max_zoom':scene['landscape_max_zoom'],'protected_regions':regions})
                z,tx,ty=map(float,np.float32(landscape_affine(head,width,height,*self.bounds[index:index+2],t,index,**options)))
                projected=[]
                for a,b,c,d in regions:
                    box=[max(0.,min(1.,(a*(width-1)*z+tx)/(width-1))),max(0.,min(1.,(b*(height-1)*z+ty)/(height-1))),max(0.,min(1.,(c*(width-1)*z+tx)/(width-1))),max(0.,min(1.,(d*(height-1)*z+ty)/(height-1)))]
                    if not box[0]<box[2] or not box[1]<box[3]:raise Blocked('Landscape projection lost an observed head')
                    projected.append(box)
                context={**context,'overlay_face_regions':projected}
                if prominent:
                    # The authored coast shots have water to the right of the figures.
                    ocean={'scene-01':(.41,.50,1.,.83),'scene-02':(.76,.51,1.,.80)}.get(scene['id'])
                    if ocean:
                        x0,y0,x1,y1=ocean
                        context['water_glint_region']=[
                            x0*z+tx/(width-1),y0*z+ty/(height-1),
                            x1*z+tx/(width-1),y1*z+ty/(height-1)]
            if prominent:
                context={**context,'prominent_long_overlays':True,'opening_overlay':index==0}
                if index==0:
                    context['overlay_layers']=['cloud_drift','water_glints','low_mist']
            return asset,context,t-self.bounds[index],self.bounds[index+1]-self.bounds[index]
        from .portrait_follow import project_protected_regions
        from .core import Blocked
        hook=self._active_portrait_hook(t)
        offset=getattr(self._portrait_local,'output_offset',None)
        if offset is None:
            short=getattr(self,'active_short',None);offset=t-short['start'] if short else t
        def project(k,start,end,static_center=None):
            scene=self.portrait_scenes[k];head=self.portrait_follow.get(scene['image'])
            regions=scene.get('reviewed_source_face_regions') or ([head] if head else [])
            if not head or not regions:raise Blocked('Portrait overlay needs source-bound deity face/crown regions')
            height,width=self.images[k].shape[:2]
            if static_center is not None:width,height=self._hook_source_sizes[scene['image']]
            if (getattr(self,'active_short',None) or {}).get('dynamic_portrait_story') and static_center is None:
                from .portrait_story_motion import project as story_project
                rows=(getattr(self,'active_short',None) or {}).get('portrait_visuals',[])
                shot,row=next((i,row) for i,row in enumerate(rows) if row['image']==scene['image'] and row['start_offset']==start)
                if row.get('focus_region_index') is not None:head=row['head_bounds']
                return story_project(regions,width,height,head,start,end,offset,shot)
            return project_protected_regions(regions,head,width,height,start,end,offset,k,
                output=(1080,1920) if static_center is not None else (608,1080),static_center_x=static_center)
        dynamic=bool((getattr(self,'active_short',None) or {}).get('dynamic_portrait_story'))
        if dynamic:hook=None
        if hook:
            shot=hook['fullbleed_scene'];asset=next(i for i,s in enumerate(self.portrait_scenes) if s['image']==shot['image'])
            regions=project(asset,hook['start_offset'],hook['end_offset'],shot.get('center_x',.5))
            start,end=hook['start_offset'],hook['end_offset']
        elif selection:
            rows,n,offset=selection;row=rows[n];asset=next(i for i,s in enumerate(self.portrait_scenes) if s['image']==row['image'])
            regions=project(asset,row['start_offset'],row['end_offset']);start,end=row['start_offset'],row['end_offset']
            if n and not dynamic and 0<=(offset-start)<.55:
                previous=rows[n-1];k=next(i for i,s in enumerate(self.portrait_scenes) if s['image']==previous['image'])
                regions+=project(k,previous['start_offset'],previous['end_offset'])
        else:
            start,end=self.bounds[index:index+2];regions=project(asset,start,end)
            offset=t
        return asset,{**self.overlay_scenes[asset],'overlay_face_regions':regions},offset-start+(.55 if dynamic else 0),end-start+(1.1 if dynamic else 0)

    def write_long_motion_proof(self,out):
        from .core import Blocked
        from .portrait_follow import landscape_affine
        from .scene_overlays import rgba,direction
        shots=[]
        for index,asset in enumerate(self.order):
            a,b=self.bounds[index:index+2]
            head=self.portrait_follow.get(self.portrait_scenes[asset]['image'])
            h,w=self.images[asset].shape[:2]
            first=landscape_affine(head,w,h,a,b,a,index,**self.long_camera_options(asset))
            last=landscape_affine(head,w,h,a,b,b,index,**self.long_camera_options(asset))
            _,context,offset,length=self._scene_overlay_context(asset,index,(a+b)/2,None)
            alpha=rgba((a+b)/2,context)[:,:,3]
            if abs(last[0]-first[0])<.015 or np.count_nonzero(alpha>=24)<100:
                raise Blocked('Long motion or overlay is below visible threshold in shot '+str(index+1))
            shots.append({'source':self.portrait_scenes[asset]['image'],'start':a,'end':b,
                          'start_affine':first,'end_affine':last,'overlay_layers':list(direction(context)),
                          'visible_overlay_pixels':int(np.count_nonzero(alpha>=24))})
        write(out/'long-motion-proof.json',{'shots':shots,'sampled_overlay_threshold':24})
        for time,label in ((.35,'opening'),(3.,'push'),(6.,'pan'),(9.,'second-shot')):
            cv2.imwrite(str(out/f'motion-{label}.jpg'),self.frame(time))

    def text_tile(self,text,title=False):
        # Parent constructor requires this, but never draws through Pillow in V2.
        tile=self.atlas[text];tile=cv2.resize(tile,(1440,180))
        canvas=np.zeros((200,1920,4),np.uint8);canvas[10:190,240:1680]=tile
        return canvas[:,:,:3],canvas[:,:,3:4].astype(np.float32)/255

    def paste_text(self,frame,text,y,width=1440,opacity=1):
        tile=self.atlas[text];scale=width/tile.shape[1]
        tile=cv2.resize(tile,(width,round(tile.shape[0]*scale)),interpolation=cv2.INTER_LANCZOS4)
        fh,fw=frame.shape[:2]; th,tw=tile.shape[:2];x=(fw-tw)//2
        assert 0<=x and x+tw<=fw and 0<=y and y+th<=fh
        alpha=tile[:,:,3:4].astype(np.float32)/255*opacity
        roi=frame[y:y+th,x:x+tw];roi[:]=np.clip(roi*(1-alpha)+tile[:,:,:3]*alpha,0,255).astype(np.uint8)

    def paste_marker(self,frame,t,y,width=1440,opacity=1,*,shorts=False):
        cue=next((c for c in self.word_marker['cues'] if c['start']<=t<c['end']),None)
        if cue is None:return
        group=next((g for g in cue['groups'] if g['start']<=t<g['end']),None)
        bank=getattr(self,'_short_marker_tiles',self.marker_tiles) if shorts else self.marker_tiles
        tile=bank[group['key'] if group else cue['base_key']]
        height=round(tile.shape[0]*width/tile.shape[1]);tile=cv2.resize(tile,(width,height),interpolation=cv2.INTER_LANCZOS4)
        x=(frame.shape[1]-width)//2;alpha=tile[:,:,3:4].astype(np.float32)/255*opacity
        roi=frame[y:y+height,x:x+width];roi[:]=np.clip(roi*(1-alpha)+tile[:,:,:3]*alpha,0,255).astype(np.uint8)

    def frame(self,t,caption=True):
        frame=super().frame(t,False)
        idx=min(np.searchsorted(self.bounds,t,side='right')-1,len(self.order)-1)
        asset=self.order[idx]
        selection=self._portrait_visual(t)
        if selection:
            rows,n,_=selection;asset=next(i for i,scene in enumerate(self.portrait_scenes) if scene['image']==rows[n]['image'])
        asset,overlay_scene,overlay_time,overlay_duration=self._scene_overlay_context(asset,idx,t,selection)
        energy=float(self.energy[min(int(t*30),len(self.energy)-1)])
        treatment=self.portrait_scenes[asset].get('motion_treatment') if self.profile else None
        # Curated layers already mask approved face/crown regions in both formats.
        # Keep the legacy unmasked treatment for older, non-curated landscapes only.
        if (self.profile and self.mission.get('devotional_overlay_policy')=='scene-rich-v1'
                and (self._portrait_follow_active or self.portrait_scenes[asset].get('overlay_layers'))):
            treatment='protected_scene_layers_only'
        gold=(100,183,229)
        if treatment is None:
            overlay=np.zeros_like(frame)
            for cx,cy in [(175,310),(1745,310)]:
                r=115+3*energy
                cv2.ellipse(overlay,(cx,cy),(int(r),int(r)),t*2,0,360,gold,1,cv2.LINE_AA)
                for j in range(8):
                    ang=j*math.pi/4+t*.025;px=int(cx+55*math.cos(ang));py=int(cy+55*math.sin(ang))
                    cv2.ellipse(overlay,(px,py),(17,55),ang*180/math.pi+90,0,360,gold,1,cv2.LINE_AA)
            for j in range(16):
                x=int((j*149+t*(8+j%4))%2100)-90;y=int((j*113+t*(13+j%5))%1250)-100
                if abs(x-960)>370 or y<140 or y>900:
                    cv2.ellipse(overlay,(x,y),(5+j%3,14),t*18+j*39,0,360,(150,160,235),-1,cv2.LINE_AA)
            for j in range(3):
                xx=int((t*35+j*650)%2400)-250
                cv2.line(overlay,(xx,0),(xx+200,310),(66,115,150),3,cv2.LINE_AA)
            frame=cv2.addWeighted(frame,1,overlay,.32,0)
        elif treatment=='petals':
            petals=np.zeros_like(frame)
            for j in range(12):
                x=int((j*183+t*(12+j%3))%2100)-90
                y=int((j*137+t*(18+j%4))%1280)-100
                cv2.ellipse(petals,(x,y),(5+j%3,12),t*12+j*29,0,360,(145,170,225),-1,cv2.LINE_AA)
            frame=cv2.addWeighted(frame,1,petals,.38,0)
        # Moving water shimmer on object/landscape inserts only, avoiding deity deformation.
        if not self.profile and asset in (4,7):
            roi=frame[650:1080];rh,rw=roi.shape[:2]
            yy,xx=np.mgrid[:rh,:rw].astype(np.float32)
            mapx=xx+2.5*np.sin(yy*.055-t*2.4)*np.clip(yy/180,0,1)
            frame[650:1080]=cv2.remap(roi,mapx,yy,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REFLECT_101)
        elif treatment=='water':
            # Only explicitly reviewed water rectangles; never warp a deity or shrine by default.
            for x0,y0,x1,y1 in self.portrait_scenes[asset].get('water_regions',[]):
                xa,ya,xb,yb=int(x0*W),int(y0*H),int(x1*W),int(y1*H)
                roi=frame[ya:yb,xa:xb];rh,rw=roi.shape[:2]
                yy,xx=np.mgrid[:rh,:rw].astype(np.float32)
                edge=np.sin(np.pi*xx/max(1,rw-1))*np.sin(np.pi*yy/max(1,rh-1))
                mx=xx+1.8*np.sin(yy*.055-t*2.4)*edge
                frame[ya:yb,xa:xb]=cv2.remap(roi,mx,yy,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REFLECT_101)
        if (not self.profile and asset==3) or treatment=='flame':
            # Warm flame-driven bloom, smoothly varying rather than flashing.
            x,y=self.sx,self.sy
            glow=np.exp(-((x-240)**2/1000+(y-80)**2/2200))*(.06+.025*math.sin(t*5.1)+.015*math.sin(t*8.2))
            layer=cv2.resize(glow.astype(np.float32),(W,H))[:,:,None]
            frame=np.clip(frame+(255-frame)*layer,0,255).astype(np.uint8)
        if self.profile and self.mission.get('devotional_overlay_policy','scene-rich-v1')=='scene-rich-v1':
            from .scene_overlays import apply
            frame=apply(frame,t,overlay_scene,overlay_time,overlay_duration)
        if caption:
            current=next((c for c in self.cues if c['start']<=t<c['end']),None)
            if current:
                opacity=min(1,(t-current['start'])*7,(current['end']-t)*7)
                if self.word_marker:
                    self.paste_marker(frame,t,855,1440,opacity)
                else:
                    alpha=np.linspace(0,.55,200,dtype=np.float32)[:,None,None]
                    frame[880:1080]=(frame[880:1080]*(1-alpha)).astype(np.uint8)
                    self.paste_text(frame,current['text'],855,1440,opacity)
                    cv2.line(frame,(790,1045),(1130,1045),gold,1,cv2.LINE_AA)
            if 1<t<6.4:
                self.paste_text(frame,self.display_title,780,1680,min(1,(t-1),6.4-t))
        return frame

    def portrait(self,t,output_offset=None):
        self._portrait_local.output_offset=output_offset
        self._portrait_follow_active=True
        try:
            frame=self.frame(t,False)
        finally:
            self._portrait_follow_active=False
            self._portrait_local.output_offset=None
        frame=cv2.resize(frame,(1080,1920),interpolation=cv2.INTER_LANCZOS4)
        # Shaped glyphs float over artwork, above app controls, without a black panel.
        current=next((c for c in self.cues if c['start']<=t<c['end']),None)
        if current:
            if self.word_marker:self.paste_marker(frame,t,SHORT_LYRIC_TOP,840,shorts=True)
            else:self.paste_text(frame,current['text'],SHORT_LYRIC_TOP,720)
        if t<6.4 and not current:self.paste_text(frame,self.display_title,SHORT_LYRIC_TOP,720)
        if self.brand_label:
            cv2.putText(frame,self.brand_label,(55,100),cv2.FONT_HERSHEY_SIMPLEX,.8,(220,225,232),1,cv2.LINE_AA)
        short=getattr(self,'active_short',None)
        if short:
            offset=t-float(short['start']) if output_offset is None else output_offset
            hook=next((item for item in short.get('hook_overlays',[])
                       if float(item['start_offset'])<=offset<float(item['end_offset'])),None)
            if hook:
                edge=min(offset-float(hook['start_offset']),float(hook['end_offset'])-offset)
                opacity=min(1.0,max(0.0,edge*5.0))
                from .devotional_hooks import resolve
                from .devotional_hooks import binding
                key=binding(short,self.cues)
                if key not in self._emotion_hooks:self._emotion_hooks[key]=resolve(self.hook_root,short,self.cues)
                hooks=self._emotion_hooks[key]
                hook=next(h for h in hooks if h['start_offset']<=offset<h['end_offset'])
                # Transparent, shaped hook artwork only. Never resize/pad the base frame.
                from .core import Blocked
                layout=hook.get('scene_layouts',[])
                row=next((r for r in layout if r['start_offset']<=offset<r['end_offset']),None)
                if not row:raise Blocked('Full-bleed hook requires reviewed scene-local crown-safe placement')
                self.paste_text(frame,row['atlas_text'],int(row['y']),int(row['width']),1.0)
        return frame

def frame_sequence(fn,start,count):
    """Bound frame buffers and CPU workers inside the one admitted render job."""
    # A 1080p frame passes through several float32 working buffers.  Keeping
    # twelve frames in flight can exhaust RAM when the production tower is
    # also hosting models and Chrome sessions.  The environment override lets
    # an idle tower scale up, while the safe default remains resumable.
    import os
    batch=max(1,int(os.environ.get('DIVYA_RENDER_FRAME_BATCH','2')))
    workers=max(1,min(batch,int(os.environ.get('DIVYA_RENDER_WORKERS','2'))))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for offset in range(0,count,batch):
            yield from pool.map(fn,(start+n/30 for n in range(offset,min(count,offset+batch))))

_NVENC_AVAILABLE=None

def _encoder_args():
    """Use installed NVENC when healthy, otherwise retain a local CPU path."""
    global _NVENC_AVAILABLE
    if _NVENC_AVAILABLE is None:
        probe=['ffmpeg','-y','-v','error','-f','lavfi','-i','color=s=64x64:d=0.04',
               '-frames:v','1','-c:v','h264_nvenc','-f','null','-']
        _NVENC_AVAILABLE=subprocess.run(probe,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                        env=_ffmpeg_env(probe)).returncode==0
    if _NVENC_AVAILABLE:
        return ['-c:v','h264_nvenc','-preset','p5','-cq','19','-b:v','0']
    return ['-c:v','libx264','-preset','fast','-crf','19']

def short_audio_filters(duration,last_release,first_vocal=.04):
    """Only fade inside measured pre-vocal and post-release padding."""
    filters=[]
    lead=max(0.,float(first_vocal))
    if lead>0:filters.append(f'afade=t=in:d={min(.04,lead)}')
    tail=max(0.,duration-last_release)
    # Tiny atempo/mux padding is not measured instrumental release room.
    if tail>.01+1e-9:
        fade=min(.65,tail)
        filters.append(f'afade=t=out:st={max(last_release,duration-fade)}:d={fade}')
    return ','.join(filters) or 'anull'

def encode_frames(target,width,height,frames,seconds,log):
    cmd=['ffmpeg','-y','-v','error','-f','rawvideo','-pix_fmt','bgr24','-s',f'{width}x{height}','-r','30','-i','-','-an','-t',f'{seconds:.6f}',*_encoder_args(),'-pix_fmt','yuv420p','-movflags','+faststart',str(target)]
    with log.open('a') as err:
        proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stderr=err,env=_ffmpeg_env(cmd))
        try:
            for frame in frames:proc.stdin.write(frame.tobytes())
        finally:proc.stdin.close()
        if proc.wait():raise RuntimeError('NVENC render failed; inspect '+str(log))

def main():
    cv2.setNumThreads(1)
    ap=argparse.ArgumentParser();ap.add_argument('--root',type=Path,required=True);ap.add_argument('--proof',action='store_true');ap.add_argument('--unbranded',action='store_true');ap.add_argument('--shorts-only',action='store_true');ap.add_argument('--reaction-shorts',action='store_true');ap.add_argument('--long-only',action='store_true');ap.add_argument('--long-motion',action='store_true');ap.add_argument('--short-id',choices=['short-01','short-02']);ap.add_argument('--review-export',action='store_true');ap.add_argument('--audio-only',action='store_true');ap.add_argument('--silent-sha256');args=ap.parse_args()
    if args.audio_only and (not args.shorts_only or not args.short_id or not args.silent_sha256):raise ValueError('Audio-only recovery requires one Short, Shorts-only mode and exact silent picture SHA')
    root=args.root.resolve()
    from .release_quality import require_no_hold
    require_no_hold(root)
    if args.review_export:
        from .core import selected_music,Blocked
        receipt=read(root/'runtime/music-request.json')
        if (receipt.get('provider')!='Suno' or receipt.get('owner_listening_approved') is not True
                or receipt.get('operation') not in {'reuse_owner_selected_existing_song','generated_owner_approved_song'}
                or receipt.get('audio_sha256')!=digest(selected_music(root))):
            raise Blocked('Review export requires the exact owner-selected Suno recording')
        if receipt.get('operation')=='generated_owner_approved_song':
            from .release_quality import require_music_content_review
            require_music_content_review(root)
        write(root/'reviews/review-export.json',{'status':'PRIVATE_REVIEW_ONLY','public_release_allowed':False,
              'audio_sha256':receipt['audio_sha256'],'caption_review':'ASR_ALIGNED_NOT_LISTENING_CERTIFIED'})
    if not args.proof and not args.review_export:
        from .release_quality import require_music_content_review
        require_music_content_review(root)
    if args.long_motion and not args.long_only:
        ap.error('The enhanced landscape revision is a Long-only export')
    if args.reaction_shorts and not args.shorts_only:
        ap.error('The reaction revision is a Shorts-only export')
    out=root/('edit/shorts-sita-reactions-v2' if args.reaction_shorts else 'edit/long-motion-v2' if args.long_motion else 'edit/unbranded' if args.unbranded else 'edit/v2')
    out.mkdir(parents=True,exist_ok=True)
    if args.shorts_only and not args.audio_only:
        from .devotional_hooks import build_atlas,hook_tile_spec
        from .render import cards_module
        from .core import artifact,Blocked
        atlas_file=root/'edit/v2/caption-atlas.json'
        atlas=read(atlas_file)
        raw_plan=read(root/'edit/v2/vocals-first-plan.json')
        if not raw_plan.get('local_derivative_sources'):
            cuts=raw_plan['shorts']
            existing={x['text']:x for x in atlas}
            specs=[hook_tile_spec(h) for cut in cuts for h in cut.get('hook_overlays',[])]
            if any(x['text'] not in existing for x in specs):
                from .short_render_source import validate_plan
                validate_plan(root)
                before=fingerprint(cuts)
                with cards_module(read(root/'config.json')).CardRenderer() as renderer:
                    build_atlas(root,cuts,renderer.page,atlas)
                if fingerprint(cuts)!=before:raise Blocked('Updated hooks need a reviewed plan')
                existing={x['text']:x for x in atlas}
                for spec in specs:
                    item=existing[spec['text']]
                    if item['file']!=spec['file'] or digest(artifact(root,item['file']))!=item['sha256']:
                        raise Blocked('Rendered hook tile not bound to plan')
                write(atlas_file,atlas)
    prominent=not args.shorts_only and read(root/'mission.json').get('prominent_landscape_motion') is True
    motion=Revision(root,'' if args.unbranded else 'D I V Y A',long_motion=args.long_motion or prominent)
    beatmap=read(root/'edit/v2/beat-map.json')
    from .core import selected_music
    music=selected_music(root)
    from .scene_overlays import spec as overlay_spec
    write(out/'scene-manifest.json',{'distinct_images':len(motion.bank),'shots':[{'start':a,'end':b,'asset':str(motion.bank[i]),'sha256':digest(motion.bank[i]),'devotional_overlays':overlay_spec(motion.overlay_scenes[i])} for a,b,i in zip(motion.bounds,motion.bounds[1:],motion.order)],'source_music':digest(music),'additional_music_credits':0})
    if args.long_motion or prominent:
        motion.write_long_motion_proof(out)
    for t in [3,9,20,27,34,40,49,60,80,92,130,160]:
        if t<motion.duration:cv2.imwrite(str(out/f'proof-{t:03}.jpg'),motion.frame(t))
    if not args.long_motion:
        cv2.imwrite(str(out/'portrait-proof.jpg'),motion.portrait(min(52,motion.duration/2)))
    if args.proof:return
    # New renders must use the measured vocal-first plan; historic exports stay intact.
    from .shorts_policy import validate_cut, validate_retention_hooks, validate_pair_sections
    from .core import Blocked
    plan_path=root/'edit/v2/vocals-first-plan.json'
    if args.long_only:
        plan={**beatmap,'shorts':[]}
        beatmap=plan
    else:
        if not plan_path.exists():raise Blocked('RAAG shorts_plan required before rendering')
        plan=read(plan_path)
        if plan.get('source_sha256')!=digest(music) or plan.get('cue_sha256')!=digest(root/'edit/v2/caption-cues.json'):
            raise Blocked('Vocal-first plan is stale')
        from .short_opening import evidence,gate,VERSION
        if plan.get('shorts_policy')!=VERSION:raise Blocked('Current Short audio-opening policy plan required')
        admission={}
        if plan.get('local_derivative_sources'):
            from .short_render_source import require_admission
            admission=require_admission(root,plan)
        ev=None if plan.get('local_derivative_sources') else evidence(root,music,motion.cues)
        validate_pair_sections(plan['shorts'],motion.cues,motion.mission.get('sections'),allow_final_resolution=admission.get('allow_final_resolution',False))
        for cut in plan['shorts']:
            from .portrait_story_motion import require_storyboard_policy
            require_storyboard_policy(root,cut)
            maximum_tail_seconds=1.
            if cut.get('audio_edit_map'):
                from .short_render_source import verify
                maximum_tail_seconds=verify(root,cut)['maximum_tail_seconds']
            elif not gate(root,cut,motion.cues,ev)['allowed']:raise Blocked('Short audio opening no longer eligible')
            validate_cut(cut,motion.cues,plan['beats'],float(_probe(music)['format']['duration']),
                         maximum_tail_seconds=maximum_tail_seconds)
            validate_retention_hooks(cut)
        beatmap=plan
    signature=fingerprint({'word_marker':motion.word_marker,'hook_code':digest(Path(__file__).with_name('devotional_hooks.py')),'framing_code':digest(Path(__file__).with_name('portrait_follow.py')),'hook_package':read(root/'review-package/devotional-emotion-hooks.json') if beatmap.get('shorts') else None,'overlay_code':digest(Path(__file__).with_name('scene_overlays.py')),'scene_overlay_plan':[overlay_spec(scene) for scene in motion.overlay_scenes],'editorial_profile':motion.profile,'code':digest(Path(__file__)),'parent':digest(Path(__file__).with_name('local_finish.py')),'brand_label':motion.brand_label,'images':[digest(p) for p in motion.bank],'atlas':read(root/'edit/v2/caption-atlas.json'),'beats':beatmap,'cues':motion.cues})
    chunks=out/'chunks';chunks.mkdir(exist_ok=True);paths=[]
    for start in ([] if args.shorts_only else range(0,math.ceil(motion.duration),15)):
        seconds=min(15,motion.duration-start)
        p=chunks/f'part-{start:03}.mp4';rec=p.with_suffix('.json');paths.append(p)
        if p.exists() and rec.exists() and read(rec).get('signature')==signature and read(rec).get('sha256')==digest(p):continue
        print(f'V2 rendering {start}–{start+15}s',flush=True)
        tmp=p.with_name(p.stem+'.partial.mp4')
        encode_frames(tmp,W,H,frame_sequence(motion.frame,start,math.ceil(seconds*30)),seconds,out/'encode.log')
        tmp.replace(p);write(rec,{'signature':signature,'sha256':digest(p),'additional_credits':0})
    target=out/('master.mp4' if motion.profile else 'shiva-sharan-v2.mp4')
    if args.reaction_shorts:
        revised_long=root/'edit/long-motion-v2/master.mp4'
        target=revised_long if revised_long.is_file() else root/'edit/unbranded/master.mp4'
    if not args.shorts_only:
        listing=chunks/'concat.txt';listing.write_text('\n'.join("file '"+p.name+"'" for p in paths),encoding='utf-8')
        _run(['ffmpeg','-y','-v','error','-f','concat','-safe','0','-i',str(listing),'-i',str(root/'audio/master.wav'),'-t',str(motion.duration),'-map','0:v','-map','1:a','-c:v','copy','-c:a','aac','-b:a','320k','-movflags','+faststart',str(target)])
        # Three YATRA-style bell-click subscribe cards on the long-form only.
        from .subscribe_cta import apply as apply_subscribe_cta
        apply_subscribe_cta(root,target,W,H,audio=root/'audio/master.wav')
    elif not target.exists():raise Blocked('Existing long-form required for Shorts-only correction')
    outputs=[target]
    for short_number,short in enumerate(beatmap['shorts'],1):
        if args.short_id and short['id']!=args.short_id:
            existing=out/(short['id']+'-v2.mp4')
            if not args.shorts_only or not existing.is_file():raise Blocked('Single Short correction requires existing complete exports')
            outputs.append(existing)
            continue
        motion.active_short=short
        start=short['start'];end=short['end'];duration=end-start
        derivative=None
        if short.get('audio_edit_map'):
            from .short_render_source import verify,source_time
            derivative=verify(root,short);short['_render_edit']=derivative['edit'];duration=derivative['edit']['output_duration']
        silent=out/(short['id']+'-silent.mp4');dest=out/(short['id']+'-v2.mp4')
        print(f"Rendering {short['id']} musical excerpt {start:.3f}–{end:.3f}",flush=True)
        portrait_fn=(lambda offset:motion.portrait(source_time(offset,derivative['edit']),output_offset=offset)) if derivative else motion.portrait
        if args.audio_only:
            edge=read(dest.with_suffix('.edge.json'))
            if edge.get('rendered_sha256')!=digest(dest) or edge.get('source_sha256')!=digest(music) or digest(silent)!=args.silent_sha256:
                raise Blocked('Audio-only recovery requires unchanged completed source and silent picture')
            import shutil
            archive=out/'audio-edge-history'/digest(dest);archive.mkdir(parents=True,exist_ok=True)
            for path in (dest,dest.with_suffix('.edge.json'),dest.with_suffix('.subscribe.json'),out/'qa.json'):
                if path.exists():shutil.copy2(path,archive/path.name)
            for name in (f'reel-{short_number}.mp4',f'clean-master-{short_number}.json'):
                path=root/'edit/meta-original'/name
                if path.exists():shutil.copy2(path,archive/name)
        else:
            encode_frames(silent,1080,1920,frame_sequence(portrait_fn,0 if derivative else start,math.ceil(duration*30)),duration,out/'encode.log')
        # Tiny entrance fade avoids clicks; ending fade starts only after complete vocal release.
        last_release=(derivative['edit']['transformed_cues'][-1]['end'] if derivative else max(c['end'] for c in motion.cues if c['start']>=start and c['end']<=end))
        tail=max(0.0,(duration if derivative else end)-last_release)
        first_vocal=(derivative['edit']['transformed_cues'][0]['start'] if derivative else max(0,min(c['start'] for c in motion.cues if c['end']>start)-start))
        af=short_audio_filters(duration,last_release if derivative else last_release-start,first_vocal)
        _run(['ffmpeg','-y','-v','error','-i',str(silent),'-ss',str(0 if derivative else start),'-i',str(derivative['audio_path'] if derivative else root/'audio/master.wav'),'-t',str(duration),'-map','0:v','-map','1:a','-c:v','copy','-af',af,'-c:a','aac','-b:a','256k','-movflags','+faststart',str(dest)])
        # Keep a clean original-audio social master BEFORE YouTube's subscribe
        # treatment. Meta delivery must never remove/replace the song merely
        # because a YouTube CTA needs different platform packaging.
        if motion.mission.get('composition_type')=='original_bhajan':
            import shutil
            social=root/'edit/meta-original';social.mkdir(parents=True,exist_ok=True)
            clean=social/f'reel-{short_number}.mp4';shutil.copy2(dest,clean)
            write(social/f'clean-master-{short_number}.json',{
                'media_sha256':digest(clean),'contains_youtube_subscribe':False,
                'contains_youtube_library_audio':False,'platform_watermark_free':True,
                'source_audio_sha256':digest(music),'source_cut':short,
                'original_audio_preserved':True,'source':'canonical pre-CTA encoder output'})
        # Original songs keep their vocals and music under the shared cursor,
        # subscribe button and bell; the library workflow's SFX-only path is
        # deliberately separate.
        from .subscribe_cta import apply_original_short
        apply_original_short(root,dest,seconds=duration)
        write(dest.with_suffix('.edge.json'),{'source_sha256':digest(music),'start':start,'end':end,'duration':duration,'last_measured_release':last_release,'tail':tail,'audio_filter':af,'first_measured_vocal':first_vocal,'silent_picture_sha256':digest(silent),'audio_only_recovery':args.audio_only,'rendered_sha256':digest(dest),'phonetic_boundary_certified':False,'owner_cadence_exception':short.get('audio_opening_gate',{}).get('status')})
        short.pop('_render_edit',None)
        outputs.append(dest)
    reports=[]
    for p in outputs:
        _run(['ffmpeg','-v','error','-xerror','-i',str(p),'-f','null','-'])
        info=_probe(p);level=loudness(p);assert float(level['input_tp'])<-.9
        assert any(s['codec_type']=='audio' for s in info['streams'])
        from .video_qa import audit
        reports.append({'path':str(p),'duration':info['format']['duration'],'sha256':digest(p),'loudness':level,'full_decode':'PASS','av_motion_qa':audit(p,portrait=p!=target)})
    thumb=motion.images[1].copy();thumb[810:1080]=(thumb[810:1080]*.18).astype(np.uint8)
    motion.paste_text(thumb,motion.display_title,820,1680)
    devotional_label=(f"{str(motion.mission.get('deity') or 'DEVOTIONAL').upper()} AARTI"
                      if motion.mission.get('composition_type')=='traditional_aarti' else
                      f"{str(motion.mission.get('deity') or 'DEVOTIONAL').upper()} DEVOTIONAL")
    cv2.putText(thumb,('D I V Y A  |  ' if motion.brand_label else '')+devotional_label,
                (635,1045),cv2.FONT_HERSHEY_SIMPLEX,.7,(225,230,238),1,cv2.LINE_AA)
    cv2.imwrite(str(out/'thumbnail-v2.jpg'),cv2.resize(thumb,(1280,720)))
    (out/'lyrics.hi.srt').write_text('\n\n'.join(f"{i}\n{_timestamp(c['start'],True)} --> {_timestamp(c['end'],True)}\n{c['text']}" for i,c in enumerate(motion.cues,1))+'\n',encoding='utf-8')
    approval_path=root/'reviews/user-pronunciation-approval.json'
    approval=read(approval_path) if approval_path.exists() else {}
    listening_review='USER_APPROVED' if approval.get('approved') and approval.get('audio_sha256')==beatmap.get('source_sha256') else 'PENDING'
    write(out/('long-only-qa.json' if args.long_only else 'qa.json'),{'output_role':'long_only' if args.long_only else 'all','all_three_ready':False if args.long_only else len(reports)==3,'outputs':reports,'shorts_plan_sha256':None if args.long_only else digest(plan_path),'short_layout_override_sha256':digest(root/'reviews/short-layout-overrides.json') if (root/'reviews/short-layout-overrides.json').exists() else None,'caption_renderer':'Chromium complex-script shaping','portrait_policy':'deity-follow-v1','distinct_images':len(motion.bank),'shots':len(motion.order),'shorts':beatmap['shorts'],'listening_review':listening_review,'listening_review_receipt':str(approval_path.relative_to(root)) if listening_review=='USER_APPROVED' else None,'review_export':args.review_export,'public_release_allowed':False,'published':False,'additional_music_credits':0})
    print('V2 exports complete',flush=True)

if __name__=='__main__':main()
