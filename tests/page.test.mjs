// What the page works out, without a browser: node --test tests/page.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import * as V from "../lid_homelab/page_files/view.js";

const walk = (name, state = "posted", waits_on = []) => ({ name, state, sha256: name.repeat(3), card: { waits_on }, events: [] });
const epic = (name, over, waiting, at) => ({ name, over, waiting, walks: [], events: at ? [{ at }] : [] });

// @spec WORK-PAGE-030
test("epics that wait for the owner come first, the latest at the top", () => {
  const g = V.groups([epic("a", null, [1], "2026-01-01T00:00:00Z"), epic("b", null, [1], "2026-02-01T00:00:00Z"), epic("c", null, []), epic("d", "closed", []), epic("e", "trashed", []), epic("f", null, [1])]);
  assert.deepEqual(Object.fromEntries(Object.entries(g).map(([k, v]) => [k, v.map(e => e.name)])), { yours: ["b", "a", "f"], working: ["c"], closed: ["d"], trashed: ["e"] });
});

test("walks stand in the order they run", () => {
  assert.deepEqual(V.inOrder([walk("c", "posted", ["b"]), walk("b", "posted", ["a"]), walk("a"), walk("d")]).map(w => w.name), ["a", "b", "c", "d"]);
});

// @spec WORK-PAGE-024
test("a card that was not read blocks the approval, and so does another card by its name", () => {
  const e = epic("photos", null, []), one = walk("one"), two = walk("two"), read = new Set([V.cardKey(e, one)]);
  assert.equal(V.approveProblem(e, [one], read), "");
  assert.match(V.approveProblem(e, [one, two], read), /two/);
  assert.match(V.approveProblem(e, [], read), /at least one/);
  assert.match(V.approveProblem(e, [{ ...one, sha256: "other" }], read), /one/);
});

test("what can be done in each state", () => {
  const can = f => ["posted", "approved", "running", "waiting", "checking", "held", "merged", "failed", "stopped"].filter(s => f(walk("a", s)));
  assert.deepEqual(can(V.canApprove), ["posted", "failed", "stopped"]);
  assert.deepEqual(can(V.canStop), ["approved", "running", "waiting", "checking", "held"]);
  assert.deepEqual(can(V.hasSession), ["running", "waiting", "checking"]);
});

const driven = (w, mode) => ({ ...w, events: [{ kind: "approved", mode }] });

// @spec WORK-PAGE-043, WORK-PAGE-045
test("walks in steps, and what each waits on", () => {
  const all = [walk("d", "posted", ["b", "c"]), walk("a"), walk("b", "posted", ["a"]), walk("c", "posted", ["a"]), walk("e")];
  assert.deepEqual(V.steps(all).map(s => s.map(w => w.name)), [["a", "e"], ["b", "c"], ["d"]]);
  const { boxes, arrows } = V.graph(all);
  assert.deepEqual(boxes.map(b => [b.walk.name, b.column, b.row]), [["a", 0, 0], ["e", 0, 1], ["b", 1, 0], ["c", 1, 1], ["d", 2, 0]]);
  assert.deepEqual(arrows.map(a => `${a.from}>${a.to}`).sort(), ["a>b", "a>c", "b>d", "c>d"]);
  assert.deepEqual(V.steps([walk("x", "posted", ["y"]), walk("y", "posted", ["x"])]).flat().length, 2);  // no record has this, and it is no reason to hang
});

// @spec WORK-PAGE-043, WORK-PAGE-046
test("every state has a colour and words", () => {
  for (const state of ["posted", "approved", "running", "waiting", "checking", "held", "merged", "failed", "stopped"]) {
    const { fill, words } = V.look(walk("a", state));
    assert.ok(fill && words, state);
  }
  for (const machine of Object.keys(V.MACHINE)) assert.equal(V.look({ ...walk("a", "merged"), machine }).words, V.MACHINE[machine][0]);
  assert.equal(V.look(driven(walk("a", "running"), "manual")).his, true);
  assert.equal(V.look(driven(walk("a", "running"), "auto")).his, false);
  assert.equal(V.look(walk("a")).his, false);
  assert.equal(V.counts([walk("a", "merged"), walk("b"), walk("c", "merged")]), "needs your approval: 1 · done: 2");
});

// @spec WORK-PAGE-044
test("what comes next", () => {
  const e = epic("photos", null, []), next = (w, on = e) => V.next(on, w);
  for (const [w, says, calm] of [[walk("a"), /approve/, false], [walk("a", "waiting"), /answer/, false], [walk("a", "held"), /accept it or ask/, false], [walk("a", "failed"), /Approve it again/, false],
    [driven(walk("a", "running"), "manual"), /you guide this one/, false], [driven(walk("a", "running"), "auto"), /Nothing to do/, true], [{ ...driven(walk("a", "running"), "auto"), quiet: true }, /look at its session/, false],
    [walk("a", "checking"), /Nothing to do/, true], [{ ...walk("a", "approved"), kept: "it waits" }, /Not started yet: it waits/, true], [walk("a", "approved"), /starts by itself/, true],
    [walk("a", "merged"), /Nothing to do/, true], [{ ...walk("a", "merged"), machine: "to-apply" }, /apply/, false], [{ ...walk("a", "merged"), machine: "applied" }, /Nothing to do/, true],
    [{ ...walk("a", "merged"), machine: "broken" }, /by hand/, false], [{ ...walk("a", "merged"), machine: "rolled-back" }, /was undone/, false]]) {
    const got = next(w);
    assert.match(got.words, says);
    assert.equal(got.calm, calm, got.words);
  }
  assert.equal(next({ ...walk("a", "approved"), kept: "no repo" }, epic("photos", null, [{ walk: "a", label: "cannot start" }])).calm, false);
  for (const over of ["closed", "trashed"]) assert.equal(next(walk("a"), epic("photos", over, [])).calm, true);
});

test("events in words", () => {
  assert.deepEqual(V.told({ kind: "asked", by: "agent", question: "Which?" }, "Alex"), ["The agent asked", "Which?"]);
  assert.deepEqual(V.told({ kind: "approved", by: "owner", mode: "manual", verdict: "manual" }, "Alex"), ["Alex approved: you guide it", ""]);
  assert.deepEqual(V.told({ kind: "held", by: "desk", reasons: ["a", "b"] }, "Alex"), ["lid-homelab kept the work for your review", "a\nb"]);
});

test("times", () => {
  const now = Date.parse("2026-01-02T00:00:00Z");
  for (const [at, want] of [["2026-01-01T23:59:30Z", "just now"], ["2026-01-01T23:59:00Z", "1 minute ago"], ["2026-01-01T21:00:00Z", "3 hours ago"], ["2025-12-31T00:00:00Z", "2 days ago"], ["2026-01-03T00:00:00Z", "just now"]]) assert.equal(V.ago(at, now), want);
});

test("changes, file by file; a line of a file that looks like a heading stays a line", () => {
  const text = "diff --git a/x b/x\nindex 1..2 100644\n--- a/x\n+++ b/x\n@@ -1,3 +1,3 @@\n-old\n--- a/fake\n+++ b/fake\n+new\n same\n\\ No newline at end of file\ndiff --git a/y b/y\ndeleted file mode 100644\n--- a/y\n+++ /dev/null\n@@ -1 +0,0 @@\n-gone\n";
  const got = V.files(text);
  assert.deepEqual(got.map(f => [f.name, f.add, f.del]), [["x", 2, 2], ["y", 0, 1]]);
  assert.deepEqual(got[0].lines.filter(([k]) => k === "del").map(([, l]) => l), ["-old", "--- a/fake"]);
  assert.deepEqual(V.files(""), []);
});

test("addresses", () => {
  assert.deepEqual(V.place(V.address("photos", "one")), { epic: "photos", walk: "one" });
  for (const none of ["", "#", "#/%"]) assert.deepEqual(V.place(none), { epic: null, walk: null });
});

// @spec WORK-PAGE-025
test("held work can be accepted once all of it was shown, or looked at elsewhere", () => {
  assert.match(V.acceptProblem(null, false), /not been shown/);
  assert.match(V.acceptProblem({ cut: true }, false), /rest/);
  assert.match(V.acceptProblem({ cut: false }, false, true), /again/);
  assert.deepEqual([V.acceptProblem({ cut: true }, true), V.acceptProblem({ cut: false }, false)], ["", ""]);
});

test("text in pieces is the text", () => {
  for (const text of ["a", "a\n\nb\n", "x".repeat(1000) + "\n" + "é👍".repeat(200), "\n\n"]) {
    assert.equal(V.pieces(text).join(""), text);
    assert.ok(V.pieces(text).every(p => [...p].length <= 161));
  }
});

// @spec WORK-PAGE-039
test("the same change of a branch that moved is no news, another one is", () => {
  const one = { files: ["a"], count: 1, text: "+x", reasons: ["r"], cut: false, tip: "1", tree: "2" };
  assert.equal(V.effect(one), V.effect({ ...one, tip: "3", tree: "4" }));
  for (const other of [{ files: ["b"] }, { count: 2 }, { text: "+y" }, { reasons: [] }]) assert.notEqual(V.effect(one), V.effect({ ...one, ...other }));
  assert.notEqual(V.effect({ ...one, cut: true }), V.effect({ ...one, cut: true, tree: "4" }));
});

// @spec APPLY-011, APPLY-028, APPLY-048
test("what stands in the way of applying and undoing is said", () => {
  const shown = { problem: null, later: null, above: null, package: "p" }, read = new Set(["p"]);
  assert.equal(V.applyProblem(shown, read), "");
  assert.match(V.applyProblem(shown, new Set()), /Read all/);
  assert.match(V.applyProblem({ ...shown, later: "a/b" }, read), /a\/b came later/);
  assert.equal(V.applyProblem({ ...shown, problem: "sudo lid-homelab trust" }, read), "sudo lid-homelab trust");
  assert.equal(V.undoProblem(shown), "");
  assert.match(V.undoProblem({ ...shown, above: "a/b" }), /a\/b was applied later/);
  assert.equal(V.undoProblem({ ...shown, problem: "sudo lid-homelab trust" }), "sudo lid-homelab trust");
});

// @spec WORK-PAGE-040
test("what a verdict proposes and says", () => {
  const at = (card, waits = null) => ({ risk: { card, change: null, waits } }), low = { verdict: "auto", reasons: ["a"] }, high = { verdict: "manual", reasons: ["a", "b"] };
  assert.deepEqual([at(null), at(low), at(high)].map(V.proposed), ["manual", "auto", "manual"]);
  assert.deepEqual([at(null), at(low), at(high)].map(V.verdict), ["none", "auto", "manual"]);
  assert.deepEqual(V.risk(at(low), "card"), ["Risk check: low", "a"]);
  assert.deepEqual(V.risk(at(high), "card"), ["Risk check: we suggest you guide this one", "a\nb"]);
  assert.match(V.risk(at(null, ""), "card")[0], /under way/);
  assert.deepEqual(V.risk(at(null, "no login"), "card"), ["Risk check: could not be done yet, so treat it as risky", "no login"]);
  const said = (mode, verdict) => V.told({ kind: "approved", by: "owner", mode, verdict }, "Alex")[0];
  assert.equal(said("auto", "auto"), "Alex approved: agent works alone");
  assert.equal(said("auto", "manual"), "Alex approved: agent works alone, against the advice of the risk check");
  assert.equal(said("manual", "none"), "Alex approved: you guide it, before the risk check was done");
  assert.deepEqual(V.told({ kind: "judged", by: "desk", about: "card", verdict: "auto", reasons: ["a"] }, "Alex"), ["Risk check read the plan: low risk", "a"]);
});

// @spec WORK-PAGE-053
test("a choice against the risk check is said", () => {
  const at = verdict => ({ risk: { card: verdict && { verdict, reasons: [] }, waits: "" } });
  assert.match(V.against(at("manual"), "auto"), /advises against/);
  assert.match(V.against(at(null), "auto"), /not been done/);
  for (const [verdict, mode] of [["auto", "auto"], ["manual", "manual"], [null, "manual"], ["auto", "manual"]]) assert.equal(V.against(at(verdict), mode), "");
});

// @spec WORK-PAGE-050
test("explanations are short, and each is used", () => {
  const app = readFileSync(new URL("../lid_homelab/page_files/app.js", import.meta.url), "utf8");
  for (const [name, [asks, says]] of Object.entries(V.TIPS)) {
    assert.match(asks, /\?$/, name);
    assert.ok(says.length <= 130, `${name}: ${says.length}`);
    assert.ok(app.includes(`"${name}"`), `${name} is not used`);
  }
});

// @spec WORK-PAGE-046
test("one word for one state", () => {
  assert.equal(V.LABELS.approve, V.STATES.posted[0]);
  assert.equal(V.LABELS.look, V.STATES.held[0]);
  for (const state of ["to-apply", "rolled-back", "broken"]) assert.equal(V.LABELS[state], V.MACHINE[state][0]);
});
