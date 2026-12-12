"""Live native music/marker alignment using actual container presentation clocks."""
import numpy as np


def clock(path):
    import av
    with av.open(str(path)) as c:
        frame=next(c.decode(audio=0))
        if frame.pts is None:raise ValueError('Audio timestamp missing')
        return float(frame.pts*frame.time_base)


def evaluate(rows,target):
    valid=[r['excerpt'] for r in rows if r['visual_correlation']>.8 and r['audio_correlation']>=.8
           and not r.get('visual_time_ambiguous',False)]
    return {'checks':rows,'target_excerpt_start':target,
        'excerpt_start_median':float(np.median(valid)) if valid else None,
        'sync_verified':bool(len(valid)>=5 and max(abs(v-target) for v in valid)<.18),
        'clock_basis':'container_presentation_timestamps','diagnostic_only':True}


def evaluate_regions(reports,target):
    """Require agreement on timestamps independently identifiable in every ROI.

    An image/line plateau cannot identify one instant. Preserve such windows
    as unresolved diagnostics; never turn them into positive sync evidence.
    All jointly identifiable windows retain the original 180ms limit.
    """
    if len(reports)<2:raise ValueError('At least two independent regions required')
    indexed=[{round(row['capture_time'],5):row for row in report['checks']} for report in reports]
    common=sorted(set.intersection(*(set(rows) for rows in indexed)))
    clear=[];ambiguous=[]
    for at in common:
        rows=[region[at] for region in indexed]
        if any(row.get('visual_time_ambiguous') for row in rows):
            ambiguous.append(at);continue
        if all(row['visual_correlation']>.8 and row['audio_correlation']>=.8 for row in rows):
            clear.append({'capture_time':at,'offsets':[row['excerpt'] for row in rows]})
    coverage=clear[-1]['capture_time']-clear[0]['capture_time'] if clear else 0
    passed=bool(len(clear)>=5 and coverage>=10 and
                all(abs(offset-target)<.18 for row in clear for offset in row['offsets']))
    return {'sync_verified':passed,'jointly_identifiable_samples':clear,
            'ambiguous_windows_not_counted_as_pass':ambiguous,'supported_seconds_span':coverage,
            'maximum_allowed_error_seconds':.18,'target_excerpt_start':target,
            'method':'Independent caption and lower-frame regions; shared unambiguous timestamp intersection',
            'raw_region_reports_retained':True,'diagnostic_only':True}


def audit_preview(master, reference, capture, target, geometry):
    import cv2
    from scipy.signal import correlate
    from faster_whisper.audio import decode_audio
    cv2.setNumThreads(2);sr=4000
    x=decode_audio(str(reference),sampling_rate=sr);y=decode_audio(str(capture),sampling_rate=sr)
    ro=clock(reference);co=clock(capture)
    if not len(y) or float(np.sqrt(np.mean(y*y)))<.001:
        return evaluate([],target)
    def vector(frame):
        x=cv2.resize(cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY),(120,64)).astype(np.float32).reshape(-1)
        x-=x.mean();return x/max(float(np.linalg.norm(x)),1e-8)
    crop=geometry.get('master_crop',[150,450,930,850]);x1,y1,x2,y2=crop
    video=cv2.VideoCapture(str(master));fps=video.get(cv2.CAP_PROP_FPS);refs=[];times=[];i=0
    while True:
        ok,f=video.read()
        if not ok:break
        if i%2==0:refs.append(vector(f[y1:y2,x1:x2]));times.append(i/fps)
        i+=1
    video.release()
    if not refs:raise ValueError('No visual reference frames')
    refs=np.stack(refs);video=cv2.VideoCapture(str(capture));rows=[]
    # Container seeks can land on a neighbouring decoded frame. Preserve the
    # actual decoded frame times, as in the proven pilot checker. Retain only
    # small crop vectors rather than gigabytes of full phone frames.
    captured=[];captured_times=[]
    while True:
        ok,f=video.read()
        if not ok:break
        scale=f.shape[1]/1080;offset=geometry.get('phone_video_top',90)
        sample=f[round((offset+y1)*scale):round((offset+y2)*scale),round(x1*scale):round(x2*scale)]
        captured.append(vector(sample));captured_times.append(video.get(cv2.CAP_PROP_POS_MSEC)/1000)
    video.release()
    if not captured:return evaluate([],target)
    captured_times=np.asarray(captured_times)
    sums=np.concatenate(([0.],np.cumsum(x.astype(float))))
    squares=np.concatenate(([0.],np.cumsum(x.astype(float)**2)))
    for at in np.arange(0,max(0,len(y)/sr-1.5),1.):
        b=y[round(at*sr):round((at+1.5)*sr)];b=b-b.mean();energy=np.sum(b*b)
        if energy<1e-7:continue
        n=len(b);e=np.maximum(squares[n:]-squares[:-n]-(sums[n:]-sums[:-n])**2/n,1e-12)
        scores=correlate(x,b,mode='valid',method='fft')/np.sqrt(e*energy)
        where=int(np.argmax(scores));audio_score=float(scores[where])
        if audio_score<.8:continue
        timestamp=float(at)+co+.75
        capture_index=int(np.argmin(np.abs(captured_times-timestamp)))
        visual=refs@captured[capture_index];idx=int(visual.argmax())
        # A preserved still image can match several seconds equally well.
        # Its visual content cannot identify one presentation timestamp. Keep
        # it as diagnostic evidence but don't treat the first tied frame as
        # proof of a growing audio offset. Moving, identifiable samples must
        # still independently meet the original five-sample /180ms gate.
        aliases=np.flatnonzero((refs@refs[idx])>.99995)
        ambiguous=bool(len(aliases)>1 and times[int(aliases[-1])]-times[int(aliases[0])]>.35)
        rows.append({'capture_time':timestamp,'visual_correlation':float(visual[idx]),
                     'audio_correlation':audio_score,'excerpt':where/sr+ro+.75-times[idx],
                     'visual_time_ambiguous':ambiguous})
    return evaluate(rows,target)
