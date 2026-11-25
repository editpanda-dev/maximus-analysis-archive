"""Optional login (Supabase Auth, Kakao provider).

The web app signs users in with Supabase and sends the Supabase access token as
``Authorization: Bearer <token>``. This module turns that header into the
Supabase user id (a UUID) by asking Supabase who the token belongs to, so the
check works for both HS256 and asymmetric signing keys without holding a JWT
secret here.

- No header            -> None (anonymous, same behaviour as before login existed)
- Header, valid token  -> user id
- Header, bad token    -> 401
- Header, but SUPABASE_URL / SUPABASE_ANON_KEY missing, or Supabase unreachable -> 503

Only the user id is returned. Email, nickname and profile image stay in
Supabase Auth and are never copied into the feedback tables.
"""
import hashlib
import os
import time

import httpx
from fastapi import HTTPException

_CACHE_SECONDS = 300
_CACHE_MAX = 2000
_cache: dict[str, tuple[str, float]] = {}


def supabase_config() -> tuple[str, str] | None:
    url = os.environ.get('SUPABASE_URL', '').strip().rstrip('/')
    key = os.environ.get('SUPABASE_ANON_KEY', '').strip()
    return (url, key) if url and key else None


def _fetch_user_id(url: str, key: str, token: str) -> str | None:
    """Return the user id for a token, None if Supabase rejects it. Raises httpx.HTTPError on outage."""
    response = httpx.get(
        f'{url}/auth/v1/user',
        headers={'apikey': key, 'Authorization': f'Bearer {token}'},
        timeout=5.0,
    )
    if response.status_code in (401, 403):
        return None
    response.raise_for_status()
    user_id = response.json().get('id')
    return user_id if isinstance(user_id, str) and user_id else None


def user_id_from_header(authorization: str | None) -> str | None:
    if authorization is None or not authorization.strip():
        return None
    scheme, _, token = authorization.strip().partition(' ')
    token = token.strip()
    if scheme.lower() != 'bearer' or not token:
        raise HTTPException(401, 'Invalid authorization header')
    config = supabase_config()
    if config is None:
        raise HTTPException(503, 'Login is not configured on this deployment.')
    digest = hashlib.sha256(token.encode()).hexdigest()
    now = time.monotonic()
    cached = _cache.get(digest)
    if cached and cached[1] > now:
        return cached[0]
    try:
        user_id = _fetch_user_id(config[0], config[1], token)
    except (httpx.HTTPError, ValueError) as error:
        raise HTTPException(503, 'Login service is temporarily unavailable.') from error
    if user_id is None:
        raise HTTPException(401, 'Login has expired. Sign in again.')
    if len(_cache) >= _CACHE_MAX:
        _cache.clear()
    _cache[digest] = (user_id, now + _CACHE_SECONDS)
    return user_id


def require_user_id(authorization: str | None) -> str:
    user_id = user_id_from_header(authorization)
    if user_id is None:
        raise HTTPException(401, 'Login required')
    return user_id
