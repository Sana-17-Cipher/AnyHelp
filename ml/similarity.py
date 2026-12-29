"""Character fragments preserve partial words in truncated pytest summaries."""
from collections import Counter
from math import log,sqrt
import re,json
from fetch_model import ROOT

def grams(text):
    text=" "+re.sub(r"[^a-z]+"," ",text.lower()).strip()+" "
    return {text[i:i+n] for n in (3,4,5) for i in range(len(text)-n+1)}

class Index:
    def __init__(self):
        rows=list(map(json.loads,(ROOT/"diag-train.jsonl").read_text().splitlines()))
        self.examples=[(grams(r["text"]),r["label"]) for r in rows]
        counts=Counter(x for features,_ in self.examples for x in features)
        self.weights={x:log(1+len(rows)/n) for x,n in counts.items()}
    def scores(self,text,labels):
        q=grams(text)
        def size(f):
            return sum(self.weights.get(x,0) for x in f)
        denom=size(q)
        scores=[0.]*len(labels)
        for f,label in self.examples:
            sim=size(f&q)/sqrt(max(1,size(f)*denom))
            i=labels.index(label)
            scores[i]=max(scores[i],sim)
        return scores
