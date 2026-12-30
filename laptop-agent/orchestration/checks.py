"""Local checks for approved, standalone workflow verification steps."""
import hashlib
import re

from . import snapshot_key


def outside_scope(flow, snapshot):
    allowed = flow.get("write_limit")
    if not snapshot or snapshot[1] or not allowed:
        return None
    rows = sorted((path, digest) for path, digest in snapshot[0].items()
                  if path.lower() not in allowed)
    return hashlib.sha256(repr(rows).encode()).hexdigest()


def record_pytest(node, history, snapshot):
    # Use the broker status only. Provider replies and diagnostic hints are untrusted.
    rows = [m for m in history if m.get("task_id") == node["task_id"]
            and m.get("role") == "status" and "exit_code" in m
            and m.get("text", "").startswith("pytest - Exit ")]
    key = snapshot_key(snapshot)
    if not rows or not key or rows[-1]["exit_code"] != 0:
        return
    output = rows[-1]["text"].strip().splitlines()
    result = re.fullmatch(r"(\d+) passed(?:, \d+ warnings?)? in [\d.]+s.*", output[-1])
    if output[0] == "pytest - Exit 0" and result and int(result[1]):
        node.update(tested_snapshot=key, passed=int(result[1]),
                    proof=f"pytest: {result[1]} passed (exit 0)")


def check(flow, node, snapshot):
    """Return (proof, error) for local checks, or None for provider work."""
    text = node["text"].lower()
    if not re.match(r"^(verify|confirm|check|ensure)\b", text):
        return None
    if re.search(r"\b(?:npm|jest|vitest|rerun|execute|run)\b", text):
        return None
    scope_proof = None
    if re.search(r"\b(?:no other|only)\b.*\b(?:files|created|modified|changed)\b", text):
        baseline = flow.get("outside_baseline")
        if not baseline or baseline != outside_scope(flow, snapshot):
            return None, "Cannot confirm unchanged files outside the write scope. Review the project diff."
        if "only" in text:
            named = set(re.findall(r"\b[\w-]+\.[a-z0-9]+\b", text))
            if named and (named != set(flow["write_limit"]) or
                          not named.issubset({p.lower() for p in snapshot[0]})):
                return None, "Expected project files do not match the approved scope."
        scope_proof = "Compared start and end hashes: other scanned files unchanged"
    if not (re.search(r"\b(?:tests?|pytest)\b", text) and re.search(r"\bpass(?:ed|es|ing)?\b", text)):
        return (scope_proof, None) if scope_proof else None
    previous = next((step for step in reversed(flow["steps"][:flow["steps"].index(node)])
                     if step.get("tested_snapshot") or step.get("ran_pytest")), None)
    if not previous or previous["state"] != "completed" or not previous.get("passed") or (
            previous.get("tested_snapshot") != snapshot_key(snapshot)):
        return None, "No matching passing pytest result for these files. Run pytest again."
    words = "zero one two three four five six seven eight nine ten".split()
    count = re.search(r"\b(\d+|" + "|".join(words) + r")\s+(?:\w+ )?tests?\b", text)
    passed = previous["passed"]
    if count:
        expected = int(count[1]) if count[1].isdigit() else words.index(count[1])
        if expected != passed:
            return None, f"Expected {expected} tests but pytest recorded {passed} passed."
    proof = f"Verified pytest: {passed} passed (exit 0), scanned files unchanged"
    return (proof + ". " + scope_proof if scope_proof else proof), None
