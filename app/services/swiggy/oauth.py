"""OAuth 2.1 + PKCE login to Swiggy MCP.

Discovery follows the MCP authorization spec: protected-resource metadata
(RFC 9728) -> authorization-server metadata (RFC 8414) -> Dynamic Client
Registration (RFC 7591, no client id to apply for) -> authorize with PKCE S256.
Tokens are stored encrypted (Fernet) on the user row.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
import time
from urllib.parse import urlencode, urlparse

import httpx
from cryptography.fernet import Fernet
from sqlalchemy.orm import Session

from app.config import settings
from app.models import KV, OAuthState, User

SCOPES = "mcp:tools mcp:resources mcp:prompts"
_fernet = Fernet(settings.token_enc_key.encode() if settings.token_enc_key else Fernet.generate_key())


def encrypt(s: str) -> str:
    return _fernet.encrypt(s.encode()).decode()


def decrypt(s: str) -> str:
    return _fernet.decrypt(s.encode()).decode()


async def discover() -> dict:
    u = urlparse(settings.swiggy_mcp_url)
    base = f"{u.scheme}://{u.netloc}"
    async with httpx.AsyncClient(timeout=8) as c:
        as_url = base
        for path in (f"/.well-known/oauth-protected-resource{u.path}", "/.well-known/oauth-protected-resource"):
            r = await c.get(base + path)
            if r.status_code == 200:
                servers = r.json().get("authorization_servers") or []
                if servers:
                    as_url = servers[0].rstrip("/")
                break
        p = urlparse(as_url)
        for path in (f"/.well-known/oauth-authorization-server{p.path}", "/.well-known/oauth-authorization-server",
                     "/.well-known/openid-configuration"):
            r = await c.get(f"{p.scheme}://{p.netloc}{path}")
            if r.status_code == 200:
                return r.json()
    raise RuntimeError("Could not discover Swiggy OAuth metadata")


async def client_id(db: Session, meta: dict) -> str:
    if settings.swiggy_client_id:
        return settings.swiggy_client_id
    kv = db.get(KV, "swiggy_oauth_client")
    if kv and kv.value.get("redirect_uri") == settings.swiggy_oauth_redirect_uri:
        return kv.value["client_id"]
    async with httpx.AsyncClient(timeout=8) as c:
        r = await c.post(meta["registration_endpoint"], json={
            "client_name": "CampusLoop", "redirect_uris": [settings.swiggy_oauth_redirect_uri],
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
            "token_endpoint_auth_method": "none", "scope": SCOPES})
        r.raise_for_status()
        cid = r.json()["client_id"]
    value = {"client_id": cid, "redirect_uri": settings.swiggy_oauth_redirect_uri}
    if kv:
        kv.value = value
    else:
        db.add(KV(key="swiggy_oauth_client", value=value))
    db.commit()
    return cid


async def start(db: Session, user: User, redirect_after: str = "/") -> str:
    meta = await discover()
    cid = await client_id(db, meta)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    db.add(OAuthState(state=state, user_id=user.id, code_verifier=verifier, token_endpoint=meta["token_endpoint"],
                      client_id=cid, redirect_after=redirect_after))
    db.commit()
    q = {"response_type": "code", "client_id": cid, "redirect_uri": settings.swiggy_oauth_redirect_uri,
         "scope": SCOPES, "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
         "resource": settings.swiggy_mcp_url}
    return meta["authorization_endpoint"] + "?" + urlencode(q)


async def callback(db: Session, code: str, state: str) -> tuple[User, str]:
    st = db.get(OAuthState, state)
    if not st:
        raise ValueError("unknown or expired state")
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.post(st.token_endpoint, data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": settings.swiggy_oauth_redirect_uri,
            "client_id": st.client_id, "code_verifier": st.code_verifier, "resource": settings.swiggy_mcp_url})
        r.raise_for_status()
        tok = r.json()
    user = db.get(User, st.user_id)
    tok["expires_at"] = time.time() + int(tok.get("expires_in", 3600))
    tok["token_endpoint"], tok["client_id"] = st.token_endpoint, st.client_id
    import json
    user.swiggy_token_enc = encrypt(json.dumps(tok))
    db.delete(st)
    db.commit()
    return user, st.redirect_after


async def access_token(db: Session, user: User) -> str | None:
    """Returns a valid access token, refreshing it when it is about to expire."""
    import json
    if not user or not user.swiggy_token_enc:
        return None
    try:
        tok = json.loads(decrypt(user.swiggy_token_enc))
    except Exception:  # noqa: BLE001  (key rotated: user logs in again)
        return None
    if tok.get("expires_at", 0) - time.time() > 60:
        return tok["access_token"]
    if not tok.get("refresh_token"):
        return None
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.post(tok["token_endpoint"], data={"grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
                                                      "client_id": tok["client_id"], "resource": settings.swiggy_mcp_url})
        if r.status_code != 200:
            return None
        new = r.json()
    tok.update(new)
    tok["expires_at"] = time.time() + int(new.get("expires_in", 3600))
    user.swiggy_token_enc = encrypt(json.dumps(tok))
    db.commit()
    return tok["access_token"]
