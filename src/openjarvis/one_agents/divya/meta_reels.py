"""Shloka-only Meta Reel adapter, using the existing per-brand account guard.

Official API contracts reviewed 2026-12-05. No global/ImagineIndia token fallback.
Every write phase is journaled by the outbox before the network request.
"""
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlparse
from openjarvis.core import social_accounts

SOCIAL_CHANNEL='shloka-by-shloka'


class UnknownOutcome(RuntimeError):pass
class ReadFailure(RuntimeError):pass
class PublishBlocked(RuntimeError):pass


def verified_account(platform,binding,version='v27.0'):
    login=binding.get('login','instagram')
    account=social_accounts.resolve_for_post(SOCIAL_CHANNEL,platform,
        verify=not (platform=='instagram' and login=='facebook'))
    if account.account_id!=binding.get('account_id') or not account.expected_identity:
        raise PublishBlocked('Vault account does not match this bound Shloka target')
    expected=str(binding.get('expected_identity') or '').lstrip('@').casefold()
    if not expected or account.expected_identity.lstrip('@').casefold()!=expected:
        raise PublishBlocked('Vault expected identity does not match the Shloka target')
    host='graph.instagram.com' if platform=='instagram' and login=='instagram' else 'graph.facebook.com'
    base=f'https://{host}/{version}'
    if platform=='instagram' and login=='facebook':
        live,error=social_accounts._graph_identity(base,account.account_id,account.token,'username')
        if not live or live.lstrip('@').casefold()!=expected:
            raise PublishBlocked('Instagram Facebook-Login identity verification failed')
    return account,base


class Graph:
    def request(self,method,url,token,*,data=None,params=None,upload=None,offset=0):
        import requests
        headers={'Authorization':('OAuth ' if upload else 'Bearer ')+token}
        stream=None
        try:
            if upload:
                path=Path(upload);stream=path.open('rb');stream.seek(offset)
                headers.update({'offset':str(offset),'file_size':str(path.stat().st_size),
                                'Content-Type':'application/octet-stream'})
            response=requests.request(method,url,headers=headers,json=data if not upload else None,
                 params=params,data=stream,timeout=(15,180))
            if response.status_code>=400:
                # Do not persist raw Graph errors: they may contain sensitive URLs.
                error=f'Meta HTTP {response.status_code}'
                if method=='GET':raise ReadFailure(error)
                if 400<=response.status_code<500 and response.status_code not in {408,429}:
                    raise PublishBlocked(error)
                raise UnknownOutcome(error)
            body=response.json()
            if not isinstance(body,dict) or body.get('error'):
                raise UnknownOutcome('Meta response did not confirm the requested operation')
            return body
        except (PublishBlocked,UnknownOutcome,ReadFailure):raise
        except Exception as exc:
            if method=='GET':raise ReadFailure('Meta read failed: '+type(exc).__name__) from exc
            raise UnknownOutcome('Meta write outcome unknown: '+type(exc).__name__) from exc
        finally:
            if stream:stream.close()


def verify_mobile_owner(platform,binding,remote_id,version='v27.0'):
    """Read back recent media from the live verified target, never trust a local claim alone."""
    account,base=verified_account(platform,binding,version)
    edge='media' if platform=='instagram' else 'videos'
    fields='id,permalink,media_product_type' if platform=='instagram' else 'id,permalink_url,published'
    response=Graph().request('GET',base+'/'+account.account_id+'/'+edge,account.token,
                             params={'fields':fields,'limit':100})
    row=next((r for r in response.get('data',[]) if str(r.get('id'))==str(remote_id)),None)
    if not row:raise PublishBlocked('Remote Reel was not found on the verified target account')
    if platform=='instagram' and row.get('media_product_type')!='REELS':
        raise PublishBlocked('Remote Instagram media is not a Reel')
    if platform=='facebook' and row.get('published') is not True:
        raise PublishBlocked('Remote Facebook video is not confirmed published')
    permalink=row.get('permalink') or row.get('permalink_url')
    if not permalink:raise PublishBlocked('Remote Reel permalink is not yet available')
    return permalink


class ReelAdapter:
    def __init__(self,platform,binding,version='v27.0',graph=None,resolver=verified_account):
        self.platform=platform;self.binding=binding;self.version=version
        self.account,self.base=resolver(platform,binding,version)
        self.graph=graph or Graph()

    def _call(self,method,path,**kwargs):
        return self.graph.request(method,self.base+'/'+path,self.account.token,**kwargs)

    def instagram_link(self, item, state):
        if state.get('media_id'):
            return self._call('GET', state['media_id'], params={'fields':'id,permalink'})
        if not state.get('created_at') or not item.get('caption'):
            return {}
        recent = self._call('GET', self.account.account_id+'/media',
                            params={'fields':'id,caption,media_product_type,permalink,timestamp','limit':30})
        expected = datetime.fromisoformat(state['created_at'])
        hits = [row for row in recent.get('data', []) if row.get('caption') == item['caption']
                and row.get('media_product_type') == 'REELS' and row.get('timestamp')
                and datetime.fromisoformat(row['timestamp']) >= expected]
        return hits[0] if len(hits) == 1 else {}

    def reconcile(self,item,checkpoint,persist):
        """Read only. Never resend publish while investigating a lost response."""
        state=dict(checkpoint);remote=state.get('remote_id')
        if not remote:return {'status':'UNKNOWN','reason':'No remote id; manual creation reconciliation required'}
        if self.platform=='facebook':
            response=self._call('GET',remote,params={'fields':'status,permalink_url'})
            status=response.get('status',{})
            if status.get('publishing_phase',{}).get('publish_status')=='published':
                state.update(phase='published',media_id=remote,permalink=response.get('permalink_url'));persist(state)
                return {'status':'PUBLISHED','checkpoint':state}
            if state.get('phase')=='upload_sent':
                state['phase']='upload_pending';persist(state)
                return {'status':'RETRY','delay':30,'checkpoint':state}
            if state.get('phase')=='processing':
                return {'status':'RETRY','delay':20,'checkpoint':state}
        else:
            response=self._call('GET',remote,params={'fields':'status_code,status'})
            if response.get('status_code')=='PUBLISHED':
                details = self.instagram_link(item, state)
                if item.get('universe_flight') and not details.get('permalink'):
                    return {'status':'UNKNOWN','checkpoint':state,'reason':'Published container is waiting for an exact Reel link'}
                if details.get('permalink'):
                    state.update(media_id=details.get('id'),permalink=details['permalink'])
                state['phase']='published';persist(state)
                return {'status':'PUBLISHED','checkpoint':state}
            if state.get('phase') in {'processing', 'upload_sent'} and response.get('status_code') == 'FINISHED':
                state['phase'] = 'processing'; persist(state)
                return {'status':'RETRY','delay':20,'checkpoint':state}
            if state.get('phase')=='processing':
                return {'status':'RETRY','delay':20,'checkpoint':state}
        return {'status':'UNKNOWN','checkpoint':state,'reason':'Publication not authoritatively reconciled; no write replayed'}

    def step(self,item,checkpoint,persist):
        """One durable phase. Unknown publish outcomes only enter read-back paths."""
        state=dict(checkpoint);phase=state.get('phase','new');account=self.account.account_id
        def save(**changes):state.update(changes);persist(state)
        if phase=='new':
            save(phase='create_sent')
            if self.platform=='facebook':
                response=self._call('POST',account+'/video_reels',data={'upload_phase':'start'})
                remote=str(response['video_id']);url=response['upload_url']
                parsed=urlparse(url)
                if parsed.scheme!='https' or parsed.hostname!='rupload.facebook.com':
                    raise PublishBlocked('Unexpected Meta upload host')
                save(phase='upload_pending',remote_id=remote,upload_url=url)
            else:
                data = {'media_type':'REELS','caption':item['caption'],'share_to_feed':True}
                local_upload = self.binding.get('login') == 'facebook'
                if local_upload:
                    data['upload_type'] = 'resumable'
                else:
                    data['video_url'] = item['public_video_url']
                response = self._call('POST', account+'/media', data=data)
                remote = str(response['id'])
                if local_upload:
                    url = response.get('uri') or f'https://rupload.facebook.com/ig-api-upload/{self.version}/{remote}'
                    parsed = urlparse(url)
                    if (parsed.scheme != 'https' or parsed.netloc != 'rupload.facebook.com'
                            or not parsed.path.startswith('/ig-api-upload/')
                            or parsed.path.rstrip('/').split('/')[-1] != remote
                            or parsed.query or parsed.fragment):
                        raise PublishBlocked('Unexpected Instagram resumable upload URI')
                    save(phase='upload_pending', remote_id=remote, upload_url=url, created_at=datetime.now(timezone.utc).isoformat(timespec='seconds'))
                else:
                    save(phase='processing', remote_id=remote, created_at=datetime.now(timezone.utc).isoformat(timespec='seconds'))
            return {'status':'RETRY','checkpoint':state,'delay':10}
        if phase=='create_sent':
            # A lost creation response has no remote id to reconcile safely.
            return {'status':'UNKNOWN','checkpoint':state,'reason':'Creation response lost; reconcile before retrying'}
        remote=state.get('remote_id')
        if not remote:raise PublishBlocked('Remote checkpoint id missing')
        if self.platform=='facebook':
            response=self._call('GET',remote,params={'fields':'status,permalink_url'})
            status=response.get('status',{});publishing=status.get('publishing_phase',{})
            if publishing.get('publish_status')=='published':
                save(phase='published',media_id=remote,permalink=response.get('permalink_url'))
                return {'status':'PUBLISHED','checkpoint':state}
            if phase in {'publish_sent','published','publish_confirm_pending'}:
                return {'status':'UNKNOWN','checkpoint':state,'reason':'Awaiting authoritative publish reconciliation'}
            uploading=status.get('uploading_phase',{})
            if status.get('video_status') in {'error','expired','upload_failed'}:
                raise PublishBlocked('Facebook reported a failed upload/processing phase')
            if phase in {'upload_pending','upload_sent'} and uploading.get('status') not in {'complete','completed'}:
                offset=int(uploading.get('bytes_transferred',uploading.get('bytes_transfered',0)));size=Path(item['media']).stat().st_size
                if not 0<=offset<=size:raise PublishBlocked('Invalid Facebook upload offset')
                if offset<size:
                    save(phase='upload_sent',offset=offset)
                    self.graph.request('POST',state['upload_url'],self.account.token,
                                       upload=item['media'],offset=offset)
                save(phase='processing')
                return {'status':'RETRY','checkpoint':state,'delay':15}
            # Meta starts encoding only after finish. A completed upload is enough to submit it.
            if uploading.get('status') not in {'complete','completed'} and status.get('video_status')!='ready':
                return {'status':'RETRY','checkpoint':state,'delay':20}
            save(phase='publish_sent')
            response=self._call('POST',account+'/video_reels',data={'upload_phase':'finish',
                'video_state':'PUBLISHED','video_id':remote,'title':item['title'],
                'description':item['caption'],'is_ai_generated':True})
            save(phase='publish_confirm_pending')
            return {'status':'RETRY','checkpoint':state,'delay':15}
        response=self._call('GET',remote,params={'fields':'status_code,status'})
        code=response.get('status_code')
        if phase == 'upload_pending':
            if code in {'ERROR', 'EXPIRED'}:
                raise PublishBlocked('Instagram container is ' + code)
            if code != 'FINISHED':
                save(phase='upload_sent')
                uploaded = self.graph.request('POST', state['upload_url'], self.account.token,
                                              upload=item['media'], offset=0)
                if uploaded.get('success') is not True:
                    raise UnknownOutcome('Instagram did not confirm the upload')
            save(phase='processing')
            return {'status':'RETRY','checkpoint':state,'delay':10}
        if code=='PUBLISHED':
            # Container publication is authoritative even if media_publish's
            # response was lost. Never create a duplicate to obtain a link.
            details = self.instagram_link(item, state)
            if item.get('universe_flight') and not details.get('permalink'):
                return {'status':'UNKNOWN','checkpoint':state,'reason':'Published container is waiting for an exact Reel link'}
            if details.get('permalink'):
                save(phase='published',media_id=details.get('id'),permalink=details['permalink'])
            else:
                save(phase='published')
            return {'status':'PUBLISHED','checkpoint':state}
        if phase in {'publish_sent','publish_confirm_pending','published'}:
            return {'status':'UNKNOWN','checkpoint':state,'reason':'Instagram publish outcome not yet reconciled'}
        if code in {'ERROR','EXPIRED'}:raise PublishBlocked('Instagram container is '+code)
        if code!='FINISHED':return {'status':'RETRY','checkpoint':state,'delay':20}
        save(phase='publish_sent')
        response=self._call('POST',account+'/media_publish',data={'creation_id':remote})
        save(phase='publish_confirm_pending',media_id=str(response['id']))
        return {'status':'RETRY','checkpoint':state,'delay':10}
