from pathlib import Path
import json
import random
from fetch_model import ROOT
from collect_reports import sample
from concurrent.futures import ThreadPoolExecutor

used = {json.loads(x)["issue"].rsplit("-",1)[0] for x in (ROOT/"reports.jsonl").read_text().splitlines()}
groups = {True:[],False:[]}
with ThreadPoolExecutor(4) as pool:
    for row in pool.map(sample,range(175,80000,1100)):
        if not row:
            continue
        repo=row["issue"].rsplit("-",1)[0]
        group=groups[bool(row["counts"].get("failed"))]
        if repo not in used and len(group)<8:
            group.append(row)
            used.add(repo)
n=min(map(len,groups.values()))
records=groups[True][:n]+groups[False][:n]
random.Random(44).shuffle(records)
with (ROOT/"fresh-test.jsonl").open("x") as out:
    for r in records:
        print(json.dumps(r),file=out)
print("Fresh test cases",len(records))
