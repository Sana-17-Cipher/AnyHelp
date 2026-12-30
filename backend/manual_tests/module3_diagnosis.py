"""Local regression covering the actual adapter subprocess and persisted report."""
import asyncio
import json
import sys
import tempfile
import subprocess
import time
from pathlib import Path
from unittest.mock import AsyncMock,patch
from uuid import uuid4

root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/"laptop-agent"))
from sessions import Sessions
import report_advice as a

async def run():
    assert not a.candidate("FAILED example.py::t - password=very_private_value")
    assert not a.candidate("FAILED example.py::t - ConnectionError: failed to open socket")
    assert not a.candidate("INFO module loaded")
    with patch.object(a,"predict",side_effect=AssertionError):
        trace = "E       assert 5 == 6\ntest_calc.py:5: AssertionError\nFAILED test_calc.py::test_add - assert 5 == 6"
        assert a.candidate(trace) == ("AssertionError", "")
        assert "Observed AssertionError" in await a.recommendation(a.candidate(trace))
        assert not a.candidate("test_calc.py:5: AssertionError unrelated text")
        assert "ValueError" in await a.recommendation(a.candidate("ValueError: cannot reshape array of size 42"))
    assert not a.summary(["Test output: 1 passed","Test output: 1 failed"])
    assert not a.summary(["Test output: 1 skipped"])
    assert "failing" in a.summary(["Test output: 2 passed, 1 error"])
    matches=0
    for line in (root/"ml/local/fresh-test.jsonl").read_text().splitlines():
        counts=json.loads(line)["counts"]
        report=a.summary(["Test output: "+", ".join(f"{n} {k}" for k,n in counts.items())])
        matches+=bool(report) and (("failing" in report)==bool(counts.get("failed")))
    print("Count-rule regression",matches,"/ 14")
    assert matches==14
    with tempfile.TemporaryDirectory() as d:
        manager=Sessions(Path(d),str(uuid4()),{})
        manager.handle=AsyncMock()
        manager.send=AsyncMock()
        entry={"role":"status","status":"failed","text":"failed"}
        item={"id":"demo","history":[entry]}
        manager.items["demo"]=item
        manager.observations["errors"]=[]
        for label,source in [("TypeError","1 + 'a'"),("AssertionError","assert False"),
                             ("ValueError","int('x')"),("AttributeError","None.missing")]:
            result=subprocess.run([sys.executable,"-I","-c",source],capture_output=True,text=True,timeout=10)
            assert result.returncode
            await manager.observe(item,"errors",result.stderr)
            assert f"Observed {label}." in manager.observations["errors"]
        print("Four real Python failure events passed")
        manager.observations["t"]=[]
        await manager.observe(item,"t","FAILED example.py::test_case - 'Widget' object has no attribute 'field'")
        sample=manager.failure_samples["t"]
        assert sample[0] is None and "Widget" not in sample[1]
        start=time.perf_counter()
        await manager.add_advice(item,entry,sample)
        print("Local inference including startup",round(time.perf_counter()-start,2),"seconds")
        assert "Possible AttributeError" in entry["report_advice"],entry
        assert "Widget" not in manager.path.read_text()
        manager.handle.assert_awaited_once()
        with patch.object(a,"predict",return_value="untrusted"):
            assert not await a.recommendation(sample)
        print("Masking, diagnosis, persisted report and session refresh passed")
        manager.handle = Sessions.handle.__get__(manager)
        await manager.handle(dict(type="diagnosis.request",request_id="local",log="FAILED example.py::test_case - 'Widget' object has no attribute 'field'"))
        await manager.local_check
        result=manager.send.await_args.args[0]
        assert result["request_id"]=="local" and "LoRA predicted" in result["text"] and "Widget" not in result["text"]
        print(result["text"])
        with patch.object(a,"predict",side_effect=AssertionError):
            assert "redacted" in await a.inspect_log("FAILED example.py::test_case - password=private")
            assert "no model needed" in await a.inspect_log("test_calc.py:5: AssertionError")

asyncio.run(run())
