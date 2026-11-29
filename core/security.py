"""Client IP detection for login throttling (django-axes)."""

from django.conf import settings


def client_ip(request) -> str:
    """The real client IP, not one the client can choose.

    Proxies *append* to X-Forwarded-For, so everything to the left of the
    entries added by our own proxies was supplied by the client and can be
    forged. With TRUSTED_PROXY_HOPS = 1 (Heroku's router), the client is the
    last entry; behind Cloudflare -> Heroku (2 hops), the second to last.
    With 0 hops (local development) REMOTE_ADDR is used.
    """
    hops = settings.TRUSTED_PROXY_HOPS
    if hops > 0:
        forwarded = [p.strip() for p in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if p.strip()]
        if len(forwarded) >= hops:
            return forwarded[-hops]
    return request.META.get("REMOTE_ADDR", "")
