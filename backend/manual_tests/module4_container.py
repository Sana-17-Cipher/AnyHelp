"""Live Docker boundary test, no provider connection."""
import os, sys, tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"laptop-agent"))
from isolated_node import run
with tempfile.TemporaryDirectory() as root:
    marker=Path(root)/"outside.txt"
    marker.write_text("unchanged")
    os.environ["ANYHELP_TEST_SECRET"]="private-canary"
    source=r"""
const fs=require('fs'), assert=require('node:assert');
assert.strictEqual(process.env.ANYHELP_TEST_SECRET, undefined);
assert(!fs.existsSync('/var/run/docker.sock'));
assert(!fs.existsSync('/work/.env'));
assert(!fs.existsSync('/mnt/c/Users'));
assert.throws(()=>fs.writeFileSync('../outside.txt','changed'));
assert.throws(()=>fs.readFileSync('/outside.txt'));
assert.deepStrictEqual(Object.keys(require('node:os').networkInterfaces()),['lo']);
assert.notStrictEqual(process.getuid(),0);
console.log('BOUNDARY_OK');
"""
    result=run({"test.js":source},"node --test")
    print(result)
    assert result.startswith("Exit 0") and "BOUNDARY_OK" in result
    assert marker.read_text()=="unchanged"
    assert run({"x.js":"const ="},"node --check").startswith("Exit 1")
    assert run({"x.js":"throw Error('failed')"},"node --test").startswith("Exit 1")
