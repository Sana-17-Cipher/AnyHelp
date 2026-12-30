import test from "node:test";
import assert from "node:assert/strict";
import { planPosition } from "../src/lib/planPosition.ts";

const messages = ["first", "last", "last", "followup"].map(task_id => ({ task_id }));
const plan = { status: "completed", steps: messages.slice(0, 2) };

test("finished plan stays after its final event and before the follow-up", () => {
  assert.equal(planPosition(messages, plan), 2);
});
test("active plans stay beside approvals", () => {
  for (const status of ["running", "ready"])
    assert.equal(planPosition(messages, { ...plan, status }), "live");
});
test("expired events never attach to unrelated messages", () => {
  assert.equal(planPosition([{}, messages[3]], plan), "before");
});
