"""Prepare a blinded review and a separate per-issue attribution register."""
import csv, json, random, sys, hashlib
from collections import Counter
from fetch_model import ROOT
import duckdb
from urllib.request import urlopen

def save(path,rows):
    with path.open("w",encoding="utf-8-sig",newline="") as file:
        writer=csv.DictWriter(file,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

def read(path):
    with path.open(encoding="utf-8-sig") as file:
        return list(csv.DictReader(file))

sheet=ROOT/"blind-labels.csv"
rows=[json.loads(line) for split in ("train","val","test") for line in (ROOT/f"diag-{split}.jsonl").read_text().splitlines()]
random.Random(729).shuffle(rows)
cases={f"R{i:03d}":r for i,r in enumerate(rows,1)}
def quote(text):
    return "'"+text if text.lstrip().startswith(("=","-","+","@")) else text

if "--score" in sys.argv:
    review=read(sheet)
    assert len(review)==len(cases)==len({r["id"] for r in review})
    stats=Counter()
    for r in review:
        ref=cases[r["id"]]
        assert quote(ref["text"])==r["message"]
        label=r["review_label"].strip()
        if not label: continue
        assert r["reviewer"].strip() and label in {x["label"] for x in rows}|{"Unclear","Other"}
        stats["unclear" if label=="Unclear" else "agree" if label==ref["label"] else "disagree"]+=1
    print(dict(stats), "unreviewed", len(rows)-sum(stats.values()))
else:
    if not sheet.exists():
        save(sheet,[dict(id=k,message=quote(v["text"]),review_label="",reviewer="",notes="") for k,v in cases.items()])
    rev="11dcbfb30e19552df2a2f8030bd764adc95c92a5"
    source=ROOT/"license-source.parquet"
    url=f"https://huggingface.co/datasets/nebius/SWE-bench-extra/resolve/{rev}/data/train-00000-of-00001.parquet"
    if not source.exists():
        with urlopen(url,timeout=120) as f: source.write_bytes(f.read())
    with urlopen(f"https://huggingface.co/api/datasets/nebius/SWE-bench-extra/tree/{rev}/data",timeout=30) as f:
        assert hashlib.sha256(source.read_bytes()).hexdigest()==json.load(f)[0]["lfs"]["oid"]
    index={i:(repo,commit,lic) for i,repo,commit,lic in duckdb.connect().execute(
        "select instance_id,repo,base_commit,license from read_parquet(?)",[str(source)]).fetchall()}
    licenses=[]
    for issue,n in sorted(Counter(r["issue"] for r in rows).items()):
        repo,commit,lic=index.get(issue,(issue.rsplit("-",1)[0].replace("__","/",1),"",""))
        licenses.append(dict(instance_id=issue,repository=repo,examples=n,base_commit=commit,
            reported_license=lic or "Unknown",source=url if commit else "",tree=f"https://github.com/{repo}/tree/{commit}" if commit else ""))
    dev="https://huggingface.co/datasets/princeton-nlp/SWE-bench/resolve/e48e2bd1e9fecd5bbd641e9414ac59da9f2e69f6/data/dev-00000-of-00001.parquet"
    more=ROOT/"dev-license.parquet"
    if not more.exists():
        with urlopen(dev,timeout=60) as f: more.write_bytes(f.read())
    dev_index=dict(duckdb.connect().execute("select instance_id,base_commit from read_parquet(?)",[str(more)]).fetchall())
    for r in licenses:
        r.update(evidence="SWE-bench-extra metadata",license_api="")
        if r["base_commit"]: continue
        issue=r["instance_id"]
        commit=dev_index.get(issue)
        src=dev
        evidence="SWE-bench dev base commit"
        if issue=="c0fec0de__anytree-232":
            src="https://api.github.com/repos/c0fec0de/anytree/pulls/232"
            commit="6fe3851a23f3e6c94ef337b4262141ad4bb78f85"
            evidence="PR base only, dataset revision unconfirmed"
        if not commit: raise ValueError(issue)
        api=f"https://api.github.com/repos/{r['repository']}/license?ref={commit}"
        with urlopen(api,timeout=20) as f: lic=json.load(f)["license"]["spdx_id"]
        r.update(base_commit=commit,source=src,evidence=evidence,license_api=api,
                 reported_license=lic.lower(),tree=f"https://github.com/{r['repository']}/tree/{commit}")
    save(ROOT/"provenance"/"licenses.csv",licenses)
    print(len(licenses),sum(bool(r["base_commit"]) for r in licenses),Counter(r["reported_license"] for r in licenses).most_common(10))
