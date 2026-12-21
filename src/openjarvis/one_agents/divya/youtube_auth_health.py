"""Independent, cached Shloka API authorization health; never browser login proof."""
import os,time,json,urllib.error
from pathlib import Path
from .core import read,write,digest,fingerprint

def check(root, cache_path, *, now=None, client_factory=None):
    now=time.time() if now is None else now
    root=Path(root);cache_path=Path(cache_path);config=read(root/'config.json')
    credential=Path(config.get('oauth_refresh_file',''))
    if config.get('channel_id')!='UCBT4mvZShb768lDFc6NcUvw' or not credential.is_file():
        return {'status':'API_AUTH_UNVERIFIED','reason':'Missing exact Shloka credential/channel binding'}
    binding=fingerprint({'credential_sha256':digest(credential),'channel_id':config['channel_id'],'uploader_script':config.get('uploader_script')})
    previous=read(cache_path) if cache_path.exists() else {}
    if previous.get('credential_binding_sha256')==binding:
        if previous.get('status')=='API_AUTH_BLOCKED' or now-previous.get('checked_at_epoch',0)<300:
            return {**previous,'cached':True}
    os.environ.pop('SSLKEYLOGFILE',None)
    result={'credential_binding_sha256':binding,'checked_at_epoch':now,'browser_login_independent':True,'cached':False}
    try:
        if client_factory is None:
            from .publishing import client
            client_factory=client
        _,_,scopes,channel=client_factory(root)
        required={'https://www.googleapis.com/auth/youtube.upload','https://www.googleapis.com/auth/youtube.force-ssl'}
        if channel.get('id')!=config['channel_id'] or not required.issubset(set(scopes)):
            raise ValueError('channel_or_scope_mismatch')
        result.update(status='API_AUTH_READY',channel_id=channel['id'])
    except urllib.error.HTTPError as exc:
        try:data=json.loads(exc.read());reason=str(data.get('error',''))
        except Exception:reason=''
        auth_reason=any(value in reason for value in ('invalid_grant','access_denied','invalid_token','authError','insufficientPermissions','insufficient_scope','UNAUTHENTICATED'))
        blocked=exc.code==401 or auth_reason
        result.update(status='API_AUTH_BLOCKED' if blocked else 'API_AUTH_UNVERIFIED',http_status=exc.code,
                      reason='invalid_grant' if 'invalid_grant' in reason else 'access_denied' if 'access_denied' in reason else 'provider_authorization_error')
    except Exception as exc:
        result.update(status='API_AUTH_UNVERIFIED',reason=type(exc).__name__)
    write(cache_path,result);return result
