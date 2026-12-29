"""Read-only audit of the frozen diagnosis benchmark. Never fit on this split."""
import csv, hashlib, os, re
os.environ["HF_HUB_OFFLINE"]="1"
from diagnose import (ROOT, LABELS, adapter, PeftModel, Index, load, data,
                      batch, torch, diagnose, metrics, json)

def regex(text):
    for label,pattern in [
        ("AssertionError",r"\bassert\b|!=|==|did not raise|not equal|is not (true|false)|expected .* got"),
        ("AttributeError",r"has no attr|no attribute|can't set attr|partially initialized|object has no|^module "),
        ("TypeError",r"argument|unexpected keyword|operand|not callable|not iterable|subscriptable|unsupported type"),
        ("ValueError",r"invalid|unpack|too many values|not enough|must be|cannot reshape|could not convert|out of range|not found|shape|parse"),
    ]:
        if re.search(pattern,text,re.I):
            return label
    return "TypeError"  # training majority

@torch.inference_mode()
def run():
    saved=json.loads((ROOT.parent/"diagnosis-results.json").read_text())
    for name in ("train","val","test"):
        f=ROOT/f"diag-{name}.jsonl"
        assert hashlib.sha256(f.read_bytes()).hexdigest()==saved["manifest"][f.name]["sha256"]
    rows=data("test")
    model=load().eval()
    base=[LABELS[batch(model,[r["text"]]).argmax().item()] for r in rows]
    model=PeftModel.from_pretrained(model,adapter,local_files_only=True).eval()
    index=Index()
    predictions=[]
    for i,r in enumerate(rows):
        a,b,c,d=diagnose(model,index,r["text"])
        predictions.append(dict(id=f"test-{i+1:03d}",actual=r["label"],majority="TypeError",
            regex=regex(r["text"]),base=base[i],adapted=a,retrieval=b,hybrid=c,shown=d or "withheld"))
    result={}
    for k in list(predictions[0])[2:]:
        pairs=[(p["actual"],p[k]) for p in predictions]
        used=[pair for pair in pairs if pair[1]!="withheld"]
        m=metrics(used,[0]*len(used))
        del m["mean_ms"],m["p95_ms"]
        if k in saved["test"]:
            assert m["classes"]==saved["test"][k]["classes"], k
        m["matrix"]=[[pairs.count((x,y)) for y in (*LABELS,"withheld")] for x in LABELS]
        result[k]=m
        print(k,m["n"],round(m["accuracy"],4),round(m["f1"],4),m["matrix"])
    (ROOT.parent/"benchmark-audit.json").write_text(json.dumps(dict(rows=LABELS,columns=[*LABELS,"withheld"],results=result),indent=2))
    with (ROOT/"benchmark-predictions.csv").open("w",newline="") as file:
        writer=csv.DictWriter(file,fieldnames=predictions[0])
        writer.writeheader()
        writer.writerows(predictions)

if __name__=="__main__":
    run()
