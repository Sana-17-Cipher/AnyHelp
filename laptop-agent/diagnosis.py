import re

def extract(log):
    for line in log[:64000].splitlines():
        match=re.match(r"^\s*(?:E\s+|(?:FAILED|ERROR) .+? - )?(AssertionError|TypeError|AttributeError|ValueError|ImportError|ModuleNotFoundError|KeyError|IndexError|FileNotFoundError):\s+(.+)",line)
        if not match: continue
        label,text=match.groups()
        if len(text)>500 or re.search(r"@|://|password|token|secret|api.key|bearer|[a-zA-Z0-9_-]{32}|\w+Error\b",text,re.I): continue
        text=re.sub(r"(['\"])[^'\"]*\1","<value>",text)
        text=re.sub(r"(?:[/\\][^\s]+|0x[\da-f]+|\d+)","#",text)[:180]
        if len(re.findall(r"[a-zA-Z]{2,}",text))>=3:
            yield label,text

LABELS = ("TypeError","ValueError","AttributeError","AssertionError")
