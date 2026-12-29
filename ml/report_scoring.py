import torch
from report_model import FAIL, PASS, sentence, instruction

def batch(tok, pairs):
    sequences, targets = [], []
    for row, answer in pairs:
        prompt = tok.encode(instruction(row),add_special_tokens=False)
        completion = tok.encode(" "+answer,add_special_tokens=False)+[tok.eos_token_id]
        sequences.append(prompt+completion)
        targets.append([-100]*len(prompt)+completion)
    width = max(map(len,sequences))
    def pad(rows, token):
        return torch.tensor([r+[token]*(width-len(r)) for r in rows])
    return pad(sequences,tok.eos_token_id), pad(targets,-100)


@torch.no_grad()
def evaluate(model, tok, rows):
    model.eval()
    results = []
    for i in range(0,len(rows),4):
        chunk = rows[i:i+4]
        ids, labels = batch(tok, [(r,s) for r in chunk for s in (FAIL,PASS)])
        logits = model(ids).logits[:,:-1]
        y = labels[:,1:]
        losses = torch.nn.functional.cross_entropy(logits.transpose(1,2),y,reduction="none")
        scores = (losses.sum(1)/(y!=-100).sum(1)).reshape(-1,2)
        for r, choice in zip(chunk,scores.argmin(1).tolist()):
            results.append(dict(index=r["index"],expected=sentence(r),predicted=(FAIL,PASS)[choice]))
    return results


