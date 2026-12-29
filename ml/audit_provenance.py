"""Replay the diagnosis selection without modifying frozen partitions or models."""
import csv, hashlib, json, re
from collections import Counter, defaultdict
from urllib.request import urlopen
import duckdb
from collect_errors import ROOT, SOURCE, VERSION, LABELS, extract

out = ROOT / "provenance"
out.mkdir(exist_ok=True)
base = f"https://huggingface.co/datasets/{SOURCE}"
api = f"https://huggingface.co/api/datasets/{SOURCE}/tree/{VERSION}/data"
manifest = json.loads((ROOT.parent/"diagnosis-results.json").read_text())["manifest"]

def sha(data):
    return hashlib.sha256(data).hexdigest()

def check(condition, message):
    if not condition:
        raise ValueError(message)

def save(name, rows):
    with (out/name).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

def read(name):
    data=(ROOT/name).read_bytes()
    if name in manifest:
        check(sha(data)==manifest[name]["sha256"],name)
    return list(map(json.loads,data.splitlines()))

with urlopen(api,timeout=30) as response:
    remote=json.load(response)
published={f["path"]:f["lfs"]["oid"] for f in remote if "lfs" in f}
old={r["issue"].rsplit("-",1)[0] for name in ["reports.jsonl","fresh-test.jsonl"] for r in read(name)}
parts={s:read(f"diag-{s}.jsonl") for s in ("train","val","test")}
def identity(r):
    return r["shard"],r["issue"],r["label"],r["text"]
wanted={identity(r) for rows in parts.values() for r in rows}
matches=defaultdict(list)
seen=set()
counts=Counter()
caps=Counter()
kept=[]
sources=[]
db=duckdb.connect()
for name,meta in manifest.items():
    if not name.endswith(".parquet"): continue
    path=ROOT/name
    source=meta["source"]
    digest=sha(path.read_bytes())
    check(digest==meta["sha256"]==published[source],name)
    url=f"{base}/resolve/{VERSION}/{source}"
    cursor=db.execute("select file_row_number, instance_id,model_name,eval_logs from read_parquet(?, file_row_number=true) order by file_row_number",[str(path)])
    n=0
    while batch:=cursor.fetchmany(100):
        for offset,issue,model,log in batch:
            check(offset==n,"Unexpected row order")
            n+=1
            counts["raw trajectories"]+=1
            if log and log.strip(): counts["nonempty logs"]+=1
            repo=issue.rsplit("-",1)[0]
            if repo in old: continue
            counts["trajectories after pilot exclusions"]+=1
            for label,text in extract(log or ""):
                counts["eligible message occurrences"]+=1
                record=dict(issue=issue,repo=repo,label=label,text=text,source=SOURCE,revision=VERSION,shard=name)
                ident=identity(record)
                if ident in wanted:
                    matches[ident].append((source,offset,model,sha(log.encode()),url))
                key=re.sub("[^a-z]+"," ",text.lower()).strip()
                if key in seen: continue
                seen.add(key)
                counts["distinct normalized messages"]+=1
                if label not in LABELS: continue
                counts["four target classes"]+=1
                if caps[repo,label]>=3: continue
                caps[repo,label]+=1
                kept.append(record)
    sources.append(dict(local=name,source=source,rows=n,sha256=digest,url=url))
check(len(kept)==len(wanted)==329,"Unexpected selection")
registry=[]
repositories={}
all_hits=[]
for split,rows in parts.items():
    repos={r["repo"] for r in rows}
    check(not repos.intersection(repositories),"Repository leakage")
    check([r for r in kept if r["repo"] in repos]==rows,"Replay mismatch "+split)
    for i,r in enumerate(rows,1):
        candidates=list(dict.fromkeys(matches[identity(r)]))
        file,offset,model,loghash,url=candidates[0]
        ref=f"{split}-{i:03d}"
        repo=r["repo"].replace("__","/",1)
        repositories.setdefault(r["repo"],dict(repository=repo,split=split,examples=0))["examples"]+=1
        registry.append(dict(example=ref,split=split,line_1based=i,instance_id=r["issue"],repository=repo,
            label=r["label"],source=file,replay_row_0based=offset,model_name=model,matching_rows=len(candidates),
            eval_logs_sha256=loghash,masked_text_sha256=sha(r["text"].encode()),download=url))
        for f,j,m,h,_ in candidates:
            all_hits.append(dict(example=ref,source=f,row_0based=j,model_name=m,eval_logs_sha256=h))
counts.update({"retained examples":len(registry),"distinct issue IDs":len({r["instance_id"] for r in registry}),
               "repositories":len(repositories),"multiple possible rows":sum(r["matching_rows"]>1 for r in registry),
               "distinct first-match rows":len({(r["source"],r["replay_row_0based"]) for r in registry})})
save("examples.csv",registry)
save("sources.csv",sources)
save("repositories.csv",sorted(repositories.values(),key=lambda r:r["repository"]))
save("all-matches.csv",all_hits)
report=dict(dataset=SOURCE,revision=VERSION,metadata=api,counts=counts,
            partitions={s:Counter(r["label"] for r in rows) for s,rows in parts.items()},
            hashes={n:sha((ROOT/n).read_bytes()) for n in ["reports.jsonl","fresh-test.jsonl",*[f"diag-{k}.jsonl" for k in parts]]})
(out/"audit.json").write_text(json.dumps(report,indent=2))
print(counts,report["partitions"])
