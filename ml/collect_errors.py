"""Extract masked failure messages from pinned SWE-agent parquet shards."""
import sys, json, re, duckdb, random, hashlib
from collections import Counter
from collect_reports import ROOT, SOURCE, VERSION
sys.path.insert(0,str(ROOT.parents[1]/"laptop-agent"))
from diagnosis import extract, LABELS

def collect():
    old={json.loads(s)["issue"].rsplit("-",1)[0] for name in ["reports","fresh-test"] for s in (ROOT/(name+".jsonl")).read_text().splitlines()}
    seen=set()
    manifest=json.loads((ROOT.parent/"diagnosis-results.json").read_text())["manifest"]
    for name,meta in manifest.items():
        if not name.endswith(".parquet"): continue
        path=ROOT/name
        if not path.exists():
            import subprocess
            subprocess.run(["curl.exe","-fsSL","--retry","2","--max-time","240",
                f"https://huggingface.co/datasets/{SOURCE}/resolve/{VERSION}/{meta['source']}","-o",str(path)],check=True)
        if hashlib.sha256(path.read_bytes()).hexdigest()!=meta["sha256"]:
            raise ValueError(f"Shard mismatch: {name}")
    for path in sorted(ROOT.glob("part*.parquet")):
        if path.stem not in ["part"]+["part"+str(i) for i in range(1,7)]: continue
        cursor=duckdb.connect().execute("select instance_id, eval_logs from read_parquet(?)",[str(path)])
        while batch:=cursor.fetchmany(50):
            for issue,logs in batch:
                repo=issue.rsplit("-",1)[0]
                if repo in old: continue
                for label,text in extract(logs or ""):
                    key=re.sub(r"[^a-z]+"," ",text.lower()).strip()
                    if key in seen: continue
                    seen.add(key)
                    yield dict(issue=issue,repo=repo,label=label,text=text,source=SOURCE,revision=VERSION,shard=path.name)

if __name__=="__main__":
    data=[]
    counts=Counter()
    for r in collect():
        key=r["repo"],r["label"]
        if r["label"] in LABELS and counts[key]<3:
            data.append(r)
            counts[key]+=1
    groups=sorted({r["repo"] for r in data})
    # Stratify using labels only. No model outputs participate in splitting.
    def partition(seed):
        g=groups.copy()
        random.Random(seed).shuffle(g)
        n=round(len(g)*.2)
        return {repo:("test" if i<n else "val" if i<2*n else "train") for i,repo in enumerate(g)}
    def imbalance(mapping):
        c=Counter((mapping[r["repo"]],r["label"]) for r in data)
        return sum(abs(c[s,k]-.2*sum(c[j,k] for j in ("train","val","test"))) for k in LABELS for s in ("val","test"))
    split=min(map(partition,range(500)),key=imbalance)
    for s in ("train","val","test"):
        records=[r for r in data if split[r["repo"]]==s]
        print(s,len(records),Counter(r["label"] for r in records))
        if "--freeze" in sys.argv:
            with (ROOT/f"diag-{s}.jsonl").open("x") as f:
                for r in records: print(json.dumps(r),file=f)
