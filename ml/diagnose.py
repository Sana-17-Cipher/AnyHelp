"""Constrained next-token diagnosis. Never supply the exception class as evidence."""
import json,sys,random,time
from collections import Counter
from fetch_model import ROOT,BASE,MODEL,REV
sys.path.insert(0,str(ROOT.parents[1]/"laptop-agent"))
from diagnosis import LABELS
import torch
from transformers import AutoTokenizer,AutoModelForCausalLM
from peft import LoraConfig,get_peft_model,PeftModel

torch.set_num_threads(4)
adapter=ROOT/"diagnosis-adapter"
tok=AutoTokenizer.from_pretrained(BASE,local_files_only=True)
codes=[tok.encode(" "+label,add_special_tokens=False)[0] for label in LABELS]
assert len(set(codes))==len(LABELS)

def load():
    model=AutoModelForCausalLM.from_pretrained(BASE,local_files_only=True)
    model.config.use_cache=False
    return model

def batch(model,texts):
    inputs=tok(["Python failure: "+s+"\nException:" for s in texts],
               padding=True,truncation=True,max_length=64,return_tensors="pt")
    base=model.get_base_model() if isinstance(model,PeftModel) else model
    h=base.model(**inputs).last_hidden_state
    return h[torch.arange(len(texts)),inputs.attention_mask.sum(1)-1] @ base.lm_head.weight[codes].T

@torch.inference_mode()
def evaluate(model,rows):
    model.eval()
    pairs=[]
    timings=[]
    for r in rows:
        t=time.perf_counter()
        prediction=batch(model,[r["text"]]).argmax().item()
        timings.append((time.perf_counter()-t)*1000)
        pairs.append((r["label"],LABELS[prediction]))
    return metrics(pairs,timings)

def metrics(pairs,timings):
    if not pairs: return {"n":0}
    metrics={}
    for label in LABELS:
        tp=pairs.count((label,label))
        p=tp/max(1,sum(y==label for x,y in pairs))
        n=sum(x==label for x,y in pairs)
        rec=tp/max(n,1)
        metrics[label]=dict(precision=p,recall=rec,f1=2*p*rec/(p+rec) if p+rec else 0,support=n)
    return dict(n=len(pairs),accuracy=sum(x==y for x,y in pairs)/len(pairs),classes=metrics,
                mean_ms=sum(timings)/len(timings),p95_ms=sorted(timings)[int(len(timings)*.95)],
                **{k:sum(v[k] for v in metrics.values())/len(LABELS) for k in ("precision","recall","f1")})

def data(name):
    return list(map(json.loads,(ROOT/f"diag-{name}.jsonl").read_text().splitlines()))

def train():
    train,val=data("train"),data("val")
    stats=dict(model=MODEL,revision=REV,seed=42,epochs=[],baseline=evaluate(load(),val))
    print("base validation",stats["baseline"]["accuracy"],flush=True)
    best=-1
    counts=Counter(r["label"] for r in train)
    weights=torch.tensor([len(train)/counts[k] for k in LABELS])
    for rank,lr,epochs in [(4,.001,3),(8,.0005,5)]:
        torch.manual_seed(42)
        model=get_peft_model(load(),LoraConfig(task_type="CAUSAL_LM",target_modules=["q_proj","v_proj"],
              layers_to_transform=list(range(24,30)),r=rank,lora_alpha=2*rank))
        opt=torch.optim.AdamW([p for p in model.parameters() if p.requires_grad],lr=lr)
        for epoch in range(1,epochs+1):
            model.train()
            rows=train.copy()
            random.Random(42+epoch).shuffle(rows)
            for i in range(0,len(rows),8):
                group=rows[i:i+8]
                opt.zero_grad()
                scores=batch(model,[r["text"] for r in group])
                loss=torch.nn.functional.cross_entropy(scores,torch.tensor([LABELS.index(r["label"]) for r in group]),weight=weights)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(),1.)
                opt.step()
            result=evaluate(model,val)
            config=dict(rank=rank,lr=lr,epoch=epoch)
            print(config,result["accuracy"],result["f1"],flush=True)
            stats["epochs"].append(dict(**config,metrics=result))
            if result["f1"]>best:
                stats["best"]=config
                best=result["f1"]
                model.save_pretrained(adapter)
            (ROOT/"diag-validation.json").write_text(json.dumps(stats,indent=2))

from similarity import Index

@torch.inference_mode()
def diagnose(model,index,text,timing=None):
    start=time.perf_counter()
    sims=index.scores(text,LABELS)
    mid=time.perf_counter()
    neural=batch(model,[text])[0].softmax(0).tolist()
    if timing is not None:
        timing.update(retrieval=(mid-start)*1000,adapted=(time.perf_counter()-mid)*1000)
    def top(scores):
        return LABELS[scores.index(max(scores))]
    # Prefer close matches. Only show weaker matches when both methods agree.
    retrieval=top(sims)
    adapted=top(neural)
    combined=top([a+.25*b for a,b in zip(sims,neural)])
    strong=max(sims)>=.5 and combined==retrieval
    agree=max(sims)>=.35 and retrieval==adapted
    return adapted,retrieval,combined,combined if strong or agree else None

if __name__=="__main__":
    if "--train" in sys.argv: train()

    elif "--final" in sys.argv or "--validate" in sys.argv:
        final="--final" in sys.argv
        path=ROOT/("diag-final.json" if final else "diag-comparison.json")
        groups=[{r["repo"] for r in data(k)} for k in ("train","val","test")]
        assert sum(map(len,groups))==len(set.union(*groups))
        rows=data("test" if final else "val")
        with path.open("x" if final else "w") as out:
            result=dict(base=evaluate(load(),rows))
            model=PeftModel.from_pretrained(load(),adapter,local_files_only=True).eval()
            index=Index()
            labels=["adapted","retrieval","hybrid","shown"]
            pairs={k:[] for k in labels}
            elapsed={k:[] for k in labels}
            for row in rows:
                t=time.perf_counter()
                timing={}
                choices=diagnose(model,index,row["text"],timing)
                ms=(time.perf_counter()-t)*1000
                for name,pred in zip(labels,choices):
                    if pred:
                        pairs[name].append((row["label"],pred))
                        elapsed[name].append(timing.get(name,ms))
            for k in labels: result[k]=metrics(pairs[k],elapsed[k])
            json.dump(result,out,indent=2)
            for k,v in result.items(): print(k,{a:b for a,b in v.items() if a!="classes"})
    else:
        model=PeftModel.from_pretrained(load(),adapter,local_files_only=True).eval()
        result=diagnose(model,Index(),json.load(sys.stdin))
        print(json.dumps(result) if "--details" in sys.argv else result[-1] or "")
