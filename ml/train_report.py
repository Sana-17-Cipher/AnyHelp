import json
import random
import sys
import time
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import LoraConfig, get_peft_model
from report_model import ROOT, BASE, MODEL, REV, PASS, FAIL, instruction, sentence

balanced = "--balanced" in sys.argv
torch.set_num_threads(4)
torch.manual_seed(42)
tok = AutoTokenizer.from_pretrained(BASE,local_files_only=True)
model = AutoModelForCausalLM.from_pretrained(BASE,local_files_only=True)
model.config.use_cache = False
data = {k:list(map(json.loads,(ROOT/(k+".jsonl")).read_text().splitlines()))
        for k in ("train","validation","test")}


from report_scoring import batch, evaluate

def score(results):
    return sum(r["expected"]==r["predicted"] for r in results)


start=time.monotonic()
report=dict(model=MODEL, revision=REV, seed=42, learning_rate=0.001, epochs=3, batch_size=4)
report["balanced"]=balanced
report["baseline"]=evaluate(model, tok, data["validation" if balanced else "test"])
print("baseline",score(report["baseline"]),flush=True)
config=LoraConfig(task_type="CAUSAL_LM",r=8,lora_alpha=16,target_modules=["q_proj","v_proj"],
                  layers_to_transform=list(range(24,30)))
model=get_peft_model(model,config)
model.print_trainable_parameters()
optim=torch.optim.AdamW([p for p in model.parameters() if p.requires_grad],lr=0.001)
if balanced:
    positives=[r for r in data["train"] if sentence(r)==PASS]
    data["train"].extend(random.Random(42).choices(positives,k=31))
best=-1
report["validation"]=[]
for epoch in range(3):
    model.train()
    random.Random(42+epoch).shuffle(data["train"])
    for i in range(0,len(data["train"]),4):
        ids,labels=batch(tok, [(r,sentence(r)) for r in data["train"][i:i+4]])
        optim.zero_grad()
        if balanced:
            first = (labels != -100).long().argmax(1)
            logits = model(ids).logits[torch.arange(len(first)),first-1]
            loss = torch.nn.functional.cross_entropy(logits, labels[torch.arange(len(first)),first])
        else:
            loss=model(ids,labels=labels).loss
        loss.backward()
        optim.step()
    validation=score(evaluate(model, tok, data["validation"]))
    report["validation"].append(validation)
    print("epoch",epoch+1,"validation",validation,flush=True)
    if validation>best:
        best=validation
        report["selected_epoch"]=epoch+1
        model.save_pretrained(ROOT/("balanced-adapter" if balanced else "adapter"))
from peft import PeftModel
model=PeftModel.from_pretrained(model.unload(),ROOT/("balanced-adapter" if balanced else "adapter"))
report["adapted"]=evaluate(model, tok, data["validation" if balanced else "test"])
report["seconds"]=time.monotonic()-start
(ROOT/("balanced-validation.json" if balanced else "results.json")).write_text(json.dumps(report,indent=2))
print("adapted",score(report["adapted"]),report["seconds"])
