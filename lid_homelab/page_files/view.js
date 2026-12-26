// What the page works out from the record. No document here, so that it can be tested by itself.
// Design: docs/intent/work/page/page-design.md

export const STATES = {
  posted: ["needs your approval", "yours"], approved: ["approved", "run"], running: ["running", "run"], waiting: ["has a question", "yours"],
  checking: ["being checked", "run"], held: ["ready for your review", "yours"], merged: ["done", "good"], failed: ["failed", "bad"], stopped: ["stopped", "bad"],
  "needs-owner": ["needs you", "yours"], working: ["under way", "run"], closed: ["closed", "good"], trashed: ["in the trash", ""], damaged: ["damaged", "bad"],
};
/** How a merged walk's change stands on the machine. */
export const MACHINE = {
  "to-apply": ["ready to apply", "yours"], applying: ["being applied", "run"], applied: ["live on the machine", "good"], "rolled-back": ["failed, undone", "bad"], undoing: ["being undone", "run"],
  undone: ["undone", ""], broken: ["needs repair by hand", "bad"], "set-aside": ["set aside", ""],
};
/** The same words for what waits as for how it stands. */
export const LABELS = {
  approve: STATES.posted[0], question: STATES.waiting[0], look: STATES.held[0], failed: STATES.failed[0], stopped: STATES.stopped[0],
  "to-apply": MACHINE["to-apply"][0], "rolled-back": MACHINE["rolled-back"][0], broken: MACHINE.broken[0],
  drive: "you guide it", quiet: "may be stuck", "cannot start": "cannot start", close: "ready to close", damaged: "damaged",
};
/** What the page explains behind a "?": the question that names it for a screen reader, and the answer. */
export const TIPS = {
  epic: ["What is an epic?", "One thing you asked for. It is made of one or more walks."],
  walk: ["What is a walk?", "One change, made by one agent in one session."],
  plan: ["What is the plan?", "What the agent says it will do. It cannot be edited after it is posted."],
  scope: ["Which files are these?", "Work outside these files is sent back to the agent. /** means everything in that folder."],
  branch: ["What is this branch?", "The version of your lab repo that the work is added to. Usually main."],
  repo: ["What is the lab repo?", "The git folder that holds the designs, scripts and files of your lab."],
  after: ["What does it wait for?", "This walk begins once the work of these is in your lab repo."],
  risk: ["What is the risk check?", "Fixed rules and an AI model look for danger. They can miss things, so read it yourself too."],
  password: ["Which password is this?", "The one you set on this page, not your login. You type it each time, and it is never stored."],
  session: ["What is its session?", "The terminal the agent works in. You can open it to watch or to type."],
  touches: ["What happens to these files?", "Copies of these are saved before anything runs, so that they can be put back."],
};
const DID = {
  posted: "posted the request", started: "started", asked: "asked", answered: "answered", "handed-in": "handed in its work", returned: "sent the work back",
  held: "kept the work for your review", merged: "added the work to your lab repo", failed: "gave up", stopped: "stopped the walk", noted: "noted", closed: "closed the epic",
  applying: "applied the change to the machine", "not-applied": "could not begin to apply the change", applied: "ran the scripts, and the result passed its test", "rolled-back": "ran the scripts, which failed, and undid them",
  undoing: "asked to undo the change", "not-undone": "could not begin to undo the change", undone: "undid the change", broken: "ran the scripts, which failed, and could not undo all of it", "set-aside": "set the change aside",
  trashed: "moved the epic to the trash", restored: "took the epic out of the trash",
};

const MACHINE_FILL = { "to-apply": "to-apply", applying: "running", applied: "applied", "rolled-back": "failed", undoing: "running", undone: "stopped", broken: "failed", "set-aside": "stopped" };

/** Who drives a walk, as it was last approved: "auto", "manual" or null. */
export const mode = walk => walk.events.findLast(e => e.kind === "approved")?.mode ?? null;

/** How a walk stands: the colour of its state, its words, and whether the owner drives it. */
export function look(walk) {
  return { fill: walk.machine ? MACHINE_FILL[walk.machine] : walk.state, words: walk.machine ? MACHINE[walk.machine][0] : STATES[walk.state][0], his: mode(walk) === "manual" };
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
export function counts(walks) {
  const n = new Map();
  for (const w of walks) n.set(look(w).words, (n.get(look(w).words) || 0) + 1);
  const order = [...Object.values(STATES), ...Object.values(MACHINE)].map(([words]) => words);
  return [...n].sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0])).map(([words, count]) => `${words}: ${count}`).join(" \u00b7 ");
}

const NEXT = {
  posted: ["Your turn: read the plan, then approve it."], waiting: ["Your turn: answer its question."], checking: ["Nothing to do. Its work is being checked.", true],
  held: ["Your turn: look at what it changes, then accept it or ask for changes."], failed: ["Your turn: it failed. Approve it again, or leave it."], stopped: ["Your turn: it was stopped. Approve it again, or leave it."],
  merged: ["Nothing to do. Its work is in your lab repo.", true],
  "to-apply": ["Your turn: read its scripts, then apply them to the machine or set them aside."], applying: ["Nothing to do. It is being applied to the machine.", true], applied: ["Nothing to do. It is live on the machine.", true],
  "rolled-back": ["Your turn: it failed on the machine and was undone. Look at what its scripts said."], undoing: ["Nothing to do. It is being undone.", true], undone: ["Nothing to do. It was undone, and can be applied again.", true],
  broken: ["Your turn: put the machine right by hand, then say that you have."], "set-aside": ["Nothing to do. It was set aside, and can be applied later.", true],
};
/** What the owner has to do next about a walk: {words, calm}. calm: nothing. Nothing an agent wrote is in it. */
export function next(epic, walk) {
  if (epic.over) return { words: `Nothing to do. Its epic is ${epic.over === "closed" ? "closed" : "in the trash"}.`, calm: true };
  if (walk.quiet) return { words: "Your turn: look at its session. It has not moved for a while, and may be waiting for an answer there.", calm: false };
  if (walk.state === "approved") return { words: walk.kept ? `Not started yet: ${walk.kept}` : "Nothing to do. It starts by itself.", calm: !epic.waiting.some(w => w.walk === walk.name && w.label === "cannot start") };
  if (walk.state === "running") return mode(walk) === "manual" ? { words: "Your turn: you guide this one. Open its session and work with the agent there.", calm: false } : { words: "Nothing to do. An agent is at work on it.", calm: true };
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
export const hasSession = walk => ["running", "waiting", "checking"].includes(walk.state);
export const canStop = walk => ["approved", "running", "waiting", "checking", "held"].includes(walk.state);
export const isBusy = epic => epic.walks.some(w => ["running", "waiting", "checking", "held"].includes(w.state) || ["applying", "undoing"].includes(w.machine));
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
export const isBeside = event => ["noted", "judged"].includes(event.kind);

/** Which card has been read: another card under the same name is another card. */
export const cardKey = (epic, walk) => `${epic.name}/${walk.name}/${walk.sha256}`;

/** Why these walks cannot be approved yet, or "". */
export function approveProblem(epic, chosen, read) {
  if (!chosen.length) return "Choose at least one walk.";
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
  const said = event.question ?? event.answer ?? event.reason ?? event.text ?? (event.reasons ? event.reasons.join("\n") : "");
  if (event.kind === "judged") return [`Risk check read the ${{ card: "plan", work: "work", change: "scripts" }[event.about]}: ${event.verdict === "auto" ? "low risk" : "look closely"}`, said];
  if (event.kind === "approved") return [`${who} approved: ${event.mode === "auto" ? "agent works alone" : "you guide it"}${event.verdict === event.mode ? "" : event.verdict === "none" ? ", before the risk check was done" : ", against the advice of the risk check"}`, said];
  return [`${who} ${DID[event.kind] ?? event.kind}`, said];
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
