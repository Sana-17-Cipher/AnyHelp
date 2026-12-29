import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"laptop-agent"))
from isolated_node import run
py={"calc.py":"x=3","test_calc.py":"import calc\nprint(calc.x)\ndef test_x(): assert calc.x==3"}
js={"package.json":'{"scripts":{"test":"node test.js"}}',"test.js":"console.log(require('./calc'))","calc.js":"module.exports=42"}
for files,command,expected in [(py,"pytest","1 passed"),(py,"python test_calc.py","3"),(js,"npm test","42"),(js,"node test.js","42")]:
    result=run(files,command)
    print(command,result,flush=True)
    assert result.startswith("Exit 0") and expected in result
