"""LoRA adaptation for a constrained next-step sentence in execution reports."""
import json
import random
from fetch_model import ROOT, MODEL, REV, BASE

FAIL = "Review the failing tests before retrying."
PASS = "Check remaining requirements before closing the task."


def sentence(row):
    return FAIL if row["counts"].get("failed") else PASS


def instruction(row):
    summary = ", ".join(f"{n} {k}" for k,n in sorted(row["counts"].items()))
    return f"Test output: {summary}. Recommend one next step.\nNext step:"


def split():
    rows = list(map(json.loads,(ROOT/"reports.jsonl").read_text().splitlines()))
    groups = sorted({r["issue"].rsplit("-",1)[0] for r in rows})
    random.Random(42).shuffle(groups)
    for name, projects in (("test",groups[:11]),("validation",groups[11:22]),("train",groups[22:])):
        subset = [r for r in rows if r["issue"].rsplit("-",1)[0] in projects]
        path = ROOT / (name+".jsonl")
        body = "".join(json.dumps(r)+"\n" for r in subset)
        if path.exists() and path.read_text()!=body:
            raise ValueError("Existing partition differs")
        path.write_text(body)
        print(name,len(subset),sum(sentence(r)==PASS for r in subset),flush=True)


if __name__ == "__main__":
    split()
