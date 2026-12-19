import asyncio
import importlib.util
import json
import time
from tempfile import TemporaryDirectory
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main

issuer = "https://test.invalid/auth/v1"
key = ec.generate_private_key(ec.SECP256R1())
wrong_key = ec.generate_private_key(ec.SECP256R1())
public_jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(key.public_key()))
public_jwk["kid"] = "test-key"

async def jwks(force=False):
    return [public_jwk]

async def check_jwt():
    claims = {"sub":"test-user", "iss":issuer, "aud":main.JWT_AUDIENCE}
    def issue(k, expiry):
        return jwt.encode({**claims, "exp": expiry}, k, algorithm="ES256", headers={"kid":"test-key"})
    with patch.multiple(main, SUPABASE_URL="https://test.invalid", SUPABASE_JWT_ISSUER=issuer, get_jwks=jwks):
        assert await main.verify_jwt_claims(issue(key,time.time()+60))
        claims["iat"] = int(time.time()) + 3
        assert await main.verify_jwt_claims(issue(key,time.time()+60))
        assert not await main.verify_jwt_claims(issue(key,time.time()-1))
        claims["nbf"] = int(time.time()) + 3
        assert not await main.verify_jwt_claims(issue(key,time.time()+60))
        del claims["nbf"]
        claims["iat"] = int(time.time()) + 30
        assert not await main.verify_jwt_claims(issue(key,time.time()+60))
        del claims["iat"]
        assert await main.verify_jwt_claims(issue(wrong_key,time.time()+60)) is None
        assert await main.verify_jwt_claims(issue(key,time.time()-60)) is None
asyncio.run(check_jwt())

spec = importlib.util.spec_from_file_location("agent", Path(__file__).resolve().parents[2] / "laptop-agent" / "agent.py")
sys.path.insert(0, str(Path(spec.origin).parent))
agent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent)
with TemporaryDirectory() as directory:
    agent.DEVICE_FILE = Path(directory) / "device.json"
    credential = {"device_id":"test-device","secret":"plaintext-must-not-be-saved"}
    agent.save_device(credential)
    assert credential["secret"] not in agent.DEVICE_FILE.read_text()
    assert agent.load_device() == credential
print("JWT signature and expiry and Windows DPAPI round-trip passed.")

# Exercise the unattended pairing path without contacting the real Supabase project
# or opening a browser on the machine running the check.
with TemporaryDirectory() as directory:
    agent.DEVICE_FILE = Path(directory) / "device.json"
    synthetic_code = "012345"
    request_response = agent.httpx.Response(
        200,
        request=agent.httpx.Request("POST", "https://test.invalid/api/pair/request"),
        json={"code": synthetic_code, "poll_token": "synthetic-token", "expires_in": 60},
    )
    poll_response = agent.httpx.Response(200, json={"status": "approved", **credential})
    with (
        patch.object(agent.httpx, "post", side_effect=[request_response, poll_response]),
        patch.object(agent.webbrowser, "open", return_value=True) as browser,
        patch.object(agent.time, "sleep"),
    ):
        agent.pair_with_request("Test laptop", graphical=True)
        page = browser.call_args.args[0]
        assert "/pair-display#pair=012345&expires=" in page
        assert "synthetic-token" not in page
        assert agent.load_device() == credential
print("Graphical pairing opened the browser and persisted the approved credentials.")
