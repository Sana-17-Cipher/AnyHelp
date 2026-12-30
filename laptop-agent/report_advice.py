"""Produce bounded, local-only advice. Neither the CLI nor the model can emit UI text."""
import asyncio
import json
import os
from pathlib import Path
import re
from diagnosis import LABELS, extract
from planner import clean

ML = Path(__file__).resolve().parents[1] / "ml"
PYTHON = ML / ".venv" / "Scripts" / "python.exe"
LIMIT = asyncio.Semaphore(1)

HINTS = {
    "TypeError": "Check the input types and argument list against the function signature.",
    "ValueError": "Check the failing input against the accepted format, range and shape.",
    "AttributeError": "Check the object type and whether it defines the requested member.",
    "AssertionError": "Compare the actual and expected results in the first failing test.",
}

def candidate(log):
    for line in log[:64000].splitlines():
        location = re.fullmatch(r"\s*[^\r\n]+\.py:\d+: (\w+Error)\s*", line)
        if location and location[1] in LABELS:
            return location[1], ""
        header=re.match(r"^\s*(?:E\s+|(?:FAILED|ERROR) .+? - )?(\w+Error):",line)
        if header and header[1] in LABELS:
            return header[1],""
    # Some pytest summaries retain a message but omit the exception class.
    for line in log[:64000].splitlines():
        m=re.match(r"^(?:ERROR|FAILED) \S+\.py::\S+ - (.{10,300})$",line)
        if m and clean(m[1])==m[1] and not re.search(r"\b\w*(?:Error|Exception)\b",m[1]):
            masked=next(extract("TypeError: "+m[1]),None)
            if masked:
                return None,masked[1]

def test_counts(notes):
    summaries = [s for s in notes if s.startswith("Test output: ")]
    if len(summaries)!=1:
        return None
    values=re.findall(r"(\d+) (passed|failed|skipped|errors?)\b",summaries[0].lower())
    if len(dict((k,n) for n,k in values))!=len(values):
        return None
    return {k:int(n) for n,k in values}

def summary(notes):
    counts=test_counts(notes)
    if not counts:
        return ""
    if any(counts.get(k) for k in ("failed","error","errors")):
        return "Review the failing tests before retrying."
    if counts.get("passed") and not any(not n.startswith("Test output:") for n in notes):
        return "Check remaining requirements before closing the task."
    return ""

async def predict(text, details=False):
    if not PYTHON.exists() or not (ML/"local/diagnosis-adapter/adapter_config.json").exists():
        return None
    async with LIMIT:
        proc=await asyncio.create_subprocess_exec(str(PYTHON),str(ML/"diagnose.py"),*(["--details"] if details else []),cwd=ML,
            env={**os.environ,"HF_HUB_OFFLINE":"1","HF_HUB_DISABLE_TELEMETRY":"1"},
            stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL)
        try:
            reply,_=await asyncio.wait_for(proc.communicate(json.dumps(text).encode()),60)
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        if not proc.returncode:
            return reply.decode().strip()

async def recommendation(failure):
    label,text=failure
    if label:
        return f"Observed {label}. {HINTS[label]}"
    predicted=await predict(text)
    if predicted in HINTS:
        return f"Possible {predicted} (local model estimate). {HINTS[predicted]} Verify against the full traceback."

async def inspect_log(log):
    if not isinstance(log,str) or len(log)>4000 or clean(log)!=log:
        return "Use a short, redacted pytest summary without credentials."
    sample = candidate(log)
    if not sample:
        return "No supported exception or usable pytest summary. Include the FAILED line."
    if sample[0]:
        return "Traceback evidence (no model needed). " + await recommendation(sample)
    raw = await predict(sample[1], details=True)
    if not raw:
        return "Local model unavailable. Check the adapter and Python environment."
    values = json.loads(raw)
    if not isinstance(values,list) or len(values)!=4 or any(v not in LABELS for v in values[:3]) or values[3] not in (*LABELS,None):
        raise ValueError("Invalid diagnosis")
    adapted, nearest, _, accepted = values
    source = f"SmolLM2-135M-Instruct + LoRA predicted {adapted}. Retrieval suggested {nearest}. "
    if not accepted:
        return source + "Insufficient evidence for a recommendation. Check the traceback."
    return source + f"Possible {accepted}. {HINTS[accepted]} Verify against the traceback."
