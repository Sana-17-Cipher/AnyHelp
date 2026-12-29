"""Run the installed Kilo CLI as a tool-denied model client."""
import asyncio
import json
import os
import hashlib
import tempfile
from pathlib import Path

from orchestration.permissions import Denied


async def generate(command, model, prompt):
    if len(command)!=1 or not Path(command[0]).is_absolute():
        raise Denied("Expected native Kilo executable")
    digest=hashlib.sha256()
    with open(command[0],"rb") as binary:
        for chunk in iter(lambda:binary.read(1048576),b""):
            digest.update(chunk)
    if digest.hexdigest()!="f2899fe4a13414dcb5ef42730e4ace191c432eccd4c0902edff28de7d098a522":
        raise Denied("Unverified Kilo binary")
    with tempfile.TemporaryDirectory() as home:
        env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "PATH", "COMSPEC", "PATHEXT") if k in os.environ}
        for key in ("HOME","USERPROFILE","APPDATA","LOCALAPPDATA","TEMP","TMP","XDG_CONFIG_HOME","XDG_DATA_HOME","XDG_CACHE_HOME","XDG_STATE_HOME"):
            env[key] = home
        env.update(OPENCODE_DISABLE_PROJECT_CONFIG="true", OPENCODE_DISABLE_AUTOUPDATE="true",
                   OPENCODE_DISABLE_CLAUDE_CODE="true", OPENCODE_PERMISSION='{"*":"deny"}')
        from kilo_native import native_config
        if model!="kilo/kilo-auto/free":
            raise Denied("Select Kilo Auto Free")
        env,model=native_config(model,False,env)
        config=json.loads(env["KILO_CONFIG_CONTENT"])
        config.update(permission={"*":"deny"},agent={"anyhelp":{"mode":"primary","permission":{"*":"deny"}}})
        env["KILO_CONFIG_CONTENT"]=json.dumps(config)
        proc = await asyncio.create_subprocess_exec(*command, "run", "--pure", "--agent", "anyhelp",
            "--model", model, "--format", "json", cwd=home, env=env,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            out, _ = await asyncio.wait_for(proc.communicate(prompt.encode()), 100)
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        events = [json.loads(line) for line in out.splitlines() if line.strip()]
        if proc.returncode or any(e["type"] in ("error","tool_use") for e in events):
            raise ValueError("Kilo unavailable or attempted a native tool")
        return "".join(e["part"]["text"] for e in events if e["type"]=="text").strip()
