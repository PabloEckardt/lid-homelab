// What the page works out, without a browser: node --test tests/page.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import * as V from "../lid_homelab/page_files/view.js";

const walk = (name, state = "posted", waits_on = []) => ({ name, state, sha256: name.repeat(3), card: { waits_on }, events: [] });
const whole = more => ({ name: "one", waits_on: [], change: "Add a timer.", why: "It is forgotten.", validate: "It runs.", scope: ["services/**"], merge_into: "main", repo: "lab", machine: "main", checks: [], try: null, unclear: "ask", questions: [], ...more });
const epic = (name, over, waiting, at) => ({ name, over, waiting, revision: 1, back: [], walks: [], events: at ? [{ at }] : [] });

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
  assert.match(V.approveProblem(e, [one], read), /what you asked for/);
  read.add(V.epicKey({ ...e, revision: 2 }));
  assert.match(V.approveProblem(e, [one], read), /what you asked for/);
  read.add(V.epicKey(e));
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
  // One that asks for another card has a session where it was running, and the epic can be closed where it had failed
  for (const [before, live] of [["running", true], ["failed", false]]) {
    const w = { ...walk("a", "amending"), before };
    assert.deepEqual([V.hasSession(w), V.isBusy({ walks: [w] })], [live, live]);
  }
  assert.ok(V.isBusy({ walks: [walk("a", "held")] }));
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
    const { fill, words } = V.look(walk("a", state), epic("photos"));
    assert.ok(fill && words, state);
  }
  for (const machine of Object.keys(V.MACHINE)) assert.equal(V.look({ ...walk("a", "merged"), machine }, epic("photos")).words, V.MACHINE[machine][0]);
  assert.equal(V.look(driven(walk("a", "running"), "manual"), epic("photos")).his, true);
  assert.equal(V.look(driven(walk("a", "running"), "auto"), epic("photos")).his, false);
  assert.equal(V.look(walk("a"), epic("photos")).his, false);
  const some = { ...epic("photos"), walks: [walk("a", "merged"), walk("b"), walk("c", "merged")] };
  assert.equal(V.counts(some), "needs your approval: 1 · done: 2");
  assert.equal(V.counts({ ...some, back: ["b"] }), "sent back: 1 · done: 2");
});

// @spec WORK-PAGE-062
test("an open question blocks the approval", () => {
  const e = epic("photos", null, []), asks = answer => ({ ask: "Which disk?", choices: [], answer });
  const one = { ...walk("one"), card: whole({ questions: [asks(null)] }) }, two = { ...walk("two"), card: whole({ name: "two", questions: [asks("The second.")] }) }, read = new Set([V.epicKey(e), ...[one, two].map(w => V.cardKey(e, w))]);
  assert.equal(V.approveProblem(e, [two], read), "");
  assert.match(V.approveProblem(e, [one, two], read), /questions.*: one$/);
});

test("a card says all that is signed with it, and nothing that says nothing", () => {
  const says = more => Object.fromEntries(V.parts(whole(more)).map(p => [p.key, p.text]));
  assert.deepEqual(Object.keys(says()), ["change", "why", "validate", "scope", "merge_into", "unclear"]);
  const all = says({ waits_on: ["b", "c"], repo: "shop", machine: "attic", unclear: "narrow", try: { run: "backup --dry", on: "a copy" }, checks: [{ run: "tests/run", now: "passes" }, { run: "test -e x", now: "fails" }],
    questions: [{ ask: "Which disk?", choices: ["sda", "sdb"], answer: null }, { ask: "When?", choices: [], answer: "At night." }] });
  assert.equal(all.checks, "tests/run\n  passes now, and has to go on passing\ntest -e x\n  fails now, and has to pass");
  assert.equal(all.try, "backup --dry\n  on: a copy");
  assert.equal(all.questions, "Which disk?\n  \u2013 sda\n  \u2013 sdb\n  Not answered yet.\nWhen?\n  Your answer: At night.");
  assert.deepEqual([all.waits_on, all.repo, all.machine], ["b, c", "shop", "attic"]);
  assert.notEqual(all.unclear, says().unclear);
  // Whatever differs between two cards is told apart by some part of them
  for (const [key, value] of Object.entries({ change: "x", why: "x", validate: "x", scope: ["x"], merge_into: "x", waits_on: ["x"], repo: "x", machine: "x", unclear: "narrow", try: { run: "x", on: "y" }, checks: [{ run: "x", now: "fails" }], questions: [{ ask: "x", choices: [], answer: null }] }))
    assert.deepEqual(V.differs(whole(), whole({ [key]: value })).map(d => d.key), [key]);
  // @spec WORK-PAGE-076
  const asks = choices => whole({ questions: [{ ask: "Which?", choices, answer: null }] });
  assert.equal(V.differs(asks(["a, or b"]), asks(["a", "or b"])).length, 1);
});

// @spec WORK-PAGE-067, WORK-PAGE-068
test("what differs between two cards", () => {
  assert.deepEqual(V.differs(whole(), whole()), []);
  const [change, scope, repo] = V.differs(whole(), whole({ change: "Add two.", scope: ["docs/**", "services/**", "x"], repo: "shop" }));
  assert.deepEqual([change.words, change.was, change.now, change.lines], ["What will change", "Add a timer.", "Add two.", null]);
  assert.deepEqual(scope.lines, [["add", "docs/**"], ["", "services/**"], ["add", "x"]]);
  assert.deepEqual([repo.was, repo.now], ["", "shop"]);
  assert.deepEqual(V.differs(whole({ scope: ["a", "b"] }), whole({ scope: ["b", "c"] }))[0].lines, [["del", "a"], ["", "b"], ["add", "c"]]);
});

// @spec WORK-PAGE-060
test("a revision is the whole post", () => {
  const one = { ...walk("one"), card: whole(), posted: null }, old = { ...walk("old"), card: whole({ name: "old" }), posted: { name: "old" } };
  const e = { ...epic("photos", null, []), request: "r", done: "d", lands: "each", walks: [one, old] };
  const post = { name: "photos", request: "r", done: "d", lands: "each", walks: [whole(), { name: "old" }] };
  assert.deepEqual(V.revised(e), post);
  assert.deepEqual(V.revised(e, { lands: "together" }), { ...post, lands: "together" });
  assert.deepEqual(V.revised(e, { cards: { old: { why: "x" } } }).walks, [whole(), whole({ name: "old", why: "x" })]);
  assert.deepEqual(V.revised(e, { without: "one" }).walks, [{ name: "old" }]);
});

// @spec WORK-PAGE-060
test("a card is corrected in plain fields", () => {
  const card = whole({ waits_on: ["b"], checks: [{ run: "tests/run  -v", now: "passes" }], try: { run: "x", on: "y" }, questions: [{ ask: "When?", choices: [], answer: "Now." }, { ask: "Which?", choices: [], answer: null }] });
  const as = V.fieldsOf(card);
  assert.deepEqual(V.corrected(card, as), {});
  assert.deepEqual(V.corrected(card, { ...as, scope: " a/** \n\n b\n", waits_on: "", why: "x" }), { scope: ["a/**", "b"], waits_on: [], why: "x" });
  assert.deepEqual(V.corrected(card, { ...as, checks: "fails  test -e x\npasses: a: b" }), { checks: [{ run: "test -e x", now: "fails" }, { run: "a: b", now: "passes" }] });
  assert.match(V.corrected(card, { ...as, checks: "test -e x" }), /passes or fails.*test -e x/);
  assert.deepEqual(V.corrected(card, { ...as, tryRun: "", tryOn: "" }), { try: null });
  assert.deepEqual(V.corrected(card, { ...as, machine: " attic " }), { machine: "attic" });
  assert.match(V.corrected(card, { ...as, tryOn: " " }), /safe/);
  assert.deepEqual(V.corrected(card, { ...as, "answer When?": "Later." }).questions.map(q => q.answer), ["Later.", null]);
  assert.deepEqual(V.answered(card, { "Which?": "The second.", "When?": "" }).questions.map(q => q.answer), ["Now.", "The second."]);
  assert.equal(V.answered(card, { "Which?": " " }), null);
});

// @spec WORK-PAGE-071, WORK-PAGE-063
test("what is chosen beforehand for an addendum is the stricter", () => {
  const at = (mode, review, verdict, proposed) => V.stricter({ agreed: { mode, review }, risk: { card: verdict && { verdict, reasons: [] } }, review: { kind: proposed } });
  assert.deepEqual(at("auto", "standard", "auto", "light"), { mode: "auto", review: "standard" });
  assert.deepEqual(at("auto", "light", "manual", "security"), { mode: "manual", review: "security" });
  assert.deepEqual(at("manual", "precise", "auto", "standard"), { mode: "manual", review: "precise" });
  assert.deepEqual(at("auto", undefined, null, "standard"), { mode: "manual", review: "standard" });
  const w = { name: "one", sha256: "a", risk: { card: null } }, e = { asked: "q", lands: "each" }, chosen = { mode: "auto", review: "light", models: { driver: "m" } };
  assert.deepEqual(V.choice(e, w, chosen), { card: "a", asked: "q", lands: "each", mode: "auto", verdict: "none", preflight: "none", review: "light", tool: "claude-code", models: { driver: "m" }, way: "merge" });
  assert.deepEqual([V.choice(e, { ...w, proposal: { sha256: "b" } }, chosen)].map(c => [c.card, c.from]), [["b", "a"]]);
  assert.deepEqual([{ way: "branch" }, { way: "merge", skill: "our-way" }].map(way => V.choice(e, { ...w, way }, chosen)).map(c => [c.way, c.skill]), [["branch", undefined], ["merge", "our-way"]]);
});

// @spec WORK-PAGE-065
test("a box of a draft says what the owner is about to decide on", () => {
  const w = more => ({ ...walk("one"), card: whole(more), risk: { card: { verdict: "manual", reasons: ["It restarts the network.\nReally.", "b"] }, waits: null }, review: { kind: "security", path: "etc/x" } });
  assert.deepEqual(V.brief(w()), ["You guide it: It restarts the network.", "security review"]);
  assert.deepEqual(V.brief(w({ repo: "shop", machine: "attic", questions: [{ ask: "a", answer: null }, { ask: "b", answer: "x" }] })).slice(1), ["security review \u00b7 1 open question", "repo shop \u00b7 machine attic"]);
  assert.equal(V.brief({ ...w(), risk: { card: { verdict: "auto", reasons: ["r"] }, waits: null } })[0], "The agent works alone: low risk");
  assert.equal(V.brief({ ...w(), risk: { card: null, waits: "" } })[0], "Risk check: under way");
});

// @spec WORK-PAGE-081
test("a box of a draft counts its warnings", () => {
  const w = n => ({ ...walk("one"), card: whole(), risk: { card: null, waits: "" }, review: { kind: "light" }, preflight: { value: "warned", warnings: Array(n).fill("x"), hints: ["y"] } });
  assert.deepEqual([0, 1, 2].map(n => V.brief(w(n))[1]), ["light review", "light review \u00b7 1 warning", "light review \u00b7 2 warnings"]);
});

// @spec WORK-PAGE-078
test("what was found out about a draft beforehand", () => {
  const checks = [{ run: "a", now: "passes" }, { run: "b", now: "fails" }], end = (ended, said = "") => ({ ended, said });
  const w = (tried, trying, card = {}) => ({ ...walk("one"), card: whole({ checks, ...card }), preflight: { value: "clear", warnings: ["w"], hints: [], tried, trying } });
  assert.equal(V.ahead(walk("one")), null);
  const got = V.ahead(w({ at: "2026-01-01T00:00:00Z", checks: [end(0), end(1)], try: null }, null));
  assert.deepEqual([got.at, got.state, got.warnings], ["2026-01-01T00:00:00Z", "", ["w"]]);
  assert.deepEqual(got.checks.map(c => [c.run, c.words, c.off]), [["a", "passed, as the plan says", false], ["b", "failed, as the plan says", false]]);
  const off = V.ahead(w({ at: "x", checks: [end(2, "No."), end(0)], try: end(null) }, null, { try: { run: "c", on: "a copy" } }));
  assert.deepEqual(off.checks.map(c => [c.words, c.off, c.said]), [["failed, and the plan says that it passes today", true, "No."], ["passed, and the plan says that it fails today", true, ""], ["did not end in time", false, ""]]);
  const tries = n => V.ahead(w({ at: "x", checks: [end(null), end(127)], try: end(n) }, null, { try: { run: "c", on: "a copy" } })).checks;
  assert.deepEqual(tries(0).map(c => [c.words, c.off]), [["did not end in time", true], ["failed, since a command or a file in it was not found", false], ["ran", false]]);
  assert.deepEqual([tries(1), tries(127)].map(all => [all.at(-1).words, all.at(-1).off]), Array(2).fill(["failed, which it may until the work is done", false]));
  assert.match(V.ahead(w(null, "")).state, /is being tried/);
  assert.match(V.ahead(w(null, "no room")).state, /could not be tried: no room/);
  assert.equal(V.ahead(w(null, null, { checks: [] })).state, "");
  assert.equal(V.choice({ asked: "q", lands: "each" }, { ...w(null, ""), risk: { card: null } }, {}).preflight, "clear");
  assert.notEqual(V.warned([w(null, "")]), V.warned([walk("one")]));
});

// @spec WORK-PAGE-079
test("what would let the agent do it alone", () => {
  const way = got => V.way({ risk: { way: got } });
  assert.equal(way(null), null);
  assert.deepEqual(way({ way: null, text: "" }), ["What would let the agent do it alone is being looked for.", false]);
  assert.deepEqual(way({ way: "split", text: "Take out the timer." }), ["Take out the timer.", true]);
  assert.deepEqual(way({ way: "none", text: "It deletes." }), ["It stays with you: It deletes.", false]);
});

// @spec WORK-PAGE-080
test("a warning goes behind what the owner has typed, once", () => {
  const one = V.added("", walk("one"), "It is large.");
  assert.equal(one, "one: It is large.");
  assert.equal(V.added("Twice a day.\n", walk("one"), "It is large."), "Twice a day.\n\none: It is large.");
  assert.equal(V.added(one, walk("one"), "It is large."), one);
});

test("what the history says of it", () => {
  assert.deepEqual(V.told({ kind: "tried", by: "agent", checks: [{ ended: 0, said: "Fine." }, { ended: 1, said: "No film." }], try: null }, "alex"), ["The agent tried what the plan has to pass", "No film."]);
  assert.match(V.told({ kind: "advised", by: "desk", way: "add", text: "Copy it." }, "alex").join(), /looked for .*,Copy it\./);
  for (const kind of ["tried", "advised"]) assert.ok(V.isBeside({ kind }));
});

// @spec WORK-PAGE-044
test("what comes next", () => {
  const e = epic("photos", null, []), next = (w, on = e) => V.next(on, w);
  for (const [w, says, calm] of [[walk("a"), /approve/, false], [walk("a", "waiting"), /answer/, false], [walk("a", "held"), /accept it or ask/, false], [walk("a", "failed"), /Approve it again/, false],
    [driven(walk("a", "running"), "manual"), /you guide this one/, false], [driven(walk("a", "running"), "auto"), /Nothing to do/, true], [{ ...driven(walk("a", "running"), "auto"), quiet: true }, /look at its session/, false],
    [walk("a", "checking"), /Nothing to do/, true], [{ ...walk("a", "approved"), kept: "it waits" }, /Not started yet: it waits/, true], [walk("a", "approved"), /starts by itself/, true],
    [walk("a", "amending"), /asks to change its plan/, false], [walk("a", "gathered"), /waits for the epic's other walks/, true], [{ ...driven(walk("a", "running"), "auto"), lands: true }, /puts the work of all walks together/, true],
    [{ ...walk("a", "approved"), kept: null, away: true }, /Nothing has been heard/, false], [{ ...driven(walk("a", "running"), "manual"), away: true }, /Nothing has been heard/, false],
    [walk("a", "merged"), /Nothing to do/, true], [{ ...walk("a", "merged"), machine: "to-apply" }, /apply/, false], [{ ...walk("a", "merged"), machine: "applied" }, /Nothing to do/, true],
    [{ ...walk("a", "merged"), machine: "broken" }, /by hand/, false], [{ ...walk("a", "merged"), machine: "rolled-back" }, /was undone/, false]]) {
    const got = next(w, w.away ? epic("photos", null, [{ walk: "a", label: "no word", text: "Nothing has been heard from it." }]) : e);
    assert.match(got.words, says);
    assert.equal(got.calm, calm, got.words);
  }
  assert.equal(next({ ...walk("a", "approved"), kept: "no repo" }, epic("photos", null, [{ walk: "a", label: "cannot start" }])).calm, false);
  assert.match(next({ ...walk("a", "merged"), card: { repo: "shop", waits_on: [] } }).words, /in your repo shop/);
  assert.match(next(walk("a", "failed"), { ...e, sent_back: "No." }).words, /Approve it again/);  // it failed after that
  assert.deepEqual(next(walk("a"), { ...e, sent_back: "No.", back: ["a"] }), { words: "Nothing to do. You sent it back, and an agent has to change the plan. You can approve it all the same.", calm: true });
  for (const over of ["closed", "trashed"]) assert.equal(next(walk("a"), epic("photos", over, [])).calm, true);
});

test("events in words", () => {
  assert.deepEqual(V.told({ kind: "asked", by: "agent", question: "Which?" }, "Alex"), ["The agent asked", "Which?"]);
  assert.deepEqual(V.told({ kind: "approved", by: "owner", mode: "manual", verdict: "manual" }, "Alex"), ["Alex approved: you guide it", ""]);
  assert.deepEqual(V.told({ kind: "proposed", by: "agent", why: "It needs more." }, "Alex"), ["The agent asked to change its plan", "It needs more."]);
  assert.deepEqual(V.told({ kind: "revised", by: "agent", revision: 3 }, "Alex"), ["The agent changed the draft, which is now version 3", ""]);
  assert.equal(V.told({ kind: "approved", by: "owner", mode: "auto", verdict: "auto", review: "light" }, "Alex")[0], "Alex approved: agent works alone, light review");
  assert.equal(V.told({ kind: "amended", by: "owner", mode: "manual", verdict: "manual", review: "security" }, "Alex")[0], "Alex signed the change to its plan: you guide it, security review");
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
  const app = ["app.js", "view.js"].map(name => readFileSync(new URL(`../lid_homelab/page_files/${name}`, import.meta.url), "utf8")).join("");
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
  assert.equal(V.LABELS.addendum, V.STATES.amending[0]);
  for (const state of ["to-apply", "rolled-back", "broken"]) assert.equal(V.LABELS[state], V.MACHINE[state][0]);
});

// @spec WORK-WAYS-040
test("a repo's own reviews can be chosen only where it has a skill", () => {
  const [ours, plain] = [{ way: { way: "merge", skill: "our-way" } }, { way: { way: "merge" } }];
  assert.ok(V.kinds(ours).includes("own"));
  assert.deepEqual(V.kinds(plain), ["light", "standard", "precise", "security"]);
  const at = (walk, agreed, kind) => V.stricter({ ...walk, agreed: { mode: "auto", review: agreed }, risk: { card: { verdict: "auto", reasons: [] } }, review: { kind } }).review;
  assert.deepEqual([at(ours, "own", "own"), at(ours, "own", "security"), at(ours, "standard", "own"), at(plain, "own", "standard"), at(plain, "own", "light")], ["own", "security", "standard", "standard", "light"]);
});

// @spec WORK-WAYS-023
test("work that is for the owner to land", () => {
  const w = { name: "one", state: "to-land", card: { waits_on: [], merge_into: "main" }, events: [], risk: {} };
  assert.equal(V.look(w, {}).words, V.LABELS["to land"]);
  assert.ok(!V.next({ waiting: [] }, w).calm);
  assert.ok(V.canStop(w) && V.isBusy({ walks: [w] }));
  assert.deepEqual(V.told({ kind: "handed-over", by: "desk", branch: "lid-homelab/photos/one" }, "Alex"), ["lid-homelab put the work on a branch for you to land", "lid-homelab/photos/one"]);
  assert.match(V.told({ kind: "merged", by: "owner", landed: "a" }, "Alex")[0], /^Alex said/);
  assert.match(V.told({ kind: "merged", by: "desk", landed: "a" }, "Alex")[0], /found the work/);
});
