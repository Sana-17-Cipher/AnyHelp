"""No host mounts or network. Transfer only the exact files approved for this run."""
import json
import os
import subprocess
from pathlib import Path

IMAGE = "sha256:116b800c3754b440ee0aa3ed2f20f5bf3d99a554bfd9adeea09ea8017f6e85f5"
DOCKER = Path(os.environ.get("LOCALAPPDATA",""))/"Programs/DockerDesktop/resources/bin/docker.exe"


def run(files, command):
    from orchestration.permissions import valid
    if not files or not all(valid(n) for n in files):
        raise ValueError("Invalid snapshot")
    entry=command.partition(" ")[2]
    image=IMAGE
    if command=="pytest" or (command.startswith("python ") and entry in files and entry.endswith(".py")):
        image="sha256:4175929bed1d8e7ad58fbb3eb42d54a3d05ec70f162f3c157640c6841bf51504"
        launcher="""import json,sys,os
for name,text in json.load(sys.stdin).items():
    with open(name,'x') as f: f.write(text)
os.execv(sys.executable,[sys.executable,*sys.argv[1:]])"""
        args=["python","-I","-c",launcher]+(["-B","-m","pytest","-q","-p","no:cacheprovider"] if command=="pytest" else [entry])
    else:
        if command=="npm test":
            cmd=["npm","test"]
        elif command in ("node --test","node --check") and len(files)==1:
            cmd=["node",entry,*files]
        elif command.startswith("node ") and entry in files and entry.endswith(".js"):
            cmd=["node",entry]
        else:
            raise ValueError("Unsupported command")
        launcher="""const fs=require('fs');
        const files=JSON.parse(fs.readFileSync(0,'utf8'));
        for(const [name,text] of Object.entries(files)) fs.writeFileSync(name,text,{flag:'wx'});
        const r=require('child_process').spawnSync(process.argv[1],process.argv.slice(2),{timeout:15000,maxBuffer:32768});
        process.stdout.write(r.stdout||'');process.stderr.write(r.stderr||'');process.exit(r.status??1)"""
        args=["node","-e",launcher,"--",*cmd]
    result = subprocess.run([str(DOCKER),"--context","desktop-linux","run","--pull=never","--rm","-i",
        "--network=none","--read-only","--cap-drop=ALL","--security-opt=no-new-privileges",
        "--user=1000:1000","--memory=256m","--cpus=1","--pids-limit=48",
        "--tmpfs=/work:rw,noexec,nosuid,nodev,size=8m,mode=1777","-w","/work",
        "-e","HOME=/work","-e","TMPDIR=/work","--ulimit","fsize=1048576:1048576",
        image,"timeout","-s","KILL","20","sh","-c",'timeout -s KILL 17 "$@" > /work/.result 2>&1; rc=$?; head -c 4000 /work/.result; exit $rc',"runner",*args],
        input=json.dumps(files).encode(),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=35)
    if result.returncode in (125,126,127):
        raise ValueError("Isolated runner unavailable")
    return "Exit %d\n%s"%(result.returncode,result.stdout[:4000].decode("utf8","replace"))
