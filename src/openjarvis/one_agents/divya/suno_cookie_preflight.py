"""Dismiss only Suno's observed optional-cookie layer via normal controls."""
from .core import Blocked

def reject_optional_cookies(page):
    dialog=page.locator('#cmp-first-layer')
    if not dialog.count() or not dialog.is_visible():
        return {'status':'NO_VISIBLE_OPTIONAL_COOKIE_LAYER','create_clicked':False}
    deny=dialog.get_by_role('button',name='Deny all optional cookies',exact=True)
    if not deny.count() or not deny.is_visible():
        deny=dialog.get_by_role('button',name='Reject All',exact=True)
    if deny.count()!=1 or not deny.is_visible() or not deny.is_enabled():
        raise Blocked('SUNO_OPTIONAL_COOKIE_REVIEW_REQUIRED: ordinary Reject All control unavailable; no Create submitted')
    try:
        deny.click(timeout=5000)
        dialog.wait_for(state='hidden',timeout=5000)
        if dialog.is_visible():raise RuntimeError('Cookie layer remains visible')
    except Exception as exc:
        raise Blocked('SUNO_OPTIONAL_COOKIE_DISMISSAL_REQUIRED: optional-cookie overlay still blocks normal UI; no Create submitted') from exc
    return {'status':'OPTIONAL_COOKIES_REJECTED','normal_control_clicks':1,'create_clicked':False,
            'accepted_optional_cookies':False}
