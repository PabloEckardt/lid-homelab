// What the page works out from the record. No document here, so that it can be tested by itself.
// Design: docs/intent/work/page/page-design.md

export const STATES = {
  posted: ["not approved", "yours"], approved: ["approved", "run"], running: ["running", "run"], waiting: ["has a question", "yours"],
  checking: ["being checked", "run"], held: ["held for you", "yours"], merged: ["merged", "good"], failed: ["failed", "bad"], stopped: ["stopped", "bad"],
  "needs-owner": ["needs you", "yours"], working: ["under way", "run"], closed: ["closed", "good"], trashed: ["in the trash", ""], damaged: ["damaged", "bad"],
};
/** How a merged walk's change stands on the machine. */
export const MACHINE = {
  "to-apply": ["ready to apply", "yours"], applying: ["being applied", "run"], applied: ["applied", "good"], "rolled-back": ["taken back", "bad"], undoing: ["being undone", "run"],
  undone: ["undone", ""], broken: ["needs your hands", "bad"], "set-aside": ["set aside", ""],
};
export const LABELS = {
  "to-apply": "ready to apply", "rolled-back": "was taken back", broken: "needs your hands",
  approve: "to approve", question: "asks you", look: "look at its work", failed: "failed", stopped: "stopped", quiet: "stands still",
  "cannot start": "cannot start", close: "ready to close", damaged: "damaged",
};
const DID = {
  posted: "posted", approved: "approved", started: "started", asked: "asked", answered: "answered", "handed-in": "handed in its work", returned: "returned the work",
  held: "held the work", merged: "merged the work", judged: "judged its risk", failed: "gave up", stopped: "stopped the walk", noted: "noted", closed: "closed the epic",
  applying: "applied its change to the machine", "not-applied": "could not begin to apply it", applied: "saw the change applied and healthy", "rolled-back": "saw the change fail and be taken back",
  undoing: "undid its change", "not-undone": "could not begin to undo it", undone: "saw the change undone", broken: "saw the change fail and not be taken back whole", "set-aside": "set its change aside",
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

/** How many walks stand how, in words. */
export function counts(walks) {
  const n = new Map();
  for (const w of walks) n.set(look(w).words, (n.get(look(w).words) || 0) + 1);
  const order = [...Object.values(STATES), ...Object.values(MACHINE)].map(([words]) => words);
  return [...n].sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0])).map(([words, count]) => `${count} ${words}`).join(" \u00b7 ");
}

const NEXT = {
  posted: ["Read its card, then approve it."], waiting: ["Answer its question."], checking: ["Nothing to do. Its work is being checked.", true],
  held: ["Look at what it changes, then accept or return it."], failed: ["It failed. Approve it again, or leave it."], stopped: ["It was stopped. Approve it again, or leave it."],
  merged: ["Nothing to do. It is merged.", true],
  "to-apply": ["Read its scripts, then apply it to the machine or set it aside."], applying: ["Nothing to do. It is being applied to the machine.", true], applied: ["Nothing to do. It is on the machine.", true],
  "rolled-back": ["It failed on the machine and was taken back. Look at what its scripts said."], undoing: ["Nothing to do. It is being undone.", true], undone: ["Nothing to do. It was undone, and can be applied again.", true],
  broken: ["Put the machine right by hand, then say that you have."], "set-aside": ["Nothing to do. It was set aside, and can be applied later.", true],
};
/** What the owner has to do next about a walk: {words, calm}. calm: nothing. Nothing an agent wrote is in it. */
export function next(epic, walk) {
  if (epic.over) return { words: `Nothing to do. Its epic is ${epic.over === "closed" ? "closed" : "in the trash"}.`, calm: true };
  if (walk.quiet) return { words: "Look at its session. It has stood still for a while, and may be waiting for an answer on its screen.", calm: false };
  if (walk.state === "approved") return { words: walk.kept ? `Not started yet: ${walk.kept}` : "Nothing to do. It starts by itself.", calm: !epic.waiting.some(w => w.walk === walk.name && w.label === "cannot start") };
  if (walk.state === "running") return mode(walk) === "manual" ? { words: "Drive it: join its session and answer what it asks there.", calm: false } : { words: "Nothing to do. An agent is at work on it.", calm: true };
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
  if (got) return [got.verdict === "auto" ? "Low risk" : drive ? "Drive this one yourself" : "Look closely", got.reasons.join("\n")];
  if (walk.risk.waits === null) return ["Its risk has not been judged", ""];
  return walk.risk.waits ? ["Its risk could not be read yet, so take it for risky", walk.risk.waits] : ["Its risk is being read", ""];
}

/** Whether an event is beside a walk's course, and changes nothing about it. */
export const isBeside = event => ["noted", "judged"].includes(event.kind);

/** Which card has been read: another card under the same name is another card. */
export const cardKey = (epic, walk) => `${epic.name}/${walk.name}/${walk.sha256}`;

/** Why these walks cannot be approved yet, or "". */
export function approveProblem(epic, chosen, read) {
  if (!chosen.length) return "Choose at least one walk.";
  const unread = chosen.filter(w => !read.has(cardKey(epic, w))).map(w => w.name);
  return unread.length ? `Read the whole card first: ${unread.join(", ")}` : "";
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
  if (shown.later) return `${shown.later} was merged later, touches the same files and is applied. Undo that one first, or ask for a new walk.`;
  return read.has(shown.package) ? "" : "Read all of it first: the scripts, what they touch and every file they use.";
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
  const who = { owner, agent: "The agent", desk: "The desk" }[event.by];
  const said = event.question ?? event.answer ?? event.reason ?? event.text ?? (event.reasons ? event.reasons.join("\n") : "");
  const more = event.kind === "approved" ? `, ${event.mode}${event.verdict === event.mode ? "" : event.verdict === "none" ? ", before its risk was judged" : `, against the verdict ${event.verdict}`}` : event.kind === "judged" ? `: its ${event.about} is ${event.verdict}` : ["handed-in", "merged"].includes(event.kind) ? `, ${event.commit.slice(0, 10)}` : "";
  return [`${who} ${DID[event.kind] ?? event.kind}${more}`, said];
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
