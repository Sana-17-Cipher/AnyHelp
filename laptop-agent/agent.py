import asyncio
import base64
import ctypes
import json
import os
import shutil
import socket
import sys
import time
import webbrowser
from ctypes import wintypes
from pathlib import Path

import httpx
import websockets

sys.stdout.reconfigure(encoding="utf-8")

BASE_URL = os.environ.get("SCREENPILOT_URL", "ws://localhost:8000")
HTTP_URL = BASE_URL.replace("ws", "http", 1)  # ws -> http, wss -> https
WEB_URL = os.environ.get("SCREENPILOT_WEB_URL", "http://localhost:3000").rstrip("/")
DEVICE_FILE = Path.home() / ".screenpilot" / "device.json"
HEARTBEAT_SECONDS = 10
USER_AGENT = "ScreenPilotAgent/1.0"
CRED_VERSION = 1

# SECURITY: agents may only run inside these folders.
# The phone sends a project NAME, never a raw path.
ALLOWED_PROJECTS = {
    "sandbox": r"C:\sandbox\test1",
}

running_tasks = set()


async def run_task(ws, msg):
    task_id = msg["task_id"]
    prompt = msg.get("prompt", "")
    folder = ALLOWED_PROJECTS.get(msg.get("project"))

    async def send(payload):
        await ws.send(json.dumps(payload))

    if folder is None:
        await send({"type": "task.finished", "task_id": task_id,
                    "status": "failed", "error": "Project not allowed"})
        return

    exe = shutil.which("opencode")
    if exe is None:
        await send({"type": "task.finished", "task_id": task_id,
                    "status": "failed", "error": "opencode not found"})
        return

    await send({"type": "task.status", "task_id": task_id, "status": "running"})

    proc = await asyncio.create_subprocess_exec(
        exe, "run", "--format", "json", prompt,
        cwd=folder,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        limit=10 * 1024 * 1024,  # allow long JSON lines
    )

    start = time.time()
    session_id = None
    tokens = 0
    cost = 0.0

    async for raw in proc.stdout:
        line = raw.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue

        session_id = event.get("sessionID", session_id)
        kind = event.get("type")
        part = event.get("part", {})

        if kind == "tool_use":
            state = part.get("state", {})
            await send({"type": "task.event", "task_id": task_id, "kind": "tool",
                        "text": f"{part.get('tool')} -> {state.get('title')}"})
        elif kind == "text":
            await send({"type": "task.event", "task_id": task_id, "kind": "text",
                        "text": part.get("text", "")})
        elif kind == "step_finish":
            tokens += part.get("tokens", {}).get("total", 0)
            cost += part.get("cost", 0)

    code = await proc.wait()
    await send({
        "type": "task.finished",
        "task_id": task_id,
        "status": "completed" if code == 0 else "failed",
        "session_id": session_id,
        "seconds": round(time.time() - start, 1),
        "tokens": tokens,
        "cost": cost,
    })


async def safe_run(ws, msg):
    """Run one task; a crash or a dropped connection must never leave an unhandled task."""
    try:
        if "task_id" not in msg:
            return
        await run_task(ws, msg)
    except websockets.ConnectionClosed:
        print("Connection lost while a task was running.")
    except Exception as e:
        print("Task crashed:", e)
        try:
            await ws.send(json.dumps({"type": "task.finished", "task_id": msg.get("task_id"),
                                      "status": "failed", "error": "Agent error"}))
        except Exception:
            pass


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    """Encrypt/decrypt bytes with Windows DPAPI, tied to the current user account."""
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = _DATA_BLOB()
    func = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    func.argtypes = [
        ctypes.POINTER(_DATA_BLOB),
        wintypes.LPCWSTR,
        ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DATA_BLOB),
    ]
    func.restype = wintypes.BOOL
    if not func(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)):
        raise OSError("DPAPI call failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def save_device(data):
    """Store device_id + secret. On Windows the secret is encrypted with DPAPI."""
    DEVICE_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload = {"v": CRED_VERSION, "device_id": data["device_id"], "secret": data["secret"]}
    if sys.platform == "win32":
        blob = base64.b64encode(_dpapi(json.dumps(payload).encode("utf-8"), protect=True)).decode("ascii")
        staging = DEVICE_FILE.with_suffix(".tmp")
        staging.write_text(json.dumps({"v": CRED_VERSION, "dpapi": blob}))
        staging.replace(DEVICE_FILE)
    else:
        DEVICE_FILE.write_text(json.dumps(payload))
        try:
            DEVICE_FILE.chmod(0o600)
        except OSError:
            pass


def load_device():
    try:
        data = json.loads(DEVICE_FILE.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    if "dpapi" in data:  # encrypted with DPAPI (Windows only)
        if sys.platform != "win32":
            return None
        try:
            plain = _dpapi(base64.b64decode(data["dpapi"]), protect=False)
            data = json.loads(plain.decode("utf-8"))
        except (OSError, ValueError):
            return None
    if data.get("device_id") and data.get("secret"):
        return {"device_id": data["device_id"], "secret": data["secret"]}
    return None


def show_qr(link):
    try:
        import qrcode
    except ImportError:
        print("Tip: run 'pip install qrcode' to show a QR code here.")
        return
    qr = qrcode.QRCode(border=1)
    qr.add_data(link)
    qr.make(fit=True)
    qr.print_ascii(invert=True)


def pair_with_code(code, name):
    """Old way: the web page shows a code and you type it here."""
    try:
        r = httpx.post(f"{HTTP_URL}/api/pair/claim",
                       json={"code": code, "name": name},
                       headers={"User-Agent": USER_AGENT}, timeout=60)  # 60 s: free server may be asleep
    except httpx.HTTPError as e:
        print("Could not reach the server:", e)
        sys.exit(1)
    if r.status_code != 200:
        try:
            detail = r.json().get("detail", r.status_code)
        except ValueError:
            detail = r.status_code
        print("Pairing failed:", detail)
        sys.exit(1)
    save_device(r.json())
    print("Paired. Now run: python agent.py")


def pair_with_request(name, *, graphical=False):
    """New way: show a code and a QR here, then approve it on the phone or web page while signed in."""
    try:
        r = httpx.post(f"{HTTP_URL}/api/pair/request", json={"name": name},
                       headers={"User-Agent": USER_AGENT}, timeout=60)
        r.raise_for_status()
    except httpx.HTTPError as e:
        print("Could not get a pairing code from the server:", e)
        sys.exit(1)
    data = r.json()
    code, token = data["code"], data["poll_token"]
    link = f"{WEB_URL}/#pair={code}"
    if not graphical:
        print()
        show_qr(link)
    expires = int(time.time()) + data["expires_in"]
    try:
        webbrowser.open(f"{WEB_URL}/pair-display#pair={code}&expires={expires}")
    except OSError:
        pass
    if not graphical:
        print(f"\nPairing code: {code}")
        print(f"Or open: {link}")
    print("On your phone: scan the QR code, or go to Settings > Environments > Add environment and type the code.")
    print(f"Waiting for approval ({data['expires_in'] // 60} minutes). Press Ctrl+C to cancel.\n")
    deadline = time.time() + data["expires_in"]
    while time.time() < deadline:
        time.sleep(2)
        try:
            p = httpx.post(f"{HTTP_URL}/api/pair/poll",
                           json={"code": code, "poll_token": token},
                           headers={"User-Agent": USER_AGENT}, timeout=30)
        except httpx.HTTPError:
            continue  # network blip, try again
        if p.status_code == 404:
            break  # expired
        if p.status_code == 200 and p.json().get("status") == "approved":
            save_device(p.json())
            print("Pairing approved. Device credentials saved.")
            return
    print("The code expired. Run: python agent.py pair")
    sys.exit(1)


def pair():
    """One-time pairing. Leave the code empty to show a code here and approve it on the web page."""
    if load_device():
        again = input("This computer is already paired. Replace it? (y/n): ").strip().lower()
        if again != "y":
            print("Cancelled. Nothing changed.")
            return
    default_name = socket.gethostname()
    name = input(f"Name for this computer [{default_name}]: ").strip() or default_name
    code = input("Pairing code from the web page (leave empty to show a code here instead): ").strip()
    if code:
        pair_with_code(code, name)
    else:
        pair_with_request(name)


async def heartbeat(ws):
    """Tell the server every 10 seconds that this computer is alive."""
    try:
        while True:
            await asyncio.sleep(HEARTBEAT_SECONDS)
            await ws.send(json.dumps({"type": "ping"}))
    except Exception:
        pass


async def main():
    device = load_device()
    if not device:
        print("This computer is not paired. Run: python agent.py pair")
        return
    server_url = f"{BASE_URL}/ws/laptop/{device['device_id']}"
    auth = json.dumps({"type": "auth", "secret": device["secret"]})

    delay = 1
    while True:
        try:
            async with websockets.connect(server_url) as ws:
                await ws.send(auth)
                reply = json.loads(await asyncio.wait_for(ws.recv(), timeout=15))
                if reply.get("type") != "auth.ok":
                    print("Server rejected this computer. Pair again: python agent.py pair")
                    return
                connected_at = time.monotonic()
                print("Connected to ScreenPilot. Waiting for tasks.")
                beat = asyncio.create_task(heartbeat(ws))
                try:
                    async for raw in ws:
                        try:
                            msg = json.loads(raw)
                        except ValueError:
                            continue
                        if msg.get("type") == "task.start":
                            t = asyncio.create_task(safe_run(ws, msg))
                            running_tasks.add(t)
                            t.add_done_callback(running_tasks.discard)
                finally:
                    beat.cancel()
                    await asyncio.gather(beat, return_exceptions=True)
                    if time.monotonic() - connected_at >= 30:
                        delay = 1
            print(f"Server closed the connection (code {ws.close_code}).")
        except websockets.ConnectionClosed as e:
            code = getattr(getattr(e, "rcvd", None), "code", None)
            if code in (1008, 4001):
                print(f"Connection ended permanently (code {code}). If revoked, restart ScreenPilot with -PairAgain.")
                return
            print(f"Disconnected ({e}).")
        except (OSError, asyncio.TimeoutError, websockets.WebSocketException) as e:
            print(f"Disconnected ({type(e).__name__}: {e}).")
        print(f"Retrying in {delay} seconds.")
        await asyncio.sleep(delay)
        delay = min(delay * 2, 30)



if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "pair":
        try:
            pair()
        except KeyboardInterrupt:
            print("\nCancelled.")
    else:
        try:
            if "--repair" in sys.argv or ("--auto" in sys.argv and not load_device()):
                pair_with_request(socket.gethostname(), graphical=True)
            asyncio.run(main())
        except KeyboardInterrupt:
            print("\nStopped.")
