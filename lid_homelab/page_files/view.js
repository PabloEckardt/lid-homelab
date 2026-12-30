// What the page works out from the record. No document here, so that it can be tested by itself.
// Design: docs/intent/work/page/page-design.md

export const STATES = {
  posted: ["needs your approval", "yours"], approved: ["approved", "run"], running: ["running", "run"], waiting: ["has a question", "yours"],
  checking: ["being checked", "run"], held: ["ready for your review", "yours"], merged: ["done", "good"], failed: ["failed", "bad"], stopped: ["stopped", "bad"],
  amending: ["asks to change its plan", "yours"], gathered: ["waits for the others", "good"], "to-land": ["ready for you to land", "yours"],
  "needs-owner": ["needs you", "yours"], working: ["under way", "run"], closed: ["closed", "good"], trashed: ["in the trash", ""], damaged: ["damaged", "bad"],
};
/** How a merged walk's change stands on the machine. */
export const MACHINE = {
  "to-apply": ["ready to apply", "yours"], applying: ["being applied", "run"], applied: ["live on the machine", "good"], "rolled-back": ["failed, undone", "bad"], undoing: ["being undone", "run"],
  undone: ["undone", ""], broken: ["needs repair by hand", "bad"], "set-aside": ["set aside", ""],
};
/** The same words for what waits as for how it stands. */
export const LABELS = {
  approve: STATES.posted[0], question: STATES.waiting[0], addendum: STATES.amending[0], "not landed": "not in your repo yet", look: STATES.held[0], "to land": STATES["to-land"][0], failed: STATES.failed[0], stopped: STATES.stopped[0],
  "to-apply": MACHINE["to-apply"][0], "rolled-back": MACHINE["rolled-back"][0], broken: MACHINE.broken[0],
  drive: "you guide it", quiet: "may be stuck", "no word": "no word from its machine", "cannot start": "cannot start", close: "ready to close", damaged: "damaged",
};
/** What the page explains behind a "?": the question that names it for a screen reader, and the answer. */
export const TIPS = {
  epic: ["What is an epic?", "One thing you asked for. It is made of one or more walks."],
  walk: ["What is a walk?", "One change, made by one agent in one session."],
  plan: ["What is the plan?", "What the agent says it will do. You can change it until you approve it, and an agent cannot change it after that."],
  scope: ["Which files are these?", "Work outside these files is sent back to the agent. /** means everything in that folder."],
  branch: ["What is this branch?", "The version of the repo that the work is added to. Usually main."],
  repo: ["What is the lab repo?", "The git folder that holds the designs, scripts and files of your lab."],
  after: ["What does it wait for?", "This walk begins once the work of these is done."],
  review: ["What are these kinds of review?", "How hard other agents look for mistakes. It is proposed from the files that the walk may change."],
  models: ["What are these models?", "Which AI does which part. A stronger one costs more of your plan."],
  lands: ["What does this mean?", "Whether each walk's work is added as soon as it is done, or all of it at once when the last is done."],
  risk: ["What is the risk check?", "Fixed rules and an AI model look for danger. They can miss things, so read it yourself too."],
  password: ["Which password is this?", "The one you set on this page, not your login. You type it each time, and it is never stored."],
  session: ["What is its session?", "The terminal the agent works in. You can open it to watch or to type."],
  touches: ["What happens to these files?", "Copies of these are saved before anything runs, so that they can be put back."],
};
const DID = {
  "sent-back": "sent the draft back", proposed: "asked to change its plan", declined: "declined the change to its plan", gathered: "put the work with that of the other walks",
  landing: "had this walk put the work of all walks together",
  posted: "posted the request", started: "started", asked: "asked", answered: "answered", "handed-in": "handed in its work", returned: "sent the work back",
  held: "kept the work for your review", "handed-over": "put the work on a branch for you to land", merged: "added the work to its repo", failed: "gave up", stopped: "stopped the walk", noted: "noted", closed: "closed the epic",
  applying: "applied the change to the machine", "not-applied": "could not begin to apply the change", applied: "ran the scripts, and the result passed its test", "rolled-back": "ran the scripts, which failed, and undid them",
  undoing: "asked to undo the change", "not-undone": "could not begin to undo the change", undone: "undid the change", broken: "ran the scripts, which failed, and could not undo all of it", "set-aside": "set the change aside",
  trashed: "moved the epic to the trash", restored: "took the epic out of the trash", tried: "tried what the plan has to pass",
};

const MACHINE_FILL = { "to-apply": "to-apply", applying: "running", applied: "applied", "rolled-back": "failed", undoing: "running", undone: "stopped", broken: "failed", "set-aside": "stopped" };

/** Who drives a walk, as it was last approved: "auto", "manual" or null. */
export const mode = walk => walk.events.findLast(e => ["approved", "amended"].includes(e.kind))?.mode ?? null;

/** The repo that a walk is for, in the owner's words. */
export const home = walk => !walk.card.repo || walk.card.repo === "lab" ? "your lab repo" : `your repo ${walk.card.repo}`;

/** How a walk stands: the colour of its state, its words, and whether the owner drives it. */
export function look(walk, epic) {
  return { fill: walk.machine ? MACHINE_FILL[walk.machine] : walk.state, words: epic.back?.includes(walk.name) ? "sent back" : walk.machine ? MACHINE[walk.machine][0] : STATES[walk.state][0], his: mode(walk) === "manual" };
}

/** The walks in the steps in which they can run: each stands one step after the last that it waits on. */
export function steps(walks) {
  const names = new Map(walks.map(w => [w.name, w])), at = new Map(), out = [];
  const step = (w, above) => {
    if (!at.has(w.name)) at.set(w.name, Math.max(0, ...w.card.waits_on.filter(n => names.has(n) && !above.includes(n)).map(n => step(names.get(n), [...above, w.name]) + 1)));
    return at.get(w.name);
  };
  for (const w of walks) (out[step(w, [w.name])] ??= []).push(w);
  return out.filter(Boolean);
}

/** The steps as a graph: a column for each, and an arrow from each walk to what waits on it. */
export function graph(walks) {
  const boxes = steps(walks).flatMap((some, column) => some.map((walk, row) => ({ walk, column, row })));
  return { boxes, arrows: walks.flatMap(w => w.card.waits_on.filter(n => walks.some(o => o.name === n)).map(from => ({ from, to: w.name }))) };
}

/** How many walks stand how, in words that need no plural. */
export function counts(epic) {
  const n = new Map();
  for (const w of epic.walks) n.set(look(w, epic).words, (n.get(look(w, epic).words) || 0) + 1);
  const order = ["sent back", ...[...Object.values(STATES), ...Object.values(MACHINE)].map(([words]) => words)];
  return [...n].sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0])).map(([words, count]) => `${words}: ${count}`).join(" \u00b7 ");
}

const NEXT = {
  posted: ["Your turn: read the plan, then approve it."], amending: ["Your turn: it asks to change its plan. Sign the change, or decline it."],
  gathered: ["Nothing to do. Its work is done, and waits for the epic's other walks.", true], waiting: ["Your turn: answer its question."], checking: ["Nothing to do. Its work is being checked.", true],
  held: ["Your turn: look at what it changes, then accept it or ask for changes."], "to-land": ["Your turn: land its work, the way this repo does it."], failed: ["Your turn: it failed. Approve it again, or leave it."], stopped: ["Your turn: it was stopped. Approve it again, or leave it."],
  "to-apply": ["Your turn: read its scripts, then apply them to the machine or set them aside."], applying: ["Nothing to do. It is being applied to the machine.", true], applied: ["Nothing to do. It is live on the machine.", true],
  "rolled-back": ["Your turn: it failed on the machine and was undone. Look at what its scripts said."], undoing: ["Nothing to do. It is being undone.", true], undone: ["Nothing to do. It was undone, and can be applied again.", true],
  broken: ["Your turn: put the machine right by hand, then say that you have."], "set-aside": ["Nothing to do. It was set aside, and can be applied later.", true],
};
/** What the owner has to do next about a walk: {words, calm}. calm: nothing. Nothing an agent wrote is in it. */
export function next(epic, walk) {
  if (epic.over) return { words: `Nothing to do. Its epic is ${epic.over === "closed" ? "closed" : "in the trash"}.`, calm: true };
  if (epic.back?.includes(walk.name)) return { words: "Nothing to do. You sent it back, and an agent has to change the plan. You can approve it all the same.", calm: true };
  const away = epic.waiting.find(w => w.walk === walk.name && w.label === "no word");  // @spec WORK-RUNNER-084
  if (away) return { words: `Your turn: ${away.text}`, calm: false };
  if (walk.quiet) return { words: "Your turn: look at its session. It has not moved for a while, and may be waiting for an answer there.", calm: false };
  if (walk.state === "approved") return { words: walk.kept ? `Not started yet: ${walk.kept}` : "Nothing to do. It starts by itself.", calm: !epic.waiting.some(w => w.walk === walk.name && w.label === "cannot start") };
  if (walk.state === "running") return mode(walk) === "manual" ? { words: "Your turn: you guide this one. Open its session and work with the agent there.", calm: false } : { words: walk.lands ? "Nothing to do. It puts the work of all walks together, and looks at the whole." : "Nothing to do. An agent is at work on it.", calm: true };
  if (walk.state === "merged" && !walk.machine) return { words: `Nothing to do. Its work is in ${home(walk)}.`, calm: true };
  const [words, calm = false] = NEXT[walk.machine || walk.state];
  return { words, calm };
}

/** The epics as the first screen lists them. */
export function groups(epics) {
  const found = { yours: [], working: [], closed: [], trashed: [] };
  for (const epic of epics) {
    if (epic.over === "trashed") found.trashed.push(epic);
    else if (epic.over === "closed") found.closed.push(epic);
    else (epic.waiting.length ? found.yours : found.working).push(epic);
  }
  const last = e => e.events.length ? e.events[e.events.length - 1].at : "";
  for (const list of Object.values(found)) list.sort((a, b) => last(b).localeCompare(last(a)) || a.name.localeCompare(b.name));
  return found;
}

/** The walks in the order they run: one that waits comes after all that it waits on. */
export function inOrder(walks) {
  const left = [...walks], done = [], names = new Set();
  while (left.length) {
    const i = left.findIndex(w => w.card.waits_on.every(n => names.has(n)));
    const [next] = left.splice(Math.max(i, 0), 1);
    done.push(next);
    names.add(next.name);
  }
  return done;
}

export const canApprove = walk => ["posted", "failed", "stopped"].includes(walk.state);
export const hasSession = walk => ["running", "waiting", "checking"].includes(walk.state === "amending" ? walk.before : walk.state);
export const canStop = walk => ["approved", "running", "waiting", "checking", "held", "to-land", "amending"].includes(walk.state);
export const isBusy = epic => epic.walks.some(w => hasSession(w) || ["held", "to-land"].includes(w.state) || ["applying", "undoing"].includes(w.machine));
export const isDone = epic => epic.walks.every(w => w.state === "merged" && !["to-apply", "applying", "undoing", "rolled-back", "broken"].includes(w.machine));

/** What becomes of a walk unless the owner chooses otherwise: what the verdict on its card proposes, and `manual` without one. */
export const proposed = walk => walk.risk.card ? walk.risk.card.verdict : "manual";
export const verdict = walk => walk.risk.card ? walk.risk.card.verdict : "none";

/** What the owner is told of a verdict on a card or a change, as [words, reasons]. */
export function risk(walk, about) {
  const got = walk.risk[about], drive = about === "card";
  if (got) return [got.verdict === "auto" ? "Risk check: low" : drive ? "Risk check: we suggest you guide this one" : "Risk check: read this one closely", got.reasons.join("\n")];
  if (walk.risk.waits === null) return ["Risk check: not done", ""];
  return walk.risk.waits ? ["Risk check: could not be done yet, so treat it as risky", walk.risk.waits] : ["Risk check: under way", ""];
}

/** Whether an event is beside a walk's course, and changes nothing about it. */
export const isBeside = event => ["noted", "judged", "advised", "tried"].includes(event.kind);

// ---- What a card says ----

const whole = card => ({ checks: [], try: null, questions: [], waits_on: [], scope: [], repo: "lab", machine: "main", unclear: "ask", ...card });

/** A card as the owner reads it, part by part: [{key, words, text, mono, tip}]. What says nothing is left out. A question and its choices are one line
 *  each and begin with no blank, so nothing in them can look like an answer. */
// @spec WORK-PAGE-076
export function parts(card) {
  const c = whole(card);
  return [
    ["change", "What will change", c.change], ["why", "Why", c.why], ["validate", "How to tell it worked", c.validate],
    ["checks", "What has to pass", c.checks.map(x => `${x.run}\n  ${x.now === "passes" ? "passes now, and has to go on passing" : "fails now, and has to pass"}`).join("\n"), true],
    ["try", "How it is tried", c.try && `${c.try.run}\n  on: ${c.try.on}`, true],
    ["scope", "Files it may change", c.scope.join("\n"), true, "scope"], ["merge_into", "Added to branch", c.merge_into, true, "branch"], ["waits_on", "Starts after", c.waits_on.join(", "), false, "after"],
    ["repo", "In the repo", c.repo === "lab" ? "" : c.repo, true], ["machine", "On the machine", c.machine === "main" ? "" : c.machine, true],
    ["unclear", "If something is unclear", c.unclear === "ask" ? "It stops and asks you." : "It takes the narrower meaning, goes on, and tells you at the end."],
    ["questions", "What it asks you", c.questions.map(q => [q.ask, ...q.choices.map(choice => `  \u2013 ${choice}`), q.answer === null ? "  Not answered yet." : `  Your answer: ${q.answer}`].join("\n")).join("\n")],
  ].filter(p => p[2]).map(([key, words, text, mono = false, tip = null]) => ({ key, words, text, mono, tip }));
}

/** The parts of two cards that differ: [{key, words, mono, was, now, lines}]. lines: for a list of files, [["add" | "del" | "", line]]. */
export function differs(was, now) {
  const [one, other] = [was, now].map(card => new Map(parts(card).map(p => [p.key, p])));
  const order = parts({ ...was, ...now, checks: [{}], try: {}, questions: [{ choices: [] }], waits_on: ["x"], repo: "x", machine: "x" }).map(p => p.key);
  return order.filter(key => JSON.stringify(whole(was)[key]) !== JSON.stringify(whole(now)[key])).map(key => {
    const { words, mono } = other.get(key) ?? one.get(key);
    const lines = key !== "scope" ? null : [...new Set([...was.scope, ...now.scope])].sort().map(path => [was.scope.includes(path) ? now.scope.includes(path) ? "" : "del" : "add", path]);
    return { key, words, mono, was: one.get(key)?.text ?? "", now: other.get(key)?.text ?? "", lines };
  });
}

export const openQuestions = walk => (walk.card.questions || []).filter(q => q.answer === null);

// ---- What was found out beforehand ----

const ENDS = { passes: ["passed, as the plan says", "failed, and the plan says that it passes today"], fails: ["passed, and the plan says that it fails today", "failed, as the plan says", "failed, since a command or a file in it was not found"] };
const NOT_FOUND = 127;  // a shell's word for a command that is not there
const ended = (end, [passed, failed, absent = failed]) => end.ended === null ? "did not end in time" : end.ended === NOT_FOUND ? absent : end.ended ? failed : passed;

/** What was found out about a walk that can be approved, or null: {warnings, hints, at, state, checks: [{run, words, off, said}]}. at: when its commands were
 *  tried; state: what to say where they were not; off: whether one ended otherwise than the plan says, which says nothing of the try. */
// @spec WORK-PAGE-078
export function ahead(walk) {
  if (!walk.preflight) return null;
  const { warnings, hints, tried, trying } = walk.preflight, { checks, try: attempt } = whole(walk.card);
  const state = trying === null ? "" : trying ? `What it has to pass could not be tried: ${trying}` : "What it has to pass is being tried.";
  const all = tried ? [...checks.map((c, i) => [c.run, tried.checks[i], ENDS[c.now], c.now === "passes"]), ...(attempt ? [[attempt.run, tried.try, ["ran", "failed, which it may until the work is done"], null]] : [])] : [];
  return { warnings, hints, at: tried?.at ?? null, state, checks: all.map(([run, end, words, passes]) => ({ run, words: ended(end, words), off: passes !== null && (end.ended === null || (end.ended === 0) !== passes), said: end.said })) };
}

/** What would let the agent do a walk alone, as [words, whether the agent could follow it up], or null. */
// @spec WORK-PAGE-079
export function way(walk) {
  const got = walk.risk.way;
  if (!got) return null;
  if (got.way === null) return ["What would let the agent do it alone is being looked for.", false];
  return got.way === "none" ? [`It stays with you: ${got.text}`, false] : [got.text, true];
}

/** What stands in the form that sends a draft back once this was added to it: behind what is there, and only once. */
// @spec WORK-PAGE-080
export function added(there, walk, words) {
  const line = `${walk.name}: ${words}`;
  return there.includes(line) ? there : [there.trimEnd(), line].filter(Boolean).join("\n\n");
}

/** What the owner is warned of now, as one text to compare. */
export const warned = walks => JSON.stringify(walks.map(w => w.preflight?.warnings ?? []));

/** What a box of a draft says of what the owner is about to decide on, line by line. */
export function brief(walk) {
  const got = walk.risk.card, { repo, machine } = walk.card, open = openQuestions(walk).length, warnings = walk.preflight?.warnings.length;
  return [
    got ? got.verdict === "auto" ? "The agent works alone: low risk" : `You guide it: ${(got.reasons[0] || "").split("\n")[0]}` : risk(walk, "card")[0],
    [walk.review.kind === "own" ? "the repo's own review" : `${walk.review.kind} review`, open && count(open, "open question"), warnings && count(warnings, "warning")].filter(Boolean).join(" \u00b7 "),
    [repo && repo !== "lab" ? `repo ${repo}` : "", machine && machine !== "main" ? `machine ${machine}` : ""].filter(Boolean).join(" \u00b7 "),
  ].filter(Boolean);
}

// ---- Changing a draft ----

/** The whole post, made from the one that the page shows. cards: what changes on which card; without: the walk that is taken out. */
export function revised(epic, { lands = epic.lands, cards = {}, without = null } = {}) {
  return { name: epic.name, request: epic.request, done: epic.done, lands, walks: epic.walks.filter(w => w.name !== without).map(w => cards[w.name] ? { ...w.card, ...cards[w.name] } : w.posted ?? w.card) };
}

/** A card as the text of plain fields. */
export function fieldsOf(card) {
  return { change: card.change, why: card.why, validate: card.validate, scope: card.scope.join("\n"), checks: card.checks.map(c => `${c.now} ${c.run}`).join("\n"), tryRun: card.try?.run ?? "", tryOn: card.try?.on ?? "",
    merge_into: card.merge_into, waits_on: card.waits_on.join(", "), repo: card.repo, machine: card.machine, unclear: card.unclear, ...Object.fromEntries(card.questions.filter(q => q.answer !== null).map(q => [`answer ${q.ask}`, q.answer])) };
}

/** What the fields change on the card, by its keys, or a word to the owner on what is wrong with them. */
export function corrected(card, fields) {
  const now = {}, lines = text => text.split("\n").map(line => line.trim()).filter(Boolean);
  for (const key of ["change", "why", "validate", "unclear"]) now[key] = fields[key];
  for (const key of ["merge_into", "repo", "machine"]) now[key] = fields[key].trim();
  now.scope = lines(fields.scope);
  now.waits_on = fields.waits_on.split(/[\s,]+/).filter(Boolean);
  now.checks = [];
  for (const line of lines(fields.checks)) {
    const [, how, run] = line.match(/^(passes|fails)[:\s]\s*(.+)$/) || [];
    if (!run) return `Begin each check with passes or fails, for how it ends today: ${line}`;
    now.checks.push({ run, now: how });
  }
  const [run, on] = [fields.tryRun.trim(), fields.tryOn.trim()];
  if (run && !on) return "Say what the try works on, and why that is safe.";
  now.try = run ? { run, on } : null;
  now.questions = card.questions.map(q => q.answer === null ? q : { ...q, answer: fields[`answer ${q.ask}`] });
  return Object.fromEntries(Object.entries(now).filter(([key, value]) => JSON.stringify(value) !== JSON.stringify(card[key])));
}

/** What answers change on a card, or null when there is none among them. given: {question: answer}. */
export function answered(card, given) {
  if (!card.questions.some(q => q.answer === null && given[q.ask]?.trim())) return null;
  return { questions: card.questions.map(q => q.answer === null && given[q.ask]?.trim() ? { ...q, answer: given[q.ask].trim() } : q) };
}

// ---- What an approval is about ----

export const REVIEWS = {
  light: ["Light", "The agent checks its own work, and another agent looks at the result."],
  standard: ["Standard", "Other agents look at the design, at the tests and at the code, and one looks at the result afresh."],
  precise: ["Precise", "Other agents look at every step. For saved data and for what other things rely on."],
  security: ["Security", "As standard, and one more agent looks for ways to misuse it."],
  own: ["The repo's own", "The reviews that the repo's own skill asks for. Its report says which were made."],
};
/** The kinds of review that can be chosen for a walk. */
// @spec WORK-WAYS-040
export const kinds = walk => Object.keys(REVIEWS).filter(kind => kind !== "own" || walk.way?.skill);
const STRICT = ["security", "precise", "standard", "own", "light"];
export const ROLES = { driver: "Does the work", reviewer: "Reviews on the way", worker: "Builds for it", final: "Reviews the result" };

/** What is chosen beforehand for an addendum: the stricter of what was approved and what the new card would get. */
export function stricter(walk) {
  const { mode, review } = walk.agreed;
  return { mode: mode === "manual" || proposed(walk) === "manual" ? "manual" : "auto", review: STRICT.find(kind => kinds(walk).includes(kind) && (kind === review || kind === walk.review.kind)) };
}

/** What is signed for a walk. */
export function choice(epic, walk, { mode, review, models }) {
  return { card: (walk.proposal ?? walk).sha256, asked: epic.asked, lands: epic.lands, mode, verdict: verdict(walk), preflight: walk.preflight?.value ?? "none", review, tool: "claude-code", models, way: "merge", ...walk.way, ...(walk.proposal ? { from: walk.sha256 } : {}) };
}

/** Which card has been read: another card under the same name is another card. */
export const cardKey = (epic, walk) => `${epic.name}/${walk.name}/${walk.sha256}`;

/** What the owner agrees to with every walk of an epic, as it stands in this version. */
export const epicKey = epic => `${epic.name}//${epic.revision}`;

/** Why these walks cannot be approved yet, or "". */
export function approveProblem(epic, chosen, read) {
  if (!chosen.length) return "Choose at least one walk.";
  const open = chosen.filter(w => openQuestions(w).length).map(w => w.name);
  if (open.length) return `Answer the open questions first: ${open.join(", ")}`;
  if (!read.has(epicKey(epic))) return "Read what you asked for first, and what has changed there.";
  const unread = chosen.filter(w => !read.has(cardKey(epic, w))).map(w => w.name);
  return unread.length ? `Read the whole plan first: ${unread.join(", ")}` : "";
}

/** Whether what the owner has chosen goes against the risk check, in words, or "". */
export function against(walk, mode) {
  if (mode !== "auto" || proposed(walk) === "auto") return "";
  return walk.risk.card ? "The risk check advises against letting the agent work alone here." : "The risk check has not been done yet.";
}

/** Why held work cannot be accepted yet, or "". */
export function acceptProblem(shown, whole, changed) {
  if (!shown) return "Its changes have not been shown yet.";
  if (changed) return "Look at the changes again first: they are not the ones you were shown before.";
  return shown.cut && !whole ? "Look at the rest of the changes first." : "";
}

/** What the owner is shown that a merge does, as one text to compare. Where some of it is cut off, any other merge counts as another. */
export function effect(shown) {
  return JSON.stringify([shown.files, shown.count, shown.text, shown.reasons, shown.cut ? shown.tree : ""]);
}

/** Why a change cannot be applied yet, or "". */
export function applyProblem(shown, read) {
  if (!shown) return "It has not been shown yet.";
  if (shown.problem) return shown.problem;
  if (shown.later) return `${shown.later} came later, changes the same files and is live on the machine. Undo that one first, or ask for a new walk.`;
  return read.has(shown.package) ? "" : "Read all of it first: the scripts, the files they change and every file they read.";
}

/** Why an applied change cannot be undone now, or "". */
export function undoProblem(shown) {
  return shown.problem || (shown.above ? `${shown.above} was applied later and touches the same files. Undo that one first.` : "");
}

/** Text cut at its lines, and long lines into pieces, so that each is small on the screen. Joined, they are the text. */
export function pieces(text) {
  return text.match(/[^\n]{1,160}\n?|\n/gu) || [];
}

export function count(n, one, more) {
  return n === 1 ? `1 ${one}` : `${n} ${more || one + "s"}`;
}

/** What an event says, as [who did what, what was said]. */
export function told(event, owner) {
  const who = { owner, agent: "The agent", desk: "lid-homelab" }[event.by];
  const said = event.question ?? event.answer ?? event.reason ?? event.why ?? event.text ?? (event.reasons ? event.reasons.join("\n") : "");
  if (event.kind === "judged") return [`Risk check read the ${{ card: "plan", work: "work", change: "scripts" }[event.about]}: ${event.verdict === "auto" ? "low risk" : "look closely"}`, said];
  if (event.kind === "advised") return ["lid-homelab looked for what would let the agent do it alone", said];
  if (event.kind === "tried") return [`${who} ${DID.tried}`, [...event.checks, event.try].filter(e => e?.ended).map(e => e.said).filter(Boolean).join("\n")];
  if (event.kind === "revised") return [`${who} changed the draft, which is now version ${event.revision}`, said];
  if (["approved", "amended"].includes(event.kind)) return [`${who} ${event.kind === "approved" ? "approved" : "signed the change to its plan"}: ${event.mode === "auto" ? "agent works alone" : "you guide it"}${event.review ? `, ${event.review === "own" ? "the repo's own" : event.review} review` : ""}${event.verdict === event.mode ? "" : event.verdict === "none" ? ", before the risk check was done" : ", against the advice of the risk check"}`, said];
  if (event.landed) return [event.by === "owner" ? `${who} said that the work has landed` : `${who} found the work on its branch, where you landed it`, said];
  return [`${who} ${DID[event.kind] ?? event.kind}`, said || (event.branch ?? "")];
}

/** How long ago, in words; the whole time is shown beside it. */
export function ago(at, now) {
  const s = Math.max(0, Math.round((now - Date.parse(at)) / 1000));
  if (s < 60) return "just now";
  if (s < 3600) return count(Math.floor(s / 60), "minute") + " ago";
  if (s < 86400) return count(Math.floor(s / 3600), "hour") + " ago";
  return count(Math.floor(s / 86400), "day") + " ago";
}

/** Changes as git gives them, cut into files: [{name, add, del, lines: [[class, text]]}]. */
export function files(text) {
  const found = [];
  let hunk = false;
  for (const line of text.split("\n")) {
    if (line.startsWith("diff --git ")) {
      found.push({ name: line.slice(11), add: 0, del: 0, lines: [] });
      hunk = false;
    }
    const file = found[found.length - 1];
    if (!file || line === "" ) continue;
    if (line.startsWith("@@")) hunk = true;
    if (!hunk) {
      if (line.startsWith("+++ b/")) file.name = line.slice(6);
      else if (line.startsWith("--- a/")) file.name = line.slice(6);
      file.lines.push(["at", line]);
      continue;
    }
    const kind = { "+": "add", "-": "del", "@": "at", "\\": "at" }[line[0]] ?? "";
    if (kind === "add") file.add += 1;
    if (kind === "del") file.del += 1;
    file.lines.push([kind, line]);
  }
  return found;
}

/** The epic and walk an address names. */
export function place(hash) {
  try {
    const [epic, walk] = hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent);
    return { epic: epic || null, walk: walk || null };
  } catch {
    return { epic: null, walk: null };
  }
}

export const address = (epic, walk) => "#/" + [epic, walk].filter(Boolean).map(encodeURIComponent).join("/");
