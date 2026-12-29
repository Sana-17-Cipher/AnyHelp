"""Exercise the local AnyHelp session through real Codex, with simulated transport."""
import ast, asyncio, json, sys, tempfile, subprocess
from pathlib import Path
from uuid import uuid4
from unittest.mock import AsyncMock
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/"laptop-agent"))
from sessions import Sessions

cases=[
 ("TypeError","Add the integer 1 to a decimal integer string","x + 1","int(x) + 1",["4","-2","0"],[5,-1,1]),
 ("ValueError","Parse a hexadecimal string as an integer","int(x)","int(x, 16)",["ff","10","0"],[255,16,0]),
 ("AttributeError","Convert a string to uppercase","x.uppercase()","x.upper()",["hi","Ab",""],["HI","AB",""]),
 ("AssertionError","Double an integer","x + 1","x * 2",[3,-2,0],[6,-4,0])]
def program(expr,x,y):
    return f"x = {x!r}\nassert {expr} == {y!r}, 'unexpected result for input'\n"

async def main():
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)/"demo"
        folder.mkdir()
        for i,(label,goal,bad,good,xs,ys) in enumerate(cases):
            (folder/f"case{i}.py").write_text(program(bad,xs[0],ys[0]))
        (folder/"check.py").write_text(
            "import subprocess,sys\nfor i in range(4):\n"
            "    print(open(f'case{i}.py').read(),flush=True)\n"
            "    subprocess.run([sys.executable, f'case{i}.py'])\n")
        manager=Sessions(Path(tmp),str(uuid4()),{"demo":str(folder)})
        manager.send=AsyncMock()
        manager.snapshot=AsyncMock()
        prompt=("Run only python check.py once. It prints all four sources and failures. "
                "These are intentional failing examples. Read only, do not edit. Return only a JSON array "
                "of four strings containing corrected Python expressions using x, in order. "
                "Use simple builtins, no imports. Goals in order: "+json.dumps([c[1] for c in cases]))
        await manager.handle(dict(type="task.start",task_id="check",project="demo",provider="codex",review=True,prompt=prompt))
        sid,=manager.items
        item=manager.items[sid]
        assert item["status"]=="waiting for approval"
        await manager.handle(dict(type="task.review",session_id=sid,task_id="check",approve=True))
        await asyncio.wait_for(manager.active[sid],180)
        report=item["history"][-1]
        print(report.get("status"),report.get("diagnostics"),report.get("report_advice"))
        assert report["status"]=="completed"
        answer=next(r["text"] for r in reversed(item["history"]) if r["role"]=="assistant")
        repairs=json.loads(answer[answer.index("["):answer.rindex("]")+1])
        assert len(repairs)==4
        results=[]
        for i,(label,goal,bad,good,xs,ys) in enumerate(cases):
            def run(code):
                return subprocess.run([sys.executable,"-I","-c",code],cwd=folder,capture_output=True,timeout=5)
            original=run(program(bad,xs[0],ys[0]))
            assert original.returncode and label.encode() in original.stderr
            # Only execute expressions whose AST exactly matches a reviewed fix.
            allowed=[good]+{0:["1 + int(x)"],1:["int(x, base=16)"],3:["2*x","x+x"]}.get(i,[])
            match=any(ast.dump(ast.parse(repairs[i],mode="eval"))==ast.dump(ast.parse(s,mode="eval")) for s in allowed)
            passed=sum(run(program(repairs[i],x,y)).returncode==0 for x,y in zip(xs,ys)) if match else None
            results.append(dict(label=label,expression=repairs[i] if match else None,passed=passed,tests=len(xs)))
        print(results)
        (root/"ml/local/repair-check.json").write_text(json.dumps(dict(cases=results,diagnostics=report.get("diagnostics"),advice=report.get("report_advice")),indent=2))
        assert all(r["passed"]==3 for r in results)
        assert all(f"Observed {r[0]}." in report["diagnostics"] for r in cases)
        assert report.get("report_advice") and report["observed"]["files"]==[]

if __name__=="__main__":
    asyncio.run(main())
