import json
import torch
from transformers import AutoTokenizer, AutoModelForCausalLM
from peft import PeftModel
from fetch_model import ROOT, BASE
from report_scoring import evaluate
from report_model import PASS, FAIL

torch.set_num_threads(4)
def load(name):
    return list(map(json.loads,(ROOT/name).read_text().splitlines()))

rows=load("fresh-test.jsonl")
original=load("reports.jsonl")
def repos(rows):
    return {r["issue"].rsplit("-",1)[0] for r in rows}
assert not repos(rows) & repos(original)
assert len(rows)==len(repos(rows))==14
tok=AutoTokenizer.from_pretrained(BASE,local_files_only=True)
model=AutoModelForCausalLM.from_pretrained(BASE,local_files_only=True)
report={"base":evaluate(model,tok,rows)}
model=PeftModel.from_pretrained(model,ROOT/"balanced-adapter",local_files_only=True)
report["adapted"]=evaluate(model,tok,rows)
for name,results in report.items():
    print(name, [sum(r["expected"]==r["predicted"]==label for r in results) for label in [FAIL,PASS]])
with (ROOT/"fresh-results.json").open("x") as output:
    json.dump(report,output,indent=2)
