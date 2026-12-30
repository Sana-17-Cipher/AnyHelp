import unittest
from module2_sessions import sessions
from orchestration import checks


class Checks(unittest.TestCase):
    def setUp(self):
        self.snapshot = ({"calc.py": b"version"}, False)
        self.run = dict(state="completed", task_id="run", ran_pytest=True)
        self.node = dict(text="Verify that exactly five tests pass with no failures or errors.")
        self.flow = dict(steps=[self.run, self.node], write_limit=["calc.py"])
        self.flow["outside_baseline"] = checks.outside_scope(self.flow, ({}, False))
        self.row = dict(role="status", task_id="run", exit_code=0,
                        text="pytest - Exit 0\n..... [100%]\n5 passed in 0.01s\n")

    def verify(self, **changes):
        checks.record_pytest(self.run, [dict(self.row, **changes)], self.snapshot)
        return checks.check(self.flow, self.node, self.snapshot)

    def test_count(self):
        self.assertIn("5 passed", self.verify()[0])
        self.node["text"] = "Verify exactly 6 tests pass"
        self.assertTrue(self.verify()[1])

    def test_bad_evidence(self):
        for changes in (dict(role="assistant"), dict(task_id="other"), dict(exit_code=1),
                        dict(text="pytest - Exit 0\n5 passed, 1 skipped in 1s")):
            self.assertTrue(self.verify(**changes)[1])

    def test_stale(self):
        self.verify()
        for snapshot in [({"calc.py": b"changed"}, False), (self.snapshot[0], True)]:
            self.assertTrue(checks.check(self.flow, self.node, snapshot)[1])

    def test_combined(self):
        self.node["text"] += " Verify no other files changed."
        self.assertIn("other scanned files unchanged", self.verify()[0])
        self.snapshot[0]["other.py"] = b"new"
        self.assertTrue(self.verify()[1])

    def test_missing_baseline(self):
        self.node["text"] = "Verify no other files changed."
        del self.flow["outside_baseline"]
        self.assertTrue(self.verify()[1])


if __name__ == "__main__":
    unittest.main()
