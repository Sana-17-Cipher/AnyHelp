import hashlib
import json
import time
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main

device_id = str(uuid4())
rows = {}
origin = main.ALLOWED_ORIGINS[0]
headers = {"Authorization": "Bearer owner"}
different = {"Authorization": "Bearer other"}

async def user(token):
    return {"id": token} if token in ("owner", "other") else None

def database(request):
    params = request.url.params
    if request.method == "POST":
        rows[device_id] = {"id": device_id, **json.loads(request.content)}
        return httpx.Response(201, json=[rows[device_id]])
    if request.method == "PATCH":
        return httpx.Response(204)
    candidates = [row for row in rows.values() if all(
        value == "eq." + row[key] for key, value in params.items() if key in ("id","user_id")
    )]
    if request.method == "DELETE":
        for row in candidates:
            del rows[row["id"]]
    return httpx.Response(200, json=candidates)

def db_client():
    return httpx.AsyncClient(transport=httpx.MockTransport(database))

def expect_closed(ws, code):
    try:
        ws.receive_json()
    except WebSocketDisconnect as error:
        assert error.code == code, error.code
    else:
        raise AssertionError("Socket still open")

with patch.multiple(main, SUPABASE_URL="https://test.invalid", SUPABASE_SECRET_KEY="fake",
                    http_client=db_client, get_allowed_user=user):
    with TestClient(main.app) as client:
        def start():
            response = client.post("/api/pair/request", json={"name": "Smoke laptop"})
            assert response.status_code == 200, response.text
            return response.json()
        def approve(code, credentials=headers):
            return client.post("/api/pair/approve", json={"code":code}, headers=credentials)
        def poll(pair, token=None):
            return client.post("/api/pair/poll",json={"code":pair["code"],
                               "poll_token":token or pair["poll_token"]})
        expired = start()
        main.pair_requests[expired["code"]]["expires"] = time.time() - 1
        assert approve(expired["code"]).status_code == 400
        pair = start()
        assert approve(pair["code"], {}).status_code == 401
        assert poll(pair, "invalid").status_code == 404
        assert poll(pair).json()["status"] == "pending"
        assert approve(pair["code"]).status_code == 200
        assert approve(pair["code"]).status_code == 400
        credentials = poll(pair).json()
        assert poll(pair).status_code == 404
        assert rows[device_id]["secret_hash"] == hashlib.sha256(credentials["secret"].encode()).hexdigest()
        assert client.delete("/api/devices/" + device_id, headers=different).status_code == 404
        for bad_origin, jwt in [("https://untrusted.invalid", "owner"), (origin,"other")]:
            with client.websocket_connect("/ws/phone/" + device_id, headers={"origin":bad_origin}) as ws:
                if bad_origin == origin: ws.send_json({"type":"auth","jwt":jwt})
                expect_closed(ws, 1008)
        def login(ws):
            ws.send_json({"type":"auth","secret":credentials["secret"]})
        path = "/ws/laptop/" + device_id
        async def unavailable(*args):
            raise main.HTTPException(503, "Device verification unavailable")

        with patch.object(main, "device_secret_ok", unavailable):
            with client.websocket_connect(path) as laptop:
                login(laptop)
                expect_closed(laptop, 1013)

        with client.websocket_connect(path) as laptop:
            login(laptop)
            assert laptop.receive_json()["type"] == "auth.ok"
        with client.websocket_connect(path) as laptop:
            login(laptop)
            assert laptop.receive_json()["type"] == "auth.ok"
            with client.websocket_connect(path) as replacement:
                login(replacement)
                assert replacement.receive_json()["type"] == "auth.ok"
                expect_closed(laptop, 4001)
                with client.websocket_connect("/ws/phone/" + device_id,headers={"origin":origin}) as phone:
                    phone.send_json({"type":"auth","jwt":"owner"})
                    assert phone.receive_json()["online"]
                    phone.send_json({"type":"ping","jwt":"owner"})
                    while phone.receive_json()["type"] != "pong": pass
                    phone.send_json({"type":"task.start","prompt":"synthetic","task_id":"smoke"})
                    assert replacement.receive_json()["prompt"] == "synthetic"
                    replacement.send_json({"type":"task.event","text":"reply"})
                    assert phone.receive_json()["text"] == "reply"
                    assert client.delete("/api/devices/" + device_id,headers=headers).status_code == 200
                    expect_closed(phone, 1008)
                    expect_closed(replacement, 1008)
        with client.websocket_connect(path) as laptop:
            login(laptop)
            expect_closed(laptop, 1008)
        for _ in range(10): approve("invalid")
        assert approve("invalid").status_code == 429
print("Pairing, relay, duplicate connection, ownership, origin, rate limit and revocation checks passed.")
