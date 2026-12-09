"""Shared local-only boundary; no business database dependency."""
from urllib.parse import urlsplit
from fastapi import HTTPException,Request


def require_local_operator(request: Request):
    local = {'127.0.0.1','::1','localhost'}
    origin = request.headers.get('origin')
    forwarded = request.headers.get('x-forwarded-for','')
    try:
        origin_allowed = not origin or urlsplit(origin).hostname in local
        host_allowed = request.url.hostname in local
    except ValueError:
        origin_allowed = host_allowed = False
    if (not request.client or request.client.host not in local or not host_allowed or not origin_allowed
            or request.headers.get('sec-fetch-site') == 'cross-site'
            or (forwarded and any(host.strip() not in local for host in forwarded.split(',')))):
        raise HTTPException(403,'local_operator_required')
