"""On-demand readiness probes. No prompts, tokens or generated requests sent."""
import asyncio
import os
from pathlib import Path
import subprocess

import httpx

from .registry import rank

PUBLIC = {
    "opencode":"https://opencode.ai/zen/v1/models",
    "kilo":"https://api.kilo.ai/api/gateway/models",
}


def login(command):
    try:
        result=subprocess.run(command+["login","status"],capture_output=True,timeout=8,
                              cwd=Path.home(),creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        return result.returncode==0
    except (OSError,subprocess.TimeoutExpired):
        return False


async def probe(client, agent, executable):
    key=agent["id"]
    if not agent["available"]:
        return {}
    try:
        if key in ("opencode","kilo","gateway"):
            if key=="kilo" and os.getenv("KILO_CONFIG_CONTENT"):
                return dict(reason="Custom Kilo endpoint unverified")
            endpoint="kilo" if key=="gateway" else key
            response=await client.get(PUBLIC[endpoint])
            response.raise_for_status()
            live={x["id"] for x in response.json()["data"]}
            models=["kilo-auto/free"] if key=="gateway" else agent["models"]
            options=[m for m in models if (key=="gateway" or m.startswith(endpoint+"/"))
                     and m.endswith(("-free",":free","/free")) and m.removeprefix(endpoint+"/") in live]
            if not options:
                return dict(reason="No matching free model in live catalogue")
            return dict(ready=True,free=True,models=options,access="Free model listed online")
        if key=="codex":
            cmd=executable(key)
            if not cmd or not await asyncio.to_thread(login,cmd):
                return dict(reason="Codex sign-in unconfirmed")
            url="https://chatgpt.com"
        elif key=="claude" and agent.get("authenticated"):
            url="https://api.anthropic.com"
        else:
            return dict(reason="Sign-in unverified. Manual selection only")
        response=await client.head(url)
        if not (200<=response.status_code<400 or response.status_code in (404,405)):
            return dict(reason="Service access unconfirmed")
        return dict(ready=True,access="Signed in · service reachable",models=agent["models"])
    except (httpx.HTTPError,ValueError,KeyError,TypeError,OSError):
        return dict(reason="Service check unavailable")


async def recommend(catalog, executable, **kwargs):
    async with httpx.AsyncClient(timeout=5) as client:
        results=await asyncio.gather(*(probe(client,a,executable) for a in catalog))
    checks={a["id"]:result for a,result in zip(catalog,results)}
    return rank(catalog,checks,**kwargs)
