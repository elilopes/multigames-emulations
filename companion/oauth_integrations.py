from __future__ import annotations
import json, os, secrets, threading, time, urllib.parse, urllib.request, urllib.error, html
from typing import Optional
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/integrations", tags=["oauth-integrations"])
REDIRECT_BASE = "http://127.0.0.1:47831/api/integrations/oauth"
LOCK = threading.RLock()
PENDING: dict[str, dict] = {}
PROVIDERS = {
    "google": {
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "scopes": [
            "openid", "email", "profile",
            "https://www.googleapis.com/auth/meetings.space.created",
            "https://www.googleapis.com/auth/meetings.space.readonly",
            "https://www.googleapis.com/auth/youtube",
        ],
    },
    "twitch": {
        "authorize": "https://id.twitch.tv/oauth2/authorize",
        "token": "https://id.twitch.tv/oauth2/token",
        "scopes": ["user:read:email", "channel:manage:broadcast", "channel:edit:commercial"],
    },
}

def _vault():
    try:
        import keyring
        return keyring
    except Exception:
        return None

def _secret_set(key: str, value: str):
    kr = _vault()
    if not kr:
        raise HTTPException(503, "Cofre de credenciais indisponível. Instale keyring e configure o Windows Credential Manager.")
    kr.set_password("MultiGames", key, value)

def _secret_get(key: str) -> Optional[str]:
    kr = _vault()
    return kr.get_password("MultiGames", key) if kr else None

def _secret_delete(key: str):
    kr = _vault()
    if kr:
        try: kr.delete_password("MultiGames", key)
        except Exception: pass

def _request(url: str, method="GET", data=None, headers=None):
    body = None
    h = {"Accept": "application/json", "User-Agent": "MultiGames/1.0"}
    if headers: h.update(headers)
    if data is not None:
        body = urllib.parse.urlencode(data).encode() if isinstance(data, dict) else (data.encode() if isinstance(data, str) else json.dumps(data).encode())
        if isinstance(data, dict): h.setdefault("Content-Type", "application/x-www-form-urlencoded")
        else: h.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=body, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            raw = response.read()
            return json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:1200]
        raise HTTPException(e.code if 400 <= e.code < 500 else 502, "API do provedor: " + detail)
    except Exception as e:
        raise HTTPException(502, "Falha de comunicação com o provedor: " + str(e))

def _provider_config(provider: str):
    import integrations
    cfg = integrations._config().get("oauth", {}).get(provider, {})
    client_id = cfg.get("client_id")
    client_secret = _secret_get(provider + "_client_secret")
    if not client_id or not client_secret:
        raise HTTPException(400, f"Configure Client ID e Client Secret de {provider} primeiro.")
    return cfg, client_id, client_secret

def _token_load(provider: str):
    raw = _secret_get(provider + "_oauth_tokens")
    if not raw:
        raise HTTPException(401, f"Conta {provider} não conectada. Autorize primeiro.")
    try: token = json.loads(raw)
    except Exception: raise HTTPException(401, "Credencial OAuth inválida. Reconecte a conta.")
    if token.get("expires_at", 0) <= time.time() + 60:
        if provider == "twitch" and not token.get("refresh_token"):
            raise HTTPException(401, "Token Twitch expirado. Reconecte a conta.")
        _, client_id, client_secret = _provider_config(provider)
        refresh_data = {"client_id": client_id, "client_secret": client_secret, "grant_type": "refresh_token", "refresh_token": token.get("refresh_token")}
        refreshed = _request(PROVIDERS[provider]["token"], "POST", refresh_data)
        token.update(refreshed)
        token["expires_at"] = time.time() + int(refreshed.get("expires_in", 3600))
        _secret_set(provider + "_oauth_tokens", json.dumps(token))
    return token

def _api(provider: str, url: str, method="GET", data=None, params=None):
    token = _token_load(provider)
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    headers = {"Authorization": "Bearer " + token["access_token"]}
    if provider == "twitch":
        _, client_id, _ = _provider_config(provider)
        headers["Client-Id"] = client_id
    return _request(url, method, json.dumps(data) if data is not None else None, {**headers, "Content-Type": "application/json"})

class OAuthConfig(BaseModel):
    client_id: str = Field(min_length=5, max_length=256)
    client_secret: str = Field(min_length=8, max_length=512)

class MeetCreate(BaseModel):
    access_type: str = "OPEN"
class YouTubeBroadcastCreate(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    description: str = ""
    privacy_status: str = "private"
    scheduled_start_time: Optional[str] = None
class YouTubeBind(BaseModel):
    broadcast_id: str
    stream_id: str
class YouTubeTransition(BaseModel):
    broadcast_id: str
    status: str
class TwitchChannelUpdate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=140)
    game_id: Optional[str] = None
    language: Optional[str] = Field(default=None, max_length=10)
class TwitchMarker(BaseModel):
    description: str = Field(default="", max_length=140)

@router.post("/oauth/{provider}/configure")
def oauth_configure(provider: str, req: OAuthConfig):
    if provider not in PROVIDERS: raise HTTPException(404, "Provedor OAuth não suportado.")
    import integrations
    cfg = integrations._config()
    oauth = cfg.setdefault("oauth", {})
    oauth[provider] = {"client_id": req.client_id, "configured": True}
    integrations._save_config(cfg)
    _secret_set(provider + "_client_secret", req.client_secret)
    return {"ok": True, "message": "Aplicativo OAuth configurado. O segredo foi salvo no cofre do Windows.", "redirect_uri": REDIRECT_BASE + "/" + provider + "/callback"}

@router.get("/oauth/{provider}/status")
def oauth_status(provider: str):
    if provider not in PROVIDERS: raise HTTPException(404, "Provedor OAuth não suportado.")
    import integrations
    cfg = integrations._config().get("oauth", {}).get(provider, {})
    tokens = _secret_get(provider + "_oauth_tokens")
    connected = False
    account = None
    if tokens:
        try:
            data = json.loads(tokens); connected = bool(data.get("access_token")); account = data.get("account")
        except Exception: pass
    return {"configured": bool(cfg.get("client_id") and _secret_get(provider + "_client_secret")), "connected": connected, "account": account, "redirect_uri": REDIRECT_BASE + "/" + provider + "/callback"}

@router.get("/oauth/{provider}/authorize")
def oauth_authorize(provider: str):
    if provider not in PROVIDERS: raise HTTPException(404, "Provedor OAuth não suportado.")
    _, client_id, _ = _provider_config(provider)
    state = secrets.token_urlsafe(32)
    redirect_uri = REDIRECT_BASE + "/" + provider + "/callback"
    query = {"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": " ".join(PROVIDERS[provider]["scopes"]), "state": state}
    if provider == "google": query.update({"access_type": "offline", "prompt": "consent", "include_granted_scopes": "true"})
    with LOCK:
        PENDING[state] = {"provider": provider, "created": time.time()}
        for key, value in list(PENDING.items()):
            if time.time() - value["created"] > 600: PENDING.pop(key, None)
    return {"authorization_url": PROVIDERS[provider]["authorize"] + "?" + urllib.parse.urlencode(query), "redirect_uri": redirect_uri}

@router.get("/oauth/{provider}/callback", response_class=HTMLResponse)
def oauth_callback(provider: str, code: str = "", state: str = "", error: str = ""):
    with LOCK:
        pending = PENDING.pop(state, None)
    if not pending or pending.get("provider") != provider:
        return HTMLResponse("<h2>MultiGames: autorização inválida ou expirada.</h2>", status_code=400)
    if error:
        return HTMLResponse("<h2>MultiGames: autorização recusada: " + html.escape(error) + "</h2>")
    try:
        _, client_id, client_secret = _provider_config(provider)
        payload = {"client_id": client_id, "client_secret": client_secret, "code": code, "grant_type": "authorization_code", "redirect_uri": REDIRECT_BASE + "/" + provider + "/callback"}
        token = _request(PROVIDERS[provider]["token"], "POST", payload)
        token["expires_at"] = time.time() + int(token.get("expires_in", 3600))
        if provider == "twitch":
            validation = _request("https://id.twitch.tv/oauth2/validate", headers={"Authorization": "OAuth " + token["access_token"]})
            token["account"] = validation.get("login")
            token["user_id"] = validation.get("user_id")
        else:
            user = _request("https://www.googleapis.com/oauth2/v2/userinfo", headers={"Authorization": "Bearer " + token["access_token"]})
            token["account"] = user.get("email")
        _secret_set(provider + "_oauth_tokens", json.dumps(token))
        return HTMLResponse("<html><body><h2>MultiGames: conta " + html.escape(provider) + " conectada.</h2><p>Você pode fechar esta janela e voltar ao MultiGames.</p></body></html>")
    except Exception as e:
        detail = e.detail if isinstance(e, HTTPException) else str(e)
        return HTMLResponse("<h2>MultiGames: falha no OAuth</h2><pre>" + html.escape(str(detail)) + "</pre>", status_code=502)

@router.post("/oauth/{provider}/disconnect")
def oauth_disconnect(provider: str):
    if provider not in PROVIDERS: raise HTTPException(404, "Provedor OAuth não suportado.")
    _secret_delete(provider + "_oauth_tokens")
    return {"ok": True, "message": "Tokens locais removidos. Revogue também o acesso no painel da plataforma se necessário."}

@router.post("/meet/spaces")
def meet_create(req: MeetCreate):
    if req.access_type not in ("OPEN", "TRUSTED", "RESTRICTED"): raise HTTPException(400, "access_type inválido.")
    result = _api("google", "https://meet.googleapis.com/v2/spaces", "POST", {"config": {"accessType": req.access_type}})
    return {"space": result, "meeting_uri": result.get("meetingUri")}

@router.get("/meet/spaces/{space_id}")
def meet_get_space(space_id: str):
    return _api("google", "https://meet.googleapis.com/v2/spaces/" + urllib.parse.quote(space_id, safe=""))

@router.get("/meet/conferences")
def meet_conferences(page_size: int = Query(default=25, ge=1, le=100), filter: Optional[str] = None):
    params = {"pageSize": page_size}
    if filter: params["filter"] = filter
    return _api("google", "https://meet.googleapis.com/v2/conferenceRecords", params=params)

@router.post("/meet/spaces/{space_id}/end")
def meet_end(space_id: str):
    return _api("google", "https://meet.googleapis.com/v2/spaces/" + urllib.parse.quote(space_id, safe="") + ":endActiveConference", "POST", {})

@router.get("/youtube/broadcasts")
def youtube_broadcasts():
    return _api("google", "https://www.googleapis.com/youtube/v3/liveBroadcasts", params={"part": "id,snippet,status,contentDetails", "mine": "true", "maxResults": 50})

@router.post("/youtube/broadcasts")
def youtube_create_broadcast(req: YouTubeBroadcastCreate):
    if req.privacy_status not in ("private", "public", "unlisted"): raise HTTPException(400, "Privacidade inválida.")
    snippet = {"title": req.title, "description": req.description}
    if req.scheduled_start_time: snippet["scheduledStartTime"] = req.scheduled_start_time
    body = {"snippet": snippet, "status": {"privacyStatus": req.privacy_status}, "contentDetails": {"enableAutoStart": False, "enableAutoStop": False}}
    return _api("google", "https://www.googleapis.com/youtube/v3/liveBroadcasts", "POST", body, {"part": "snippet,status,contentDetails"})

@router.get("/youtube/streams")
def youtube_streams():
    return _api("google", "https://www.googleapis.com/youtube/v3/liveStreams", params={"part": "id,snippet,cdn,status", "mine": "true", "maxResults": 50})

@router.post("/youtube/bind")
def youtube_bind(req: YouTubeBind):
    return _api("google", "https://www.googleapis.com/youtube/v3/liveBroadcasts/bind", "POST", None, {"part": "id,contentDetails,status", "id": req.broadcast_id, "streamId": req.stream_id})

@router.post("/youtube/transition")
def youtube_transition(req: YouTubeTransition):
    if req.status not in ("testing", "live", "complete"): raise HTTPException(400, "Transição inválida.")
    return _api("google", "https://www.googleapis.com/youtube/v3/liveBroadcasts/transition", "POST", None, {"part": "id,status", "id": req.broadcast_id, "broadcastStatus": req.status})

@router.delete("/youtube/broadcasts/{broadcast_id}")
def youtube_delete_broadcast(broadcast_id: str):
    return _api("google", "https://www.googleapis.com/youtube/v3/liveBroadcasts", "DELETE", None, {"id": broadcast_id})

@router.get("/twitch/me")
def twitch_me():
    return _api("twitch", "https://api.twitch.tv/helix/users")

@router.get("/twitch/channel")
def twitch_channel():
    me = twitch_me().get("data", [])
    if not me: return {"data": []}
    return _api("twitch", "https://api.twitch.tv/helix/channels", params={"broadcaster_id": me[0]["id"]})

@router.patch("/twitch/channel")
def twitch_update_channel(req: TwitchChannelUpdate):
    me = twitch_me().get("data", [])
    if not me: raise HTTPException(401, "Não foi possível identificar a conta Twitch.")
    body = {k: v for k, v in {"title": req.title, "game_id": req.game_id, "broadcaster_language": req.language}.items() if v is not None}
    if not body: raise HTTPException(400, "Informe ao menos um campo para atualizar.")
    return _api("twitch", "https://api.twitch.tv/helix/channels", "PATCH", body, {"broadcaster_id": me[0]["id"]})

@router.get("/twitch/streams")
def twitch_streams():
    me = twitch_me().get("data", [])
    if not me: return {"data": []}
    return _api("twitch", "https://api.twitch.tv/helix/streams", params={"user_id": me[0]["id"]})

@router.post("/twitch/markers")
def twitch_marker(req: TwitchMarker):
    me = twitch_me().get("data", [])
    if not me: raise HTTPException(401, "Não foi possível identificar a conta Twitch.")
    return _api("twitch", "https://api.twitch.tv/helix/streams/markers", "POST", {"user_id": me[0]["id"], "description": req.description})

@router.post("/twitch/commercial")
def twitch_commercial(length: int = Query(default=30)):
    if length not in (30, 60, 90, 120, 150, 180): raise HTTPException(400, "Duração comercial inválida.")
    me = twitch_me().get("data", [])
    if not me: raise HTTPException(401, "Não foi possível identificar a conta Twitch.")
    return _api("twitch", "https://api.twitch.tv/helix/channels/commercial", "POST", {"broadcaster_id": me[0]["id"], "length": length})
