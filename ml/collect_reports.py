"""Keep only pytest counts and identifiers from real agent evaluations."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import re
from urllib.request import urlopen
from fetch_model import ROOT

SOURCE = "nebius/SWE-agent-trajectories"
VERSION = "68195a1450865274106246d0d0296a1d6807b88e"


def sample(offset):
    url = f"https://datasets-server.huggingface.co/rows?dataset={SOURCE}&config=default&split=train&offset={offset}&length=3"
    try:
        with urlopen(url,timeout=25) as response:
            rows = json.load(response)["rows"]
    except OSError:
        return None
    for entry in rows:
        row = entry["row"]
        tail = (row.get("eval_logs") or "").strip().splitlines()
        if len(tail)<3 or tail[-1] not in ("All tests passed.", "Some tests failed."):
            continue
        line = tail[-3]
        counts = {k:int(n) for n,k in re.findall(r"(\d+) (passed|failed|skipped)\b",line)}
        if not counts or re.search(r"\berrors?\b",line) or not line.startswith("=="):
            continue
        if bool(counts.get("failed")) != (tail[-1]=="Some tests failed."):
            continue
        return dict(issue=row["instance_id"],index=entry["row_idx"],counts=counts,
                    collected=datetime.now(timezone.utc).isoformat(),source=SOURCE,revision=VERSION)


if __name__ == "__main__":
    ROOT.mkdir(exist_ok=True)
    seen = set()
    with ThreadPoolExecutor(4) as pool, (ROOT/"reports.jsonl").open("x") as out:
        for record in pool.map(sample, range(350,80000,820)):
            if record and record["issue"] not in seen:
                seen.add(record["issue"])
                print(json.dumps(record),file=out,flush=True)
    print(len(seen))
