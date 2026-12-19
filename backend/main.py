import asyncio
import hashlib
import hmac
import os
import secrets
import time
from datetime import datetime, timezone
from uuid import UUID

import httpx
import jwt
from fastapi import FastAPI, Header, HTTPException, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

app = FastAPI(title="AnyHelp Backend")

# The web client runs on its own origin (Next.js). Allow only these origins.
ALLOWED_ORIGINS = [
    o.strip().rstrip("/")
    for o in os.environ.get(
        "ALLOWED_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:8000,http://127.0.0.1:8000",
    ).split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "ngrok-skip-browser-warning"],
    max_age=600,
)

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")  # publishable key
SUPABASE_SECRET_KEY = os.environ.get("SUPABASE_SECRET_KEY", "")  # server only, never in Git
ALLOWED_EMAILS = {
    e.strip().lower()
    for e in os.environ.get("ALLOWED_EMAILS", "").split(",")
    if e.strip()
}
PAIR_TTL = 600  # seconds a pairing code stays valid (10 minutes)
HEARTBEAT_TIMEOUT = 30  # seconds of silence before a connection counts as dead
# Pairing codes live in memory only: code -> {"user_id": ..., "expires": ...}
pairing_codes = {}
claim_failures = []  # timestamps of recent wrong codes

device_lifecycle_lock = asyncio.Lock()

# One "room" per laptop: rooms[device_id] = {"laptop": ws or None, "phones": {ws, ...}}
rooms = {}

BACKEND_UA = "AnyHelpBackend/1.0"  # Supabase blocks secret keys behind browser-like User-Agents
SUPABASE_JWT_ISSUER = f"{SUPABASE_URL}/auth/v1" if SUPABASE_URL else ""
SUPABASE_JWKS_URL = f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json" if SUPABASE_URL else ""
JWT_AUDIENCE = "authenticated"
_jwks_cache = {"keys": [], "expires": 0.0}


def http_client(timeout: float = 10) -> httpx.AsyncClient:
    """Server-side HTTP client that never looks like a browser to Supabase."""
    return httpx.AsyncClient(timeout=timeout, headers={"User-Agent": BACKEND_UA})


# ---------- small helpers ----------

@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"  # pairing codes must never be cached
    return response


def bearer(authorization: str) -> str:
    return authorization.removeprefix("Bearer ").strip()


def norm_id(value: str):
    """Return the canonical lowercase UUID string, or None if it is not a UUID."""
    try:
        return str(UUID(value))
    except ValueError:
        return None


async def reject(ws: WebSocket, code: int = 1008):
    """Close with code 1008 (refused) unless another code is given; ignore the error if the client already left."""
    try:
        await ws.close(code=code)
    except Exception:
        pass


def origin_ok(ws: WebSocket) -> bool:
    """Browsers always send Origin; require it to be on the allow-list."""
    origin = (ws.headers.get("origin") or "").rstrip("/")
    return bool(origin) and origin in ALLOWED_ORIGINS


def get_room(device_id: str) -> dict:
    if device_id not in rooms:
        rooms[device_id] = {"laptop": None, "phones": set()}
    return rooms[device_id]


def drop_room_if_empty(device_id: str):
    room = rooms.get(device_id)
    if room and room["laptop"] is None and not room["phones"]:
        del rooms[device_id]


async def send_to_phones(room: dict, message: dict):
    """Send a message to every phone in the room, dropping dead connections."""
    dead = []
    for phone in list(room["phones"]):
        try:
            await phone.send_json(message)
        except Exception:
            dead.append(phone)
    for phone in dead:
        room["phones"].discard(phone)


# ---------- Supabase checks ----------

async def get_jwks(force: bool = False):
    """Fetch Supabase's public signing keys, cached for an hour."""
    if not SUPABASE_JWKS_URL:
        return []
    if not force and _jwks_cache["keys"] and time.time() < _jwks_cache["expires"]:
        return _jwks_cache["keys"]
    try:
        async with http_client() as client:
            r = await client.get(SUPABASE_JWKS_URL)
    except httpx.HTTPError:
        return _jwks_cache["keys"]
    if r.status_code != 200:
        return _jwks_cache["keys"]
    _jwks_cache["keys"] = r.json().get("keys", [])
    _jwks_cache["expires"] = time.time() + 3600
    return _jwks_cache["keys"]


async def verify_jwt_claims(token: str):
    """Verify a Supabase access token locally: signature, expiry, audience, issuer."""
    if not (SUPABASE_URL and token):
        return None
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError:
        return None
    kid = header.get("kid")
    keys = await get_jwks()
    match = next((k for k in keys if k.get("kid") == kid), None)
    if match is None:  # maybe keys rotated; refresh once
        keys = await get_jwks(force=True)
        match = next((k for k in keys if k.get("kid") == kid), None)
    if match is None:
        return None
    try:
        public_key = jwt.PyJWK(match).key
        claims = jwt.decode(
            token,
            public_key,
            algorithms=["ES256", "RS256"],
            audience=JWT_AUDIENCE,
            issuer=SUPABASE_JWT_ISSUER,
            leeway=5,
            options={"require": ["exp", "sub"]},
        )
        # Allow slight issuer clock skew only for iat. Keep exp and nbf strict.
        now = time.time()
        if int(claims["exp"]) <= now or int(claims.get("nbf", 0)) > now:
            return None
        return claims
    except (jwt.PyJWTError, TypeError, ValueError, OverflowError):
        return None


async def get_allowed_user(token: str):
    """Verify the login locally, then load the canonical user and require a
    verified email on the allow-list."""
    if not (SUPABASE_URL and SUPABASE_KEY and token):
        return None
    if await verify_jwt_claims(token) is None:
        return None
    try:
        async with http_client() as client:
            r = await client.get(
                f"{SUPABASE_URL}/auth/v1/user",
                headers={"apikey": SUPABASE_KEY, "Authorization": f"Bearer {token}"},
            )
    except httpx.HTTPError:
        return None
    if r.status_code != 200:
        return None
    user = r.json()
    email = (user.get("email") or "").lower()
    if user.get("email_confirmed_at") and email in ALLOWED_EMAILS:
        return user
    return None


async def device_secret_ok(device_id: str, secret: str) -> bool:
    """Laptop login: hash the secret and compare it with the hash in the devices table."""
    if not (SUPABASE_URL and SUPABASE_SECRET_KEY and secret):
        return False
    device_id = norm_id(device_id)
    if device_id is None:
        return False
    try:
        async with http_client() as client:
            r = await client.get(
                f"{SUPABASE_URL}/rest/v1/devices",
                headers={"apikey": SUPABASE_SECRET_KEY},
                params={"id": f"eq.{device_id}", "select": "secret_hash"},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(503, 'Device verification unavailable') from exc
    if r.status_code != 200:
        raise HTTPException(503, 'Device verification unavailable')
    rows = r.json()
    if not rows or not rows[0].get("secret_hash"):
        return False
    given = hashlib.sha256(secret.encode()).hexdigest()
    return hmac.compare_digest(given, rows[0]["secret_hash"])


async def device_owned_by(device_id: str, user_id: str) -> bool:
    """True only if this device row belongs to this user."""
    if not (SUPABASE_URL and SUPABASE_SECRET_KEY):
        return False
    device_id = norm_id(device_id)
    if device_id is None:
        return False
    try:
        async with http_client() as client:
            r = await client.get(
                f"{SUPABASE_URL}/rest/v1/devices",
                headers={"apikey": SUPABASE_SECRET_KEY},
                params={"id": f"eq.{device_id}", "user_id": f"eq.{user_id}", "select": "id"},
            )
    except httpx.HTTPError:
        return False
    return r.status_code == 200 and len(r.json()) == 1


async def touch_device(device_id: str):
    """Best effort: remember when this laptop was last connected."""
    if not (SUPABASE_URL and SUPABASE_SECRET_KEY):
        return
    try:
        async with http_client() as client:
            await client.patch(
                f"{SUPABASE_URL}/rest/v1/devices",
                headers={"apikey": SUPABASE_SECRET_KEY},
                params={"id": f"eq.{device_id}"},
                json={"last_seen_at": datetime.now(timezone.utc).isoformat()},
            )
    except httpx.HTTPError:
        pass


def purge_codes():
    now = time.time()
    for c in [c for c, v in pairing_codes.items() if v["expires"] < now]:
        del pairing_codes[c]


class ClaimBody(BaseModel):
    code: str
    name: str = "My laptop"


# ---------- HTTP routes ----------

@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/")
def home():
    return RedirectResponse(os.environ.get("ANYHELP_WEB_URL", "http://localhost:3000"))


# Legacy pairing (audited, kept so existing clients keep working).
# New clients use /api/pair/request -> /api/pair/approve -> /api/pair/poll below.
@app.post("/api/pair/start")
async def pair_start(authorization: str = Header("")):
    """Logged-in user asks for a 6-digit code to pair a laptop."""
    user = await get_allowed_user(bearer(authorization))
    if not user:
        raise HTTPException(status_code=401, detail="Not allowed")
    purge_codes()
    # one active code per user
    for c in [c for c, v in pairing_codes.items() if v["user_id"] == user["id"]]:
        del pairing_codes[c]
    while True:
        code = f"{secrets.randbelow(1_000_000):06d}"
        if code not in pairing_codes:
            break
    pairing_codes[code] = {"user_id": user["id"], "expires": time.time() + PAIR_TTL}
    return {"code": code, "expires_in": PAIR_TTL}


@app.post("/api/pair/claim")
async def pair_claim(body: ClaimBody):
    """Laptop trades a valid code for a device_id + secret (secret shown once)."""
    now = time.time()
    claim_failures[:] = [t for t in claim_failures if now - t < 60]
    if len(claim_failures) >= 10:
        raise HTTPException(status_code=429, detail="Too many attempts, wait a minute")
    purge_codes()
    entry = pairing_codes.pop(body.code.strip(), None)  # pop = single use
    if entry is None:
        claim_failures.append(now)
        raise HTTPException(status_code=400, detail="Invalid or expired code")
    if not (SUPABASE_URL and SUPABASE_SECRET_KEY):
        raise HTTPException(status_code=500, detail="Server not configured")

    secret = secrets.token_urlsafe(32)
    secret_hash = hashlib.sha256(secret.encode()).hexdigest()
    try:
        async with http_client() as client:
            r = await client.post(
                f"{SUPABASE_URL}/rest/v1/devices",
                headers={"apikey": SUPABASE_SECRET_KEY, "Prefer": "return=representation"},
                json={
                    "user_id": entry["user_id"],
                    "name": body.name.strip()[:60] or "My laptop",
                    "secret_hash": secret_hash,
                },
            )
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Database unreachable")
    if r.status_code not in (200, 201):
        raise HTTPException(status_code=502, detail="Could not create device")
    return {"device_id": r.json()[0]["id"], "secret": secret}

# ---------- T3-style pairing: the computer asks for a code, a signed-in user approves it ----------
PAIR_REQUEST_TTL = 600      # seconds a code shown by a computer stays valid
PAIR_AFTER_APPROVAL = 120   # seconds the computer has to collect its secret after approval
pair_requests = {}          # code -> {"token_hash", "name", "expires", "status", "device_id", "secret"}
request_times = []          # timestamps of recent code requests (rate limit)
approve_failures = []       # timestamps of recent wrong codes typed by a user


def purge_requests():
    now = time.time()
    for c in [c for c, v in pair_requests.items() if v["expires"] < now]:
        del pair_requests[c]


class PairRequestBody(BaseModel):
    name: str = "My computer"


class PairApproveBody(BaseModel):
    code: str


class PairPollBody(BaseModel):
    code: str
    poll_token: str


@app.post("/api/pair/request")
async def pair_request(body: PairRequestBody):
    """A computer asks for a pairing code, shows it, then polls until a signed-in user approves it."""
    now = time.time()
    request_times[:] = [t for t in request_times if now - t < 60]
    purge_requests()
    if len(request_times) >= 20 or len(pair_requests) >= 50:
        raise HTTPException(status_code=429, detail="Too many requests, wait a minute")
    request_times.append(now)
    while True:
        code = f"{secrets.randbelow(1_000_000):06d}"
        if code not in pair_requests and code not in pairing_codes:
            break
    poll_token = secrets.token_urlsafe(32)
    pair_requests[code] = {
        "token_hash": hashlib.sha256(poll_token.encode()).hexdigest(),
        "name": body.name.strip()[:60] or "My computer",
        "expires": now + PAIR_REQUEST_TTL,
        "status": "pending",
        "device_id": None,
        "secret": None,
    }
    return {"code": code, "poll_token": poll_token, "expires_in": PAIR_REQUEST_TTL}


@app.post("/api/pair/approve")
async def pair_approve(body: PairApproveBody, authorization: str = Header("")):
    """A signed-in user approves the code a computer is showing. The computer then collects its secret."""
    user = await get_allowed_user(bearer(authorization))
    if not user:
        raise HTTPException(status_code=401, detail="Not allowed")
    now = time.time()
    approve_failures[:] = [t for t in approve_failures if now - t < 60]
    if len(approve_failures) >= 10:
        raise HTTPException(status_code=429, detail="Too many attempts, wait a minute")
    purge_requests()
    entry = pair_requests.get(body.code.strip())
    if entry is None or entry["status"] != "pending":
        approve_failures.append(now)
        raise HTTPException(status_code=400, detail="Invalid or expired code")
    if not (SUPABASE_URL and SUPABASE_SECRET_KEY):
        raise HTTPException(status_code=500, detail="Server not configured")

    entry["status"] = "approving"  # blocks a second approval while the database call runs
    secret = secrets.token_urlsafe(32)
    try:
        async with http_client() as client:
            r = await client.post(
                f"{SUPABASE_URL}/rest/v1/devices",
                headers={"apikey": SUPABASE_SECRET_KEY, "Prefer": "return=representation"},
                json={
                    "user_id": user["id"],
                    "name": entry["name"],
                    "secret_hash": hashlib.sha256(secret.encode()).hexdigest(),
                },
            )
    except httpx.HTTPError:
        entry["status"] = "pending"
        raise HTTPException(status_code=502, detail="Database unreachable")
    if r.status_code not in (200, 201):
        entry["status"] = "pending"
        raise HTTPException(status_code=502, detail="Could not create device")

    entry["status"] = "approved"
    entry["device_id"] = r.json()[0]["id"]
    entry["secret"] = secret
    entry["expires"] = now + PAIR_AFTER_APPROVAL
    return {"device_id": entry["device_id"], "name": entry["name"]}


@app.post("/api/pair/poll")
async def pair_poll(body: PairPollBody):
    """The computer asks whether its code was approved. The secret is handed over once."""
    purge_requests()
    code = body.code.strip()
    entry = pair_requests.get(code)
    given = hashlib.sha256(body.poll_token.encode()).hexdigest()
    if entry is None or not hmac.compare_digest(given, entry["token_hash"]):
        raise HTTPException(status_code=404, detail="Code expired or unknown")
    if entry["status"] != "approved":
        return {"status": "pending"}
    del pair_requests[code]  # single delivery
    return {"status": "approved", "device_id": entry["device_id"], "secret": entry["secret"]}


@app.get("/api/devices")
async def list_devices(authorization: str = Header("")):
    """The logged-in user's own laptops. Never returns secret_hash."""
    user = await get_allowed_user(bearer(authorization))
    if not user:
        raise HTTPException(status_code=401, detail="Not allowed")
    if not (SUPABASE_URL and SUPABASE_SECRET_KEY):
        raise HTTPException(status_code=500, detail="Server not configured")
    try:
        async with http_client() as client:
            r = await client.get(
                f"{SUPABASE_URL}/rest/v1/devices",
                headers={"apikey": SUPABASE_SECRET_KEY},
                params={"user_id": f"eq.{user['id']}", "select": "id,name,last_seen_at"},
            )
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Database unreachable")
    if r.status_code != 200:
        raise HTTPException(status_code=502, detail="Could not load devices")
    rows = r.json()
    for d in rows:
        room = rooms.get(d["id"])
        d["online"] = bool(room and room["laptop"] is not None)
    return rows


@app.delete("/api/devices/{device_id}")
async def delete_device(device_id: str, authorization: str = Header("")):
    """Remove one of the user's laptops and disconnect it."""
    user = await get_allowed_user(bearer(authorization))
    if not user:
        raise HTTPException(status_code=401, detail="Not allowed")
    device_id = norm_id(device_id)
    if device_id is None:
        raise HTTPException(status_code=400, detail="Bad device id")
    if not (SUPABASE_URL and SUPABASE_SECRET_KEY):
        raise HTTPException(status_code=500, detail="Server not configured")
    async with device_lifecycle_lock:
        try:
            async with http_client() as client:
                r = await client.delete(
                    f"{SUPABASE_URL}/rest/v1/devices",
                    headers={"apikey": SUPABASE_SECRET_KEY, "Prefer": "return=representation"},
                    params={"id": f"eq.{device_id}", "user_id": f"eq.{user['id']}"},
                )
        except httpx.HTTPError:
            raise HTTPException(status_code=502, detail="Database unreachable")
        if r.status_code != 200:
            raise HTTPException(status_code=502, detail="Could not remove device")
        if not r.json():
            raise HTTPException(status_code=404, detail="Device not found")
        room = rooms.get(device_id)
        if room:
            for phone in list(room["phones"]):
                await reject(phone)
            if room["laptop"] is not None:
                await reject(room["laptop"])
    return {"deleted": True}


# ---------- WebSockets ----------
@app.websocket("/ws/laptop/{device_id}")
async def laptop_socket(ws: WebSocket, device_id: str):
    await ws.accept()
    device_id = norm_id(device_id)
    # First message must be {"type":"auth","secret":"..."}
    try:
        first = await asyncio.wait_for(ws.receive_json(), timeout=10)
    except Exception:
        await reject(ws)
        return
    if (
        device_id is None
        or not isinstance(first, dict)
        or first.get("type") != "auth"
    ):
        await reject(ws)
        return
    async with device_lifecycle_lock:
        try:
            authorized = await device_secret_ok(device_id, str(first.get("secret", "")))
        except HTTPException:
            await reject(ws, 1013)
            return
        if not authorized:
            await reject(ws)
            return

        room = get_room(device_id)
        previous = room["laptop"]
        room["laptop"] = ws
    try:
        if previous is not None:
            await reject(previous, 4001)
        await ws.send_json({"type": "auth.ok"})
        await touch_device(device_id)
        if room["laptop"] is ws:
            await send_to_phones(room, {"type": "device.status", "device_id": device_id, "online": True})
        while room["laptop"] is ws:
            # The agent pings every 10 s. 30 s of silence means the laptop is gone.
            message = await asyncio.wait_for(ws.receive_json(), timeout=HEARTBEAT_TIMEOUT)
            if isinstance(message, dict):
                if message.get("type") == "ping":
                    continue  # heartbeat only, not forwarded
                await send_to_phones(room, message)  # laptop -> phones
    except Exception:
        pass
    finally:
        await reject(ws, 1001)  # close it if it is still open
        if room["laptop"] is ws:
            room["laptop"] = None
            await send_to_phones(room, {"type": "device.status", "device_id": device_id, "online": False})
            await touch_device(device_id)
        drop_room_if_empty(device_id)


@app.websocket("/ws/phone/{device_id}")
async def phone_socket(ws: WebSocket, device_id: str):
    await ws.accept()
    if not origin_ok(ws):
        await reject(ws)
        return
    device_id = norm_id(device_id)
    # First message must be the Google login: {"type": "auth", "jwt": "..."}
    try:
        first = await asyncio.wait_for(ws.receive_json(), timeout=10)
    except Exception:
        await reject(ws)
        return
    user = None
    if device_id and isinstance(first, dict) and first.get("type") == "auth":
        user = await get_allowed_user(str(first.get("jwt", "")))
    async with device_lifecycle_lock:
        if not user or not await device_owned_by(device_id, user["id"]):
            await reject(ws)
            return

        room = get_room(device_id)
        room["phones"].add(ws)
    try:
        # Tell the phone straight away whether the laptop is online
        await ws.send_json({
            "type": "device.status",
            "device_id": device_id,
            "online": room["laptop"] is not None,
        })
        while True:
            message = await asyncio.wait_for(ws.receive_json(), timeout=HEARTBEAT_TIMEOUT)
            if not isinstance(message, dict):
                continue
            if message.get("type") == "ping":
                ping_user = await get_allowed_user(str(message.get("jwt", "")))
                if not ping_user or not await device_owned_by(device_id, ping_user["id"]):
                    await reject(ws, 1008)
                    return
                await ws.send_json({"type": "pong"})  # tells the page the server is alive
                continue
            laptop = room["laptop"]
            if laptop is None:
                await ws.send_json({"type": "error", "message": "Laptop is offline"})
                continue
            try:
                await laptop.send_json(message)  # phone -> laptop
            except Exception:
                await ws.send_json({"type": "error", "message": "Laptop is offline"})
    except Exception:
        pass
    finally:
        await reject(ws, 1001)
        room["phones"].discard(ws)
        drop_room_if_empty(device_id)
