// The owner's page. Text of the record is only ever set as text, never as markup.
// Design: docs/intent/work/page/page-design.md
import * as V from "/view.js";

const $ = id => document.getElementById(id);
const S = { view: null, mark: "", since: null };
const typed = new Map();    // what stands in fields, by their key, so that drawing anew loses nothing
const unfolded = new Map(); // which folds are open, by their key, once the owner has touched them
const read = new Set();     // cards and scripts of which every part has been on the screen
const seen = new Map();     // walk: the parts of its texts that have been on the screen, so that a new version asks only for what is new in it
const needs = new Map();    // card or script: the parts that have to have been
const began = new Map();    // form: the epic's version that was on the page when the owner began to fill it in
const results = new Map();  // what came of the last try, by the form's key
const looked = new Map();   // what the owner was shown that held work would do, by walk and hold
const about = new Map();    // form with a password: what it would be typed for
const offered = new Map();  // the mode that was chosen beforehand, by walk
const asked = new Map();    // what else was asked of the desk, by walk and record
const loaded = new Map();   // changes, by walk, commit and record
let pressed = 0, owed = false, drawn = 0;  // since when a pointer is down; a drawing waits for it; when the last one was
let busy = null;            // the key of the form that is being sent

function el(tag, more, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(more || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k in e && k !== "list") e[k] = v; else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...kids.flat().filter(kid => kid !== null && kid !== undefined && kid !== false));
  return e;
}
const SVG = "http://www.w3.org/2000/svg";
function sv(tag, more, ...kids) {
  const e = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(more || {})) e.setAttribute(k, v);
  e.append(...kids);
  return e;
}
/** Marks a walk that the owner drives. */
const figure = () => sv("svg", { viewBox: "0 0 16 16", "aria-hidden": "true" }, sv("circle", { cx: 8, cy: 4.6, r: 3.1, fill: "currentColor" }), sv("path", { d: "M1.5 15.5 C1.5 11.3 4.4 9.3 8 9.3 C11.6 9.3 14.5 11.3 14.5 15.5 Z", fill: "currentColor" }));
/** How a walk stands, in its colour and in words. */
function tag(walk, epic) {
  const { fill, words, his } = V.look(walk, epic);
  return el("span", { className: `tag f-${fill}` }, his ? figure() : null, words + (his ? ", you guide it" : ""));
}
// ---- Explanations, behind a "?" ----

const asking = { id: null, name: null, pinned: false, leaving: null };
/** The button that explains a term. It stands beside the term, and never beside what an agent wrote. */
// @spec WORK-PAGE-050, WORK-PAGE-051
function tip(name, place = "") {
  const id = `t-${name}-${place}`, isOpen = asking.id === id;
  return el("button", { type: "button", className: "q", id, textContent: "?", "aria-label": V.TIPS[name][0], "aria-expanded": String(isOpen), "aria-describedby": isOpen ? "tip" : null,
    onclick: () => (asking.id === id && asking.pinned ? hideTip() : showTip(id, name, true)),
    onpointerenter: e => { if (e.pointerType === "mouse" && !asking.pinned) showTip(id, name, false); },
    onpointerleave: e => { if (e.pointerType === "mouse") leaveTip(); } });
}
function showTip(id, name, pinned) {
  if (asking.id !== id) hideTip();
  clearTimeout(asking.leaving);
  Object.assign(asking, { id, name, pinned });
  placeTip();
}
function hideTip() {
  const b = asking.id && $(asking.id);
  if (b) { b.setAttribute("aria-expanded", "false"); b.removeAttribute("aria-describedby"); }
  clearTimeout(asking.leaving);
  Object.assign(asking, { id: null, name: null, pinned: false });
  $("tip").hidden = true;
}
/** The pointer has left: time enough to get onto the explanation itself. */
function leaveTip() {
  if (asking.pinned) return;
  clearTimeout(asking.leaving);
  asking.leaving = setTimeout(hideTip, 250);
}
/** Put the explanation at its button, which a drawing may have moved or taken away. */
function placeTip() {
  if (!asking.id) return;
  const b = $(asking.id), box = $("tip");
  if (!b || !b.checkVisibility()) return hideTip();
  b.setAttribute("aria-expanded", "true");
  b.setAttribute("aria-describedby", "tip");
  if (box.textContent !== V.TIPS[asking.name][1]) box.textContent = V.TIPS[asking.name][1];
  box.hidden = false;
  const at = b.getBoundingClientRect(), wide = document.documentElement.clientWidth;
  box.style.left = `${scrollX + Math.max(8, Math.min(at.left, wide - box.offsetWidth - 12))}px`;
  box.style.top = `${scrollY + (at.bottom + box.offsetHeight + 12 > innerHeight && at.top > box.offsetHeight + 12 ? at.top - box.offsetHeight - 8 : at.bottom + 8)}px`;
}
$("tip").addEventListener("pointerenter", () => clearTimeout(asking.leaving));
$("tip").addEventListener("pointerleave", leaveTip);
addEventListener("keydown", e => { if (e.key === "Escape") hideTip(); });
addEventListener("pointerdown", e => { if (asking.id && !e.target.closest(".q, #tip")) hideTip(); });
addEventListener("resize", placeTip);

/** Tell the owner what came of what they did: in a strip that stays until they go on, and to a screen reader. */
// @spec WORK-PAGE-052
function say(words, good) {
  $("said").textContent = words;
  $("said").className = good && words ? "said" : "unseen";
}

const EPIC = { "needs-owner": "turn", working: "f-running", closed: "f-merged", trashed: "f-stopped", damaged: "f-failed" };
const label = (words, name, place) => el("div", { className: "label" }, el("span", { textContent: words }), name ? tip(name, place) : null);
const title = (kind, words, n, turn, name) => el(kind, {}, el("span", { className: "title", textContent: words }), n === undefined ? null : el("span", { className: `count${n && turn ? "" : " none"}`, textContent: n }), name ? tip(name) : null);
/** A decision, or another thing that is the owner's to do. */
const panel = (words, ...kids) => el("section", { className: "panel" }, label(words), el("div", { className: "in" }, ...kids));
const nextBox = (epic, walk) => { const { words, calm } = V.next(epic, walk); return el("p", { className: `next${calm ? " calm" : ""}`, textContent: words }); };
const text = value => el("p", { className: "text", textContent: value });
const link = (words, epic, walk) => el("a", { href: V.address(epic, walk), textContent: words });
const time = at => el("time", { className: "quiet", dateTime: at, title: new Date(at).toLocaleString(), textContent: V.ago(at, Date.now()) });

// ---- Asking the desk ----

async function post(action, body) {
  try {
    const r = await fetch(`/api/${action}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const got = await r.json();
    return r.ok ? { ok: true } : { ok: false, wrong: Boolean(got.wrong_password), why: got.wrong_password ? "Wrong approval password. Nothing was done." : (got.refused || ["It was refused, without a reason."]).join("\n") };
  } catch {
    return { ok: false, why: "The lab machine did not answer. Look whether it was done before you try again." };
  }
}

async function follow() {
  for (;;) {
    try {
      // After an outage it asks for the record outright: with its mark, the desk would wait for a change before it answers.
      const r = await fetch(`/api/record?mark=${S.since ? "" : S.mark}`);
      if (!r.ok) throw new Error((await r.json()).refused.join("; "));
      const { ok } = await r.json();
      const was = S.since;
      S.since = null;
      if (ok) { S.mark = ok.mark; S.view = ok.view; }
      if (ok || was) drawSoon();
      // An agent can make the record change without end. The page takes it in once a second at most.
      await new Promise(done => setTimeout(done, Math.max(0, 1000 - (Date.now() - drawn))));
    } catch (e) {
      S.since ??= new Date();
      $("away").textContent = `Lost contact with the lab machine at ${S.since.toLocaleTimeString()}. Check that the ssh command is still running on this computer. What you see may be out of date.`;
      $("away").hidden = false;
      await new Promise(done => setTimeout(done, 2000));
    }
  }
}

// ---- Fields and forms, which outlive a drawing ----

/** value: what stands in it until the owner types. lines: how many it shows. */
function field(key, label, kind, { value = "", lines, on } = {}) {
  const id = `f-${key}`, now = typed.get(key) ?? value;
  const more = { id, value: now, oninput: e => { typed.set(key, e.target.value); on?.(); } };
  const e = kind === "password" ? el("input", { ...more, type: "password", autocomplete: "off" }) : kind === "line" ? el("input", { ...more, type: "text", autocomplete: "off", spellcheck: false })
    : el("textarea", { ...more, rows: lines ?? 3, className: kind === "code" ? "mono" : "", spellcheck: kind !== "code" });
  return el("div", {}, el("div", { className: "named" }, el("label", { htmlFor: id, textContent: label }), kind === "password" && !key.startsWith("set-") ? tip("password", key) : null), e);
}

/** A button with what it needs, and tells: what it brings about, for all to see. make() gives the request's body, or a string that says what is missing.
 *  fields: arguments for field(), or what is drawn already. clears: what else the owner chose for it, by its key. */
function form(key, { words, main, fields: all = [], action, make, blocked = "", done = "", tells = "", clears = [], hint = "" }) {
  const fields = all.filter(Array.isArray), passwords = fields.filter(f => f[2] === "password").map(f => f[0]);
  const out = results.get(key);
  const send = async event => {
    event.preventDefault();
    if (busy || blocked) return;
    const body = make();
    if (typeof body === "string") { results.set(key, { why: body }); return draw(); }
    busy = key;
    results.delete(key);
    for (const p of passwords) typed.delete(p);
    draw();
    const got = await post(action, body);
    busy = null;
    if (got.ok) for (const name of [...fields.map(f => f[0]), ...clears]) typed.delete(name);
    if (!got.ok) results.set(key, got);
    began.delete(key);
    if (!got.ok) { loaded.clear(); asked.clear(); }  // the branch may have moved; what is shown is asked for anew
    say(got.ok ? done || "Done." : got.why, got.ok);
    draw();
    if (got.wrong) $(`f-${passwords[0]}`)?.focus();
  };
  return el("form", { className: "form", onsubmit: send }, tells ? el("p", { className: "tells", textContent: tells }) : null, all.map(f => Array.isArray(f) ? field(...f) : f),
    el("div", { className: "row" }, el("button", { type: "submit", id: `b-${key}`, className: main ? "main" : "", disabled: Boolean(busy || blocked), textContent: busy === key ? "One moment…" : words }),
      blocked || hint ? el("span", { className: "quiet", textContent: blocked || hint }) : null),
    out && out.why ? el("p", { className: "told text bad", textContent: out.why }) : null);
}

function fold(key, words, kids, open = false) {
  const e = el("details", { open: unfolded.get(key) ?? open }, el("summary", { textContent: words, id: `s-${key}`, className: key.startsWith("file-") ? "file" : "" }), el("div", { className: "inside" }, ...kids));
  e.addEventListener("toggle", () => { if (e.isConnected && e.open !== (unfolded.get(key) ?? open)) unfolded.set(key, e.open); });
  return e;
}

const pass = key => [`${key}-password`, "Approval password", "password"];
const given = key => typed.get(key) || "";
/** Empties a password's field when what it was being typed for is not the same any more, and says so. */
// @spec WORK-PAGE-074
function typedFor(key, subject) {
  const was = about.get(key);
  about.set(key, subject);
  if (was !== undefined && was !== subject && typed.delete(`${key}-password`)) results.set(key, { why: "This has changed while you typed your password. Look at what is new, and type it again." });
}
/** One of several, each with what it means: [[value, words, means]]. */
const choose = (key, says, ways, now, on) => el("div", { className: "ways", role: "radiogroup", "aria-label": says }, ways.map(([value, words, means]) =>
  el("label", { className: "pick" }, el("input", { type: "radio", id: `p-${key}-${value}`, name: key, checked: now === value, onchange: () => { typed.set(key, value); on?.(); draw(); } }), el("span", {}, words, means ? el("small", { textContent: means }) : null))));
const pickFrom = (key, words, list, now, name) => el("div", {}, el("div", { className: "named" }, el("label", { htmlFor: `f-${key}`, textContent: words }), name ? tip(name, key) : null),
  el("select", { id: `f-${key}`, onchange: e => { typed.set(key, e.target.value); draw(); } }, [...new Set([now, ...list.map(one => Array.isArray(one) ? one[0] : one)])].map(value => el("option", { value, selected: value === now, textContent: list.find(one => one[0] === value)?.[1] ?? value }))));
/** What a form sends, or a word to the owner when they have written nothing. */
const written = (key, body) => given(key).trim() ? body : "Write something first.";

// ---- Screens ----

function passwordForm() {
  const change = S.view.password_set, key = "set";
  const fields = [...(change ? [["set-old", "The approval password now", "password"]] : []), ["set-new", "New approval password, 8 characters or more", "password"], ["set-again", "The same once more", "password"]];
  const make = () => given("set-new") !== given("set-again") ? "The two new passwords differ." : change ? { old: given("set-old"), new: given("set-new") } : { new: given("set-new") };
  return form(key, { words: change ? "Change the approval password" : "Set the approval password", main: !change, fields, make, action: change ? "change-password" : "set-password", done: `${change ? "The approval password is changed." : "The approval password is set."} One more step before anything can run as root: on the lab machine, run: sudo lid-homelab trust` });
}

const CHIP = { approve: "turn", addendum: "f-amending", "not landed": "f-failed", question: "f-waiting", look: "f-held", failed: "f-failed", stopped: "f-stopped", quiet: "f-running", "no word": "f-failed", "cannot start": "f-failed", close: "f-merged", damaged: "f-failed", drive: "f-running", "to-apply": "f-to-apply", "rolled-back": "f-failed", broken: "f-failed" };

/** The walks of an epic in the steps in which they run, each a link in its state's colour. */
// @spec WORK-PAGE-043
function timeline(epic) {
  return el("div", { className: "tl" }, V.steps(epic.walks).map((some, i) => el("div", { className: "stage" }, some.map(w => {
    const { fill, words, his } = V.look(w, epic), says = `Step ${i + 1}: ${w.name}, ${words}${his ? ", you guide it" : ""}`;
    return el("a", { className: `seg f-${fill}${his ? " his" : ""}`, href: V.address(epic.name, w.name), title: says, "aria-label": says }, his ? figure() : null);
  }))));
}

function epicCard(epic) {
  const last = epic.events[epic.events.length - 1], yours = epic.waiting.length > 0;
  return el("article", { className: "ecard" },
    el("div", { className: "id" }, el("h3", {}, epic.damaged ? epic.name : link(epic.name, epic.name)), last ? time(last.at) : null),
    el("div", { className: "mid" }, epic.request ? el("p", { className: "asked", textContent: epic.request }) : null,
      yours ? el("ul", { className: "waits" }, epic.waiting.map(w => el("li", {}, el("div", { className: "row" }, el("span", { className: `tag chip ${CHIP[w.label] || ""}`, textContent: V.LABELS[w.label] }), w.walk ? link(w.walk, epic.name, w.label === "approve" ? null : w.walk) : null), w.text ? text(w.text) : null))) : null,
      epic.walks.length ? timeline(epic) : null, epic.walks.length && !yours ? el("p", { className: "small", textContent: V.counts(epic) }) : null),
    epic.damaged ? null : el("a", { className: `btn${yours ? " main" : ""}`, href: V.address(epic.name), textContent: "Open", "aria-label": `Open ${epic.name}` }));
}

function firstScreen() {
  const g = V.groups(S.view.epics), out = [];
  if (!S.view.password_set) {
    out.push(panel("First, choose an approval password",
      el("p", { textContent: "You type it each time you allow something. Nothing an agent asks for can start without it. It cannot be recovered, so keep it somewhere safe, and do not reuse your login password." }), passwordForm()));
  }
  const cards = (list, none) => list.length ? el("div", { className: "ecards" }, list.map(epicCard)) : el("p", { className: "quiet", textContent: none });
  if (S.view.epics.length) out.push(title("h1", "Needs you", g.yours.length, true), cards(g.yours, "Nothing waits for you."), title("h2", "Under way", g.working.length), cards(g.working, g.yours.length ? "No other work is under way." : "No work is under way."));
  else out.push(starting());
  if (g.closed.length) out.push(fold("closed", `Closed (${g.closed.length})`, [cards(g.closed)]));
  if (g.trashed.length) out.push(fold("trash", `Trash (${g.trashed.length})`, [cards(g.trashed)]));
  if (S.view.password_set) out.push(fold("password", "Change the approval password", [el("section", { className: "box" }, passwordForm())]));
  return out;
}

/** A command to copy. */
const command = (key, words) => el("div", { className: "command" }, el("code", { textContent: words }), el("button", { type: "button", id: `copy-${key}`, textContent: "Copy", onclick: async () => { await navigator.clipboard.writeText(words); say("Copied.", true); } }));

/** What somebody sees who has asked for nothing yet. */
// @spec WORK-PAGE-049
const starting = () => el("section", { className: "box" }, el("h1", { textContent: "Nothing here yet" }),
  el("p", { textContent: "An agent asks here before it changes your lab. To begin, start one on the lab machine and tell it what you want:" }), S.view.start ? command("start", S.view.start) : null,
  el("p", { textContent: "For example: \u201cBack up my photos every night. Post it to the lab page.\u201d What it posts appears here for you to read and approve." }));

const watcher = new IntersectionObserver(all => {
  let news = false;
  for (const { isIntersecting, target } of all) {
    if (!isIntersecting) continue;
    const { key, place, part } = shows.get(target);
    if (!seen.has(place)) seen.set(place, new Set());
    seen.get(place).add(part);
    news = isRead(key, place) || news;
  }
  if (news) drawSoon();
});
const shows = new WeakMap();  // an element: which part of what it is
/** Note that something has been read, once all of its parts were on the screen. Whether that is new. */
function isRead(key, place) {
  if (read.has(key) || ![...needs.get(key)].every(part => seen.get(place)?.has(part))) return false;
  read.add(key);
  return true;
}

/** Text that has to be read: cutUp() makes it, in small parts, and done() has the page note when all of them have been on the screen.
 *  key: what it is, and place: whose. What was read of another version of the same place's text counts, part by part. */
function toRead(key, place = key) {
  const made = [], parts = new Map();
  return {
    cutUp: (words, mono, under = "", tag = "p") => el(tag, { className: `text${mono ? " mono" : ""}` }, V.pieces(words).map(piece => {
      const e = el("span", { textContent: piece }), said = `${under}\n${piece}`, n = (parts.get(said) || 0) + 1;
      parts.set(said, n);
      shows.set(e, { key, place, part: `${n}\n${said}` });
      made.push(e);
      return e;
    })),
    done: () => {
      needs.set(key, new Set(made.map(e => shows.get(e).part)));
      if (made.length) isRead(key, place);
      if (!read.has(key)) made.forEach(e => watcher.observe(e));
    },
  };
}

/** A card, and above it, where changed is set, what is new on it: [what is new or null, the card]. Both have to be read. */
function cardText(epic, walk, changed = false) {
  const { cutUp, done } = toRead(V.cardKey(epic, walk), `${epic.name}/${walk.name}`), news = changed ? newOnCard(epic, walk, cutUp) : null;
  const all = el("dl", {}, V.parts(walk.card).flatMap(({ key, words, text, mono, tip: name }) => [el("dt", {}, el("span", { textContent: words }), name ? tip(name, walk.name) : null), el("dd", {}, cutUp(text, mono, key))]));
  done();
  return [news, all];
}

/** The parts that differ, each as it was and as it is. cutUp: from toRead(), since they have to be read. */
// @spec WORK-PAGE-067, WORK-PAGE-068
function differences(list, cutUp) {
  const line = (kind, sign, words, d) => el("div", { className: kind }, el("b", { textContent: sign }), cutUp(words, d.mono, `${d.key} ${sign}`));
  return el("div", { className: "differs" }, list.map(d => el("div", { className: "part" }, label(d.words),
    d.lines ? d.lines.map(([kind, words]) => line(kind, { add: "New", del: "Gone" }[kind] || "Same", words, d)) : [d.was ? line("del", "Before", d.was, d) : null, d.now ? line("add", "Now", d.now, d) : line("del", "Now", "(nothing)", d)])));
}

// ---- A draft ----

/** Says from which version of the epic the owner's own is made: the one they saw when they began. */
const since = (epic, key) => () => { if (!began.has(key)) began.set(key, epic.revision); };
/** A form that makes the next version of the epic. change(): what V.revised takes, or a word on what is missing. */
// @spec WORK-PAGE-060, WORK-PAGE-061
const revision = (epic, key, { change, ...more }) => form(key, { ...more, action: "revise", make: () => {
  const got = change();
  return typeof got === "string" ? got : { post: V.revised(epic, got), of: began.get(key) ?? epic.revision };
} });

/** A button that puts words into the form that sends the draft back, where the owner can change them. */
// @spec WORK-PAGE-080
const followUp = (epic, walk, words, id) => {
  const key = `back-${epic.name}`, there = V.added(given(key), walk, words) === given(key);
  return el("button", { type: "button", id: `follow-${epic.name}/${walk.name}-${id}`, disabled: there, textContent: there ? "In your message below" : "Have the agent see to it", onclick: () => {
    typed.set(key, V.added(given(key), walk, words));
    draw();
    const field = $(`f-${key}`);
    field?.scrollIntoView({ block: "center" });
    field?.focus({ preventScroll: true });
  } });
};

/** What was found out about a walk before the owner decides on it. */
// @spec WORK-PAGE-078
function ahead(epic, walk) {
  const got = V.ahead(walk);
  if (!got || epic.over) return [];
  return [...got.warnings.map((words, i) => el("section", { className: "box warn" }, label("Warning"), text(words), el("div", { className: "row" }, followUp(epic, walk, words, i)))),
    got.at || got.state ? panel("Tried beforehand", got.at ? el("p", { className: "quiet" }, "In a closed room, on a copy of the repo, ", time(got.at), ".") : el("p", { className: "text", textContent: got.state }),
      got.at ? el("ul", { className: "tried" }, got.checks.map(c => el("li", { className: c.off ? "off" : "" }, el("code", { textContent: c.run }), el("span", { textContent: c.words })))) : null) : null,
    got.hints.length ? fold(`hints-${epic.name}/${walk.name}`, V.count(got.hints.length, "hint for the agent", "hints for the agent"), [el("section", { className: "box" }, got.hints.map(text))]) : null];
}

/** What it asks the owner before it can be approved. */
// @spec WORK-PAGE-062
function questions(epic, walk) {
  const open = V.openQuestions(walk), key = `ask-${epic.name}/${walk.name}`, name = q => `${key}/${q.ask}`, picked = q => q.choices.find(c => c === given(`${name(q)}-pick`)) ?? "", on = since(epic, key);
  if (!open.length || epic.over) return null;
  const fields = open.flatMap(q => [text(q.ask), q.choices.length ? choose(`${name(q)}-pick`, q.ask, q.choices.map(c => [c, c]), picked(q), on) : null,
    [name(q), q.choices.length ? "Or in your own words" : "Your answer", "text", { lines: 2, on }]]).filter(Boolean);
  return panel(`${walk.name} asks you`, revision(epic, key, { words: open.length > 1 ? "Send your answers" : "Answer", main: true, fields, done: "Answered.", clears: open.map(q => `${name(q)}-pick`),
    tells: "It cannot be approved before you have answered. What you say becomes part of the plan.",
    change: () => {
      const got = V.answered(walk.card, Object.fromEntries(open.map(q => [q.ask, given(name(q)).trim() || picked(q)])));
      return got ? { cards: { [walk.name]: got } } : "Choose or write an answer first.";
    } }));
}

/** The fields to correct a card with, and what the owner has made of them. only: the parts that can be changed. */
// @spec WORK-PAGE-084
function cardFields(key, walk, on, only) {
  const now = V.fieldsOf(walk.card), names = [
    ["change", "What will change"], ["why", "Why"], ["validate", "How to tell it worked"],
    ["checks", "What has to pass: passes or fails (as it ends today), then the command", "code"], ["tryRun", "How it is tried: the command", "code"], ["tryOn", "What the try works on, and why that is safe"],
    ["scope", "Files it may change, one a line", "code"], ["merge_into", "Added to branch", "line"], ["waits_on", "Starts after these walks", "line"], ["repo", "In the repo", "line"], ["machine", "Its agent works on the machine", "line"],
    ...Object.keys(now).filter(name => name.startsWith("answer ")).map(name => [name, `Your answer to: ${name.slice(7)}`])].filter(([name]) => (!only || only.includes(name)) && (name !== "repo" || S.view.repos.length > 1) && (name !== "machine" || S.view.machines.length > 1 || now.machine !== "main"));
  const lines = words => Math.max(2, Math.min(14, words.split("\n").reduce((n, line) => n + 1 + Math.floor(line.length / 80), 0)));
  const fields = names.map(([name, words, kind]) => [`${key}/${name}`, words, kind, { value: now[name], lines: lines(now[name]), on }]);
  if (!only) fields.push(choose(`${key}/unclear`, "If something is unclear", [["ask", "If something is unclear, it stops and asks me"], ["narrow", "If something is unclear, it takes the narrower meaning and goes on"]], typed.get(`${key}/unclear`) ?? now.unclear, on));
  return { fields, clears: [`${key}/unclear`], corrected: () => V.corrected(walk.card, Object.fromEntries(Object.keys(now).map(name => [name, typed.get(`${key}/${name}`) ?? now[name]]))) };
}

function correcting(epic, walk) {
  const key = `correct-${epic.name}/${walk.name}`, { fields, clears, corrected } = cardFields(key, walk, since(epic, key)), out = `without-${epic.name}/${walk.name}`;
  return fold(key, "Correct this plan", [el("section", { className: "box" },
    revision(epic, key, { words: "Save what I corrected", fields, clears, tells: "The risk check looks at the plan again. Nothing starts before you approve it.", done: "Corrected.",
      change: () => { const got = corrected(); return typeof got === "string" ? got : Object.keys(got).length ? { cards: { [walk.name]: got } } : "You have changed nothing yet."; } })),
  el("section", { className: "box" }, revision(epic, out, { words: "Take this walk out", tells: "The epic goes on without it.", done: `${walk.name} is taken out.`, blocked: epic.walks.length === 1 ? "It is the only walk. Move the epic to the trash instead." : "", change: () => ({ without: walk.name }) }))]);
}

/** Whether the work lands walk by walk or all at once, and the way to change that while it can be. */
function landing(epic) {
  if (epic.walks.length < 2 && epic.lands === "each") return null;
  const key = `lands-${epic.name}`, now = given(key) || epic.lands;
  const ways = [["each", "Each walk by itself", "Its work is added to its repo as soon as it is done."], ["together", "All at once", "The walk done last puts the work of all together. None of it is in the repo before that."]];
  return el("section", { className: "box" }, label("How the work is added", "lands"),
    epic.settled || epic.over ? el("p", { textContent: ways.find(w => w[0] === epic.lands).slice(1).join(". ") })
      : [epic.together.length ? el("p", { className: "told", textContent: `${epic.together.join(" and ")} change the same files. Added all at once, they are built on each other and looked at as one.` }) : null, choose(key, "How the work is added", ways, now, since(epic, key)), now === epic.lands ? null : revision(epic, key, { words: "Add it this way", clears: [key], change: () => ({ lands: now }), done: "Changed." })]);
}

/** What was asked for and when it is done, and what has changed there since the owner last did something with the draft. All of it has to be read. */
// @spec WORK-PAGE-024
function askedFor(epic) {
  const { cutUp, done } = toRead(V.epicKey(epic), `${epic.name}/`);
  const all = [el("div", { className: "pair" }, el("section", { className: "box" }, label("What you asked for"), cutUp(epic.request)), el("section", { className: "box" }, label("Done when"), cutUp(epic.done, false, "done"))), sentBack(epic), newToOwner(epic, cutUp)];
  done();
  return all;
}
// @spec WORK-PAGE-067
function newToOwner(epic, cutUp) {
  if (epic.over || !epic.seen) return null;
  const list = [["request", "What you asked for"], ["done", "Done when"]].filter(([key]) => epic.seen[key] !== epic[key]).map(([key, words]) => ({ key, words, mono: false, was: epic.seen[key], now: epic[key], lines: null }));
  if (epic.seen.lands !== epic.lands) list.push({ key: "lands", words: "How the work is added", was: epic.seen.lands === "each" ? "Each walk by itself" : "All at once", now: epic.lands === "each" ? "Each walk by itself" : "All at once" });
  const gone = epic.seen.walks.filter(name => !epic.walks.some(w => w.name === name));
  if (!list.length && !gone.length) return null;
  return el("section", { className: "box warn" }, label("Changed since you last looked"), gone.length ? cutUp(`Taken out: ${gone.join(", ")}`, false, "gone") : null, list.length ? differences(list, cutUp) : null);
}
const newOnCard = (epic, walk, cutUp) => epic.over || !V.canApprove(walk) ? null
  : walk.fresh && epic.revision > 1 ? el("section", { className: "box warn" }, label("New since you last looked"))
  : walk.seen ? el("section", { className: "box warn" }, label("Changed since you last looked"), differences(V.differs(walk.seen, walk.card), cutUp)) : null;

// ---- What the owner chooses for a walk ----

/** Who drives, the kind of review and the models: [what is drawn, what is chosen]. start: what is chosen beforehand. typing: whether a password is being typed. */
// @spec WORK-PAGE-063
function chooser(epic, w, name, start, typing) {
  // Under a password that is being typed, a verdict that arrives may take the walk from an agent, and never give it to one.
  if (!typing || !offered.has(name) || start.mode === "manual") offered.set(name, start.mode);
  const mode = given(`${name}-mode`) || offered.get(name), review = given(`${name}-review`) || start.review, { offered: list } = S.view.models;
  const models = Object.fromEntries(Object.keys(V.ROLES).map(role => [role, given(`${name}-model-${role}`) || start.models[role]]));
  const ways = [["auto", "The agent works alone", `It starts by itself. When the checks find nothing, its work is ${w.over ? `put on a branch in ${V.home(w)} for you to land` : `added to ${V.home(w)} without asking you again`}.`],
    ["manual", "I guide it", `You work with the agent in its terminal, and look at the result before it ${w.over ? "is given to you to land" : "is added"}.`]];
  const why = walk => walk.review.kind === "own" ? `Proposed: the repo's own, from its skill ${walk.way.skill}` : walk.review.path ? `Proposed: ${walk.review.kind}, because of ${walk.review.path}` : `Proposed: ${walk.review.kind}`;
  return [[riskOf(w, "card"), wayOf(epic, w), choose(`${name}-mode`, `How ${w.name} is done`, ways, mode),
    // @spec WORK-PAGE-053
    V.against(w, mode) ? el("p", { className: "against", textContent: V.against(w, mode) }) : null,
    el("div", { className: "more" }, pickFrom(`${name}-review`, "Kind of review", V.kinds(w).map(kind => [kind, V.REVIEWS[kind][0]]), review, "review"), el("p", { className: "quiet", textContent: V.REVIEWS[review][1] }), el("p", { className: "small", textContent: why(w) }), w.way?.skill ? el("p", { className: "quiet", textContent: `The agent works as the repo's own skill ${w.way.skill} says.` }) : null,
      fold(`models-${name}`, `Models: ${models.driver} does the work`, [el("p", { className: "quiet" }, "lid-homelab starts the agent with the first of these. The others, and the kind of review, are what the agent is told to do. ", tip("models", name)),
        el("div", { className: "models" }, Object.entries(V.ROLES).map(([role, words]) => pickFrom(`${name}-model-${role}`, words, list, models[role])))])),
  ], V.choice(epic, w, { mode, review, models })];
}

/** What an agent asks to change on a card that is approved already. */
// @spec WORK-PAGE-064, WORK-PAGE-068, WORK-PAGE-071
function addendum(epic, walk, about) {
  const n = walk.events.findLastIndex(e => e.kind === "proposed"), byOwner = walk.events[n].by === "owner";  // which of its addenda this is
  const key = `sign-${epic.name}/${walk.name}`, id = `addendum/${epic.name}/${walk.name}/${n}`, { cutUp, done } = toRead(id);
  typedFor(key, id);
  const list = differences(V.differs(walk.card, walk.proposal.card), cutUp);
  done();
  const [drawn, choice] = chooser(epic, walk, `${key}/${n}`, { ...V.stricter(walk), models: walk.agreed.models ?? S.view.models }, given(`${key}-password`));
  return Object.assign(panel(byOwner ? "You want to change its plan" : "It asks to change its plan", text(walk.proposal.why), byOwner ? null : el("p", { className: "quiet", textContent: "Any agent in your lab can have asked for this. Judge it by what it changes." }),
    list, el("div", { className: "pickone" }, ...drawn),
    form(key, { words: "Sign the change", main: true, fields: [pass(key)], action: "sign", blocked: S.view.password_set ? read.has(id) ? "" : "Read all that changes first." : "Choose your approval password first, on the first screen.", done: "Signed. The agent goes on.",
      tells: "The agent goes on with the plan as it then is. A plan can be changed this way once.", make: () => ({ epic: epic.name, walk: walk.name, choice, password: given(`${key}-password`) }) }),
    form(`decline-${key}`, { words: "Decline it", tells: "Or leave the plan as it was. The agent is told why.", fields: [[`decline-${key}`, "Why not?"]], action: "decline", make: () => written(`decline-${key}`, { ...about, text: given(`decline-${key}`) }), done: "Declined." })), { id: "addendum" });
}

/** For a walk that has failed: change its plan, and let it go on from where it was. */
function amending(epic, walk) {
  const key = `amend-${epic.name}/${walk.name}`, { fields, clears, corrected } = cardFields(key, walk, null, ["change", "validate", "checks", "tryRun", "tryOn", "scope"]);
  return fold(key, "Change its plan, and let it go on", [el("section", { className: "box" }, form(key, { words: "Go on to sign it", clears, fields: [[`${key}-why`, "Why is this needed?"], ...fields], action: "propose", done: "Now sign the change.",
    tells: "It goes on from where it was, with all that it has done. Approving it again starts it from the beginning instead.",
    make: () => {
      const changes = corrected();
      return typeof changes === "string" ? changes : !Object.keys(changes).length ? "You have changed nothing yet." : written(`${key}-why`, { epic: epic.name, walk: walk.name, why: given(`${key}-why`), changes });
    } }))]);
}

/** The verdict on a card or a change, with its reasons. */
function riskOf(walk, about) {
  const [words, reasons] = V.risk(walk, about), low = walk.risk[about] && walk.risk[about].verdict === "auto";
  return el("div", { className: `risk ${low ? "low" : "high"}` }, el("p", {}, el("strong", { textContent: words + (reasons ? ":" : ".") }), " ", tip("risk", `${walk.name}-${about}`)), reasons ? text(reasons) : null);
}

/** What would let the agent do a walk alone, where the risk check would have the owner guide it. */
// @spec WORK-PAGE-079
function wayOf(epic, walk) {
  const got = V.way(walk);
  return got ? el("div", { className: "way" }, label("What would let the agent do it alone"), text(got[0]), got[1] ? el("div", { className: "row" }, followUp(epic, walk, got[0], "way")) : null) : null;
}

function approval(epic, walks) {
  const key = `approve-${epic.name}`, can = walks.filter(V.canApprove);
  if (!can.length || epic.over) return null;
  const together = epic.lands === "together", bound = w => can.length === 1 || together && w.state === "posted", isIn = w => bound(w) || given(`${key}/${w.name}-in`) !== "no";
  const chosen = can.filter(isIn), choices = {};
  typedFor(key, `${epic.revision} ${V.warned(can)}`);
  const set = (k, v) => () => { typed.set(k, v); draw(); };
  const picks = can.map(w => {
    const [drawn, choice] = chooser(epic, w, `${key}/${w.name}/${w.sha256}`, { mode: V.proposed(w), review: w.review.kind, models: S.view.models }, given(`${key}-password`));
    choices[w.name] = choice;
    return el("div", { className: "pickone" }, el("div", { className: "row" },
      bound(w) ? el("strong", { textContent: w.name }) : el("label", { className: "pick" }, el("input", { type: "checkbox", id: `p-${key}/${w.name}`, checked: isIn(w), onchange: set(`${key}/${w.name}-in`, isIn(w) ? "no" : "") }), w.name)), ...drawn);
  });
  const make = () => ({ epic: epic.name, of: epic.revision, password: given(`${key}-password`), walks: Object.fromEntries(chosen.map(w => [w.name, choices[w.name]])) });
  const blocked = S.view.password_set ? V.approveProblem(epic, chosen, read) : "Choose your approval password first, on the first screen.";
  return panel("Your decision", el("fieldset", { className: "picks" }, el("legend", { className: "unseen", textContent: "Walks to approve" }), picks),
    // @spec WORK-PAGE-072
    together ? el("p", { textContent: "These walks are approved together, since their work is added all at once. The walk done last puts it together: it may change the files of all of them, so the model that does its work counts for the whole. When all are done, the whole is reviewed once more." }) : null,
    el("p", {}, `Approving lets the agent start, without admin rights. Its work goes into ${[...new Set(chosen.map(w => w.over ? `a branch of its own in ${V.home(w)}` : V.home(w)))].join(" and ") || "your lab repo"} `, tip("repo"), ". Scripts that need root come back to you first."),
    form(key, { words: `Approve ${V.count(chosen.length, "walk")}`, main: true, fields: [pass(key)], action: "approve", make, blocked, done: "Approved. The agent starts by itself." }),
    form(`back-${epic.name}`, { words: "Send it back", tells: "Or have the plan changed. An agent changes it, and you see what is different.", fields: [[`back-${epic.name}`, "What should be different?"]], action: "send-back",
      make: () => written(`back-${epic.name}`, { epic: epic.name, of: epic.revision, text: given(`back-${epic.name}`) }), done: "Sent back." }));
}

/** What the owner sent back, and how it gets to an agent. */
// @spec WORK-PAGE-070
const sentBack = epic => !epic.sent_back || epic.over ? null : el("section", { className: "box warn" }, label("You sent this back"), text(epic.sent_back),
  el("p", { textContent: "The agent that posted it changes it now, if it is still there. If not, start one on the lab machine and tell it:" }), S.view.start ? command(`start-${epic.name}`, S.view.start) : null,
  command(`revise-${epic.name}`, `Change the draft ${epic.name} on the lab page as I asked there. Read it with: lid-homelab draft ${epic.name}`));

function events(list, name) {
  return el("ol", { className: "events" }, [...list].reverse().map(e => {
    const [did, said] = V.told(e, S.view.owner);
    return el("li", {}, el("div", { className: "row" }, el("span", {}, did, name && e.walk ? [": ", link(e.walk, name, e.walk)] : null), el("span", { className: "end" }, time(e.at))), said ? text(said) : null);
  }));
}

const note = (epic, walk) => {
  const key = `note-${epic.name}/${walk ? walk.name : ""}`;
  return fold(`noting-${key}`, "Add a note", [el("section", { className: "box" }, form(key, { words: "Add the note", tells: "For your own history. The agent is not told.", fields: [[key, "Your note"]], action: "note", done: "The note is in the history.",
    make: () => written(key, { epic: epic.name, walk: walk ? walk.name : null, text: given(key) }) }))]);
};

/** What each walk waits on, as boxes and arrows. here: the walk whose screen this is. */
// @spec WORK-PAGE-045
function walkGraph(epic, here) {
  // @spec WORK-PAGE-065
  const { boxes, arrows } = V.graph(epic.walks), isDraft = w => !epic.over && V.canApprove(w), draft = epic.walks.some(isDraft), frame = epic.lands === "together" ? 30 : 0;
  const W = draft ? 250 : 208, H = draft ? 156 : 72, GX = 52, GY = 18, PAD = 18 + frame / 2;
  const at = new Map(boxes.map(b => [b.walk.name, [PAD + b.column * (W + GX), PAD + frame / 2 + b.row * (H + GY)]]));
  const width = Math.max(...[...at.values()].map(p => p[0])) + W + PAD + 4, height = Math.max(...[...at.values()].map(p => p[1])) + H + PAD + 4;
  const svg = sv("svg", { width, height, viewBox: `0 0 ${width} ${height}`, role: "group", "aria-label": "The walks and what each waits on" });
  // @spec WORK-PAGE-066
  if (frame) svg.append(sv("rect", { class: "frame", x: 8, y: 8, width: width - 16, height: height - 16 }), sv("text", { class: "lands", x: 20, y: 30 }, `Added to ${epic.walks[0].card.merge_into} all at once`));
  for (const { from, to } of arrows) {
    const [x, y] = at.get(from), [u, v] = at.get(to), a = [x + W, y + H / 2], b = [u, v + H / 2], bend = Math.max(24, (b[0] - a[0]) / 2);
    svg.append(sv("path", { class: "arrow", d: `M${a[0]} ${a[1]} C${a[0] + bend} ${a[1]} ${b[0] - bend} ${b[1]} ${b[0] - 2} ${b[1]} M${b[0] - 10} ${b[1] - 5} L${b[0] - 2} ${b[1]} L${b[0] - 10} ${b[1] + 5}` }));
  }
  for (const { walk } of boxes) {
    const { fill, words, his } = V.look(walk, epic), [x, y] = at.get(walk.name), inside = sv("foreignObject", { width: W, height: H });
    inside.append(el("div", { className: "in" }, el("b", { textContent: walk.name }), words + (his ? ", you guide it" : ""), isDraft(walk) ? V.brief(walk).map(line => el("p", { textContent: line })) : null));
    const box = (sv("a", { class: `node${his ? " his" : ""}${here === walk.name ? " here" : ""}`, href: V.address(epic.name, walk.name), transform: `translate(${x} ${y})`, ...(here === walk.name ? { "aria-current": "page" } : {}) },
      sv("title", {}, `${walk.name}, ${words}`), sv("rect", { class: "under", x: 3, y: 3, width: W, height: H }), sv("rect", { class: `face f-${fill}`, width: W, height: H }), inside));
    // On the epic's own screen, a draft's box leads to its card further down.
    if (isDraft(walk) && !here) box.addEventListener("click", e => { if (e.button || e.ctrlKey || e.metaKey || e.shiftKey) return; e.preventDefault(); $(`w-${walk.name}`).scrollIntoView({ block: "start" }); });
    svg.append(box);
  }
  return el("div", { className: "graph" }, svg);
}

/** A walk's two halves: what comes next with what the owner can do, and its card. */
// @spec WORK-PAGE-044
const walkBox = (left, right, id) => el("article", { className: "walk", id }, el("div", { className: "wl" }, ...left), el("div", { className: "wr" }, ...right));

const FINAL = "A closed epic cannot be opened again, and walks that have not started never will. What is live on the machine stays, and can still be undone.";

function epicScreen(epic) {
  const back = link("\u2190 Back to all");
  back.className = "back";
  if (epic.damaged) return [back, el("h1", { textContent: epic.name }), el("p", { textContent: "This epic cannot be read, so nothing can be done with it here:" }), text(epic.damaged)];
  const walks = V.inOrder(epic.walks), over = epic.over, stuck = V.isBusy(epic) ? "Not while a walk is under way." : "";
  const act = (action, words, done, tells, blocked) => form(`${action}-${epic.name}`, { words, action, make: () => ({ epic: epic.name }), tells, blocked, done });
  // @spec WORK-PAGE-073
  const all = V.isDone(epic), stays = epic.walks.filter(w => w.gathered).map(w => w.name), left = stays.length ? ` The finished work of ${stays.join(", ")} is not on its branch yet, and will not get there.` : "";
  return [
    el("div", { className: "ehead" }, back, label("Epic", "epic"), el("div", { className: "row" }, el("h1", { textContent: epic.name }), el("span", { className: `tag ${EPIC[epic.state] || ""}`, textContent: V.STATES[epic.state][0] })),
      el("p", { className: "small" }, "Posted ", time(epic.events[0].at), ` \u00b7 ${V.counts(epic)}`)),
    askedFor(epic), landing(epic),
    all && !over ? panel("Is it done?", el("p", { textContent: "Every walk is done. If it does what you asked for, close the epic." }), act("close", "Close the epic", "Closed.", FINAL)) : null,
    title("h2", "Walks", walks.length, false, "walk"),
    walks.length > 1 || walks.some(V.canApprove) && !over ? walkGraph(epic) : null,
    walks.map(w => [w, ...cardText(epic, w, true)]).map(([w, news, card]) => walkBox([el("div", { className: "stay" }, el("div", { className: "row" }, el("h3", {}, link(w.name, epic.name, w.name)), tag(w, epic)), nextBox(epic, w))],
      [el("div", { className: "stack" }, news, fold(`card-${epic.name}/${w.name}`, "The plan", [card], V.canApprove(w) && !over), ...ahead(epic, w), V.canApprove(w) ? questions(epic, w) : null, V.canApprove(w) && !over && !w.gathered ? correcting(epic, w) : null)], `w-${w.name}`)),
    approval(epic, walks),
    fold(`events-${epic.name}`, "History", [events(epic.events, epic.name)]),
    note(epic, null),
    over === "closed" ? null : fold(`manage-${epic.name}`, over ? "Take it out of the trash" : "Close or delete", [el("section", { className: "box" },
      over ? act("restore", "Take it out of the trash", "It is back.") : null,
      !over && !all ? act("close", "Close the epic as it is", "Closed.", FINAL + left, stuck) : null,
      !over ? act("trash", "Move it to the trash", "It is in the trash.", `You can take it back out.${left}`, stuck) : null)]),
  ];
}

/** What the desk last said of a walk's changes: undefined while it is being asked. */
function lookAt(epic, walk) {
  // The branch may move without the record showing it, so what was loaded holds for one state of the record only.
  const key = `${epic.name}/${walk.name}/${walk.commit}/${walk.state === "merged" || S.mark}`;
  if (!loaded.has(key)) {
    loaded.set(key, undefined);
    fetch(`/api/changes?epic=${encodeURIComponent(epic.name)}&walk=${encodeURIComponent(walk.name)}`).then(r => r.json()).then(got => {
      for (const old of loaded.keys()) if (old !== key && old.startsWith(`${epic.name}/${walk.name}/`)) loaded.delete(old);
      loaded.set(key, got);
      drawSoon();
    }).catch(() => { loaded.delete(key); });
  }
  // While it asks again, the last answer stays on the screen.
  return loaded.get(key) ?? [...loaded].filter(([k, v]) => v && k.startsWith(`${epic.name}/${walk.name}/${walk.commit}/`)).map(([, v]) => v).pop();
}

/** What a walk's session wrote about how it was done. The first is that of the walk that is shown; those of walks that it lands are folded. */
// @spec WORK-PAGE-082
function reportOf(report, i) {
  const table = el("table", {}, el("thead", {}, el("tr", {}, ["Review", "Model", "Found", "Mended"].map(words => el("th", { textContent: words })))), el("tbody", {}, report.reviews.map(row => el("tr", {}, row.map(cell => el("td", { textContent: cell }))))));
  const at = report.reviews.length ? report.parts.findIndex(([head]) => head === "Reviews") : -1;
  const parts = report.parts.flatMap(([head, said], i) => !head ? [] : [el("dt", {}, el("span", { textContent: head })), el("dd", {}, i === at ? table : null, said || i !== at ? text(said) : null)]);
  const said = [el("p", { className: "quiet", textContent: "The agent wrote this about its own work. lid-homelab has checked its form and not what it says." }), ...report.parts.filter(([head]) => !head).map(([, words]) => text(words)), el("dl", {}, parts)];
  return i ? fold(`report-${report.path}`, `The report of ${report.walk}`, said) : Object.assign(panel("The agent\u2019s report", ...said), { id: "report" });
}

function changes(epic, walk, got) {
  const key = `${epic.name}/${walk.name}`;
  if (!got) return [el("p", { className: "quiet", textContent: "Reading the changes…" })];
  if (!got.ok) return [el("p", { className: "told bad text", textContent: got.refused.join("\n") })];
  const list = V.files(got.ok.text), { files, count, cut, command } = got.ok;
  return [
    ...got.ok.reports.map(reportOf),
    el("p", { className: "text mono box", id: "files", textContent: count ? files.join("\n") + (count > files.length ? `\nand ${count - files.length} more` : "") : "It changes nothing on its branch." }),
    cut ? el("div", { className: "box warn" }, el("p", { textContent: "There is more than is shown here. This command, run on the lab machine, shows all of it:" }), el("p", { className: "text mono", textContent: command })) : null,
    ...list.map(f => fold(`file-${key}/${f.name}`, `${f.name}  +${f.add} −${f.del}`, [el("div", { className: "diff" }, el("pre", {}, f.lines.map(([kind, line]) => el("span", { className: kind, textContent: line }))))], true)),
  ];
}

function acceptForm(epic, walk, got) {
  const key = `accept-${epic.name}/${walk.name}`, shown = got && got.ok, whole = `${key}-${shown ? shown.tree : ""}-whole`;
  // The branch can move while the owner reads, and the same work then does something else to it.
  const hold = `${epic.name}/${walk.name}/${walk.events.findLastIndex(e => e.kind === "held")}`, effect = shown ? V.effect(shown) : null;
  if (shown && !looked.has(hold)) looked.set(hold, effect);
  const changed = shown && looked.get(hold) !== effect, blocked = V.acceptProblem(shown, given(whole) === "yes", changed);
  const before = [...walk.events].reverse().find(e => e.kind === "held").reasons.join("\n");
  return el("div", {}, shown && shown.reasons.length && shown.reasons.join("\n") !== before ? el("div", {}, text("As the branch is now:\n" + shown.reasons.join("\n"))) : null,
    shown && shown.cut ? el("label", { className: "pick" }, el("input", { type: "checkbox", id: `whole-${epic.name}/${walk.name}`, checked: given(whole) === "yes", onchange: e => { typed.set(whole, e.target.checked ? "yes" : ""); draw(); } }), "I have looked at the rest with the command above") : null,
    changed ? el("div", { className: "told bad" }, el("p", { textContent: "The repo has changed since you opened this, and accepting would now change something else than you were shown. Look at the changes above again." }),
      el("button", { type: "button", id: `again-${epic.name}/${walk.name}`, textContent: "I have looked again", onclick: () => { looked.set(hold, effect); draw(); } })) : null,
    form(key, { words: "Accept this work", main: true, done: "Accepted.",
      tells: `${walk.over ? `Puts these changes on a branch in ${V.home(walk)}, for you to land on ${walk.card.merge_into}.` : `Adds these changes to ${walk.card.merge_into} in ${V.home(walk)}.`}${walk.lands ? " This is the work of all walks of the epic." : ""}${shown && shown.files.some(f => f.startsWith("changes/")) ? " Its scripts do not run yet. You decide that next." : ""}`, fields: [pass(key)], action: "accept", blocked,
      make: () => ({ epic: epic.name, walk: walk.name, card: walk.sha256, commit: shown.commit, tip: shown.tip, tree: shown.tree, password: given(`${key}-password`) }) }));
}

/** What the page asked for beside the record, kept until the record changes. */
function ask(what, epic, walk, still) {
  const key = `${what}/${epic.name}/${walk.name}/${still}`;
  if (!asked.has(key)) {
    asked.set(key, undefined);
    fetch(`/api/${what}?epic=${encodeURIComponent(epic.name)}&walk=${encodeURIComponent(walk.name)}`).then(r => r.json()).then(got => {
      for (const old of asked.keys()) if (old !== key && old.startsWith(`${what}/${epic.name}/${walk.name}/`)) asked.delete(old);
      asked.set(key, got);
      drawSoon();
    }).catch(() => { asked.delete(key); });
  }
  return asked.get(key) ?? [...asked].filter(([k, v]) => v && k.startsWith(`${what}/${epic.name}/${walk.name}/`)).map(([, v]) => v).pop();
}

function output(epic, walk) {
  // While it is carried out, what the scripts say is asked for every other second.
  const under = ["applying", "undoing"].includes(walk.machine), got = ask("output", epic, walk, under ? Math.floor(Date.now() / 2000) : S.mark);
  if (under) { clearTimeout(output.again); output.again = setTimeout(drawSoon, 2000); }
  if (!got || got.ok === "") return null;
  return fold(`output-${epic.name}/${walk.name}`, "What its scripts said", [el("p", { className: "text mono output", id: "output", textContent: got.ok ?? got.refused.join("\n") })], under || ["rolled-back", "broken"].includes(walk.machine));
}

/** What a merged walk does to the machine, and what the owner can do about it. */
function machine(epic, walk, about) {
  const key = `${epic.name}/${walk.name}`, got = ask("machine", epic, walk, `${S.mark}${machine.again ? Math.floor(Date.now() / 5000) : ""}`), shown = got && got.ok, state = walk.machine;
  // What stands in the way is put right outside the page, so it is asked for again and again.
  clearTimeout(machine.again);
  machine.again = shown && shown.problem ? setTimeout(drawSoon, 5000) : null;
  const reason = [...walk.events].reverse().find(e => !V.isBeside(e)).reason, out = [title("h2", "On the machine"), nextBox(epic, walk)];
  if (reason) out.push(el("section", { className: "box warn" }, text(reason), state === "broken" ? el("p", { textContent: "The machine is in a state that nobody planned. Look at what the scripts said, and put it right by hand." }) : null));
  if (got && !shown) return [...out, el("p", { className: "told bad text", textContent: got.refused.join("\n") })];
  if (!shown) return [...out, el("p", { className: "quiet", textContent: "Reading the change…" })];
  const { cutUp, done } = toRead(shown.package, `package/${key}`), block = (words, value, name, ...more) => [el("div", { className: "part" }, label(words, name), [value, ...more].map(v => el("div", { className: "script" }, cutUp(v, true, words))))];
  const open = ["to-apply", "rolled-back", "undone", "set-aside"].includes(state);
  const all = [...block("Files it changes", shown.touches.join("\n") || "It lists no files, so nothing is saved first.", "touches"),
    ...block("1. Makes the change", shown.do), ...block("2. Tests that it worked", shown.check), ...block("3. Undoes it", shown.undo.trim() ? shown.undo : "(empty: the saved files are put back, and nothing else is done)"),
    ...shown.files.flatMap(f => block("Extra file the scripts read", `${f.path}${f.program ? "\n(a program)" : ""}`, null, f.text || "(empty)"))];
  done();
  if (open) out.push(riskOf(walk, "change"));
  out.push(fold(`package-${key}`, "The scripts, which run as root", all, open), output(epic, walk));
  const aside = ["to-apply", "rolled-back", "broken"].includes(state) ? form(`aside-${key}`, { words: state === "broken" ? "I have repaired it" : "Set aside for now", tells: state === "broken" ? "" : "Leaves the machine as it is. You can apply it later.", action: "set-aside", make: () => about, done: state === "broken" ? "Noted." : "Set aside." }) : null;
  if (open) out.push(Object.assign(panel("Your decision", form(`apply-${key}`, { words: "Apply it to the machine", main: true,
    tells: "This runs the scripts above as root, with full control of this machine, right away. The files listed under \u201cFiles it changes\u201d are saved first. If a script fails, lid-homelab tries to undo the change by itself. Anything that is not on that list is not saved.", fields: [pass(`apply-${key}`)], action: "apply",
    blocked: V.applyProblem(shown, read), make: () => ({ epic: epic.name, walk: walk.name, package: shown.package, password: given(`apply-${key}-password`) }), done: "It is being applied." }), aside), { id: "apply" }));
  else if (state === "applied") out.push(fold(`undo-${key}`, "Undo it", [
    shown.changed.length ? el("div", { className: "box warn" }, el("p", { textContent: "These files have changed since. Undoing puts back what was there before the change, and whatever was changed later is lost:" }), el("p", { className: "text mono", textContent: shown.changed.join("\n") })) : null,
    form(`undo-${key}`, { words: "Undo it on the machine", tells: "Runs the undo script above as root, and puts the saved files back.", fields: [pass(`undo-${key}`)], action: "undo", blocked: V.undoProblem(shown), make: () => ({ epic: epic.name, walk: walk.name, changed: shown.changed, password: given(`undo-${key}-password`) }), done: "It is being undone." })].filter(Boolean)));
  else if (aside) out.push(aside);
  return out;
}

function walkScreen(epic, walk) {
  const key = `${epic.name}/${walk.name}`, got = walk.commit ? lookAt(epic, walk) : null, about = { epic: epic.name, walk: walk.name, seen: walk.events.length };
  const last = [...walk.events].reverse().find(e => !V.isBeside(e));
  const back = link(`\u2190 ${epic.name}`, epic.name), left = walk.machine ? [] : [nextBox(epic, walk)];
  back.className = "back";
  if (walk.state === "checking" && walk.risk.waits !== null) left.push(text(V.risk(walk, "work").filter(Boolean).join(": ") + "."));
  if (walk.state === "waiting") left.push(panel("It asks", text(last.question),
    form(`answer-${key}`, { words: "Answer", main: true, fields: [[`answer-${key}`, "Your answer"]], action: "answer", make: () => written(`answer-${key}`, { ...about, text: given(`answer-${key}`) }), done: "Answered. The agent goes on." })));
  if (walk.state === "held") left.push(el("section", { className: "box warn" }, label("Why it waits for you"), text(last.reasons.join("\n"))));
  // @spec WORK-WAYS-023, WORK-WAYS-026
  if (walk.landing) left.push(el("section", { className: "box warn", id: "landing" }, label("How it gets there"), text(walk.landing.text), walk.landing.how ? command(`land-${key}`, walk.landing.how) : null));
  if (["failed", "stopped"].includes(walk.state) && last.reason) left.push(el("section", { className: "box warn" }, text(last.reason)));
  if (walk.state === "amending" && !epic.over) left.push(addendum(epic, walk, about));
  if (walk.amendable && !epic.over) left.push(amending(epic, walk));
  if (V.canApprove(walk) && !epic.over) left.push(el("a", { className: "btn main", href: V.address(epic.name), textContent: "Go to the approval" }));
  if (V.hasSession(walk)) left.push(el("section", { className: "stack" }, label("Its session", "session"), command(key, `lid-homelab attach ${epic.name} ${walk.name}`),
    // @spec WORK-PAGE-083
    el("p", { className: "quiet", textContent: `Run this on ${(walk.card.machine ?? "main") === "main" ? "the lab machine" : `the machine ${walk.card.machine}`} to open it. All it shows comes from the agent, so never type a password there.` })));
  const decide = !["held", "to-land"].includes(walk.state) ? null : Object.assign(panel("Your decision", walk.state === "held" ? acceptForm(epic, walk, got)
    // @spec WORK-WAYS-027
    : form(`landed-${key}`, { words: "It has landed", tells: `This page sees that by itself, unless the work was changed on the way. Say so only when ${walk.card.merge_into} has it.`, action: "landed", make: () => about, done: "Noted. What waited for it goes on." }),
    form(`return-${key}`, { words: "Ask for changes", tells: "Or have it changed. The agent goes on, and hands its work in again.", fields: [[`return-${key}`, "What should be different?"]], action: "return", make: () => written(`return-${key}`, { ...about, text: given(`return-${key}`) }), done: "Sent back to the agent." })), { id: "decide" });
  const plan = [label("The plan", "plan"), cardText(epic, walk)[1]], live = ["applied", "applying", "undoing"].includes(walk.machine);
  return [
    el("div", { className: "ehead" }, back, label("Walk", "walk"), el("div", { className: "row" }, el("h1", { textContent: walk.name }), tag(walk, epic))),
    epic.walks.length > 1 ? walkGraph(epic, walk.name) : null,
    ...(walk.machine ? machine(epic, walk, about) : [walkBox(left, [el("div", { className: "stack" }, ...plan)])]),
    // Once a change waits for the owner, what was merged is the past, and is not to stand between them and it.
    walk.commit && walk.machine ? fold(`changed-${key}`, "What it changed in the repo", changes(epic, walk, got).filter(Boolean))
    : walk.commit ? el("section", { className: "stack" }, title("h2", walk.state === "merged" ? "What it changed" : "What it changes"), ...changes(epic, walk, got)) : null,
    decide,
    walk.machine ? live ? fold(`plan-${key}`, "The plan", [el("section", { className: "box" }, ...plan)]) : el("section", { className: "box" }, ...plan) : null,
    fold(`events-${key}`, "History", [events(walk.events, null)]),
    note(epic, walk),
    V.canStop(walk) ? fold(`stopping-${key}`, "Stop this walk", [el("section", { className: "box" }, form(`stop-${key}`, { words: "Stop this walk", tells: "Ends the agent\u2019s session. If you approve the walk again, it starts from the beginning.", action: "stop", make: () => ({ epic: epic.name, walk: walk.name }), done: "Stopped." }))]) : null,
  ];
}

// ---- Drawing ----

/** Draw, but not under a pointer that is down: the click would be lost with what it was on. */
function drawSoon() {
  if (pressed && Date.now() - pressed < 5000) owed = true; else draw();  // a release can go missing
}
addEventListener("pointerdown", e => { if (e.button === 0) pressed = Date.now(); });
for (const end of ["pointerup", "pointercancel", "blur"]) addEventListener(end, () => setTimeout(() => { pressed = 0; if (owed) { owed = false; draw(); } }));

function draw() {
  if (!S.view) return;
  drawn = Date.now();
  $("away").hidden = S.since === null;
  const at = V.place(location.hash), epic = S.view.epics.find(e => e.name === at.epic), walk = epic && epic.walks.find(w => w.name === at.walk);
  const focus = document.activeElement, id = focus && focus.id, range = focus && "selectionStart" in focus ? [focus.selectionStart, focus.selectionEnd] : null;
  // What the owner looks at stays where it is, whatever comes or goes above it.
  const top = scrollY, held = top > 0 ? [...$("main").querySelectorAll("[id]")].find(e => e.getBoundingClientRect().top >= 0) : null;
  const heldAt = held ? held.getBoundingClientRect().top : 0;
  watcher.disconnect();
  const lost = at.epic && (!epic || at.walk && !walk) ? [el("p", { textContent: "There is nothing by that name." })] : null;
  $("main").replaceChildren(...(lost || (walk ? walkScreen(epic, walk) : epic ? epicScreen(epic) : firstScreen())).flat().filter(Boolean));
  $("whose").textContent = `${S.view.owner}\u2019s lab`;
  placeTip();
  const kept = held && $(held.id);
  scrollTo(0, kept ? scrollY + kept.getBoundingClientRect().top - heldAt : top);
  const again = id && $(id);
  if (again && again !== document.activeElement) {
    again.focus({ preventScroll: true });
    if (range && range[0] !== null) try { again.setSelectionRange(...range); } catch { /* a kind of field without one */ }
  }
  const n = S.view.epics.reduce((sum, e) => sum + e.waiting.length, 0);
  document.title = (n ? `(${n}) ` : "") + (walk ? walk.name : epic ? epic.name : "lid-homelab");
}

addEventListener("hashchange", () => {
  for (const key of typed.keys()) if (/(password|^set-(old|new|again))$/.test(key)) typed.delete(key);
  results.clear();
  hideTip();
  say("", false);
  draw();
  scrollTo(0, 0);
});
setInterval(() => { if (!document.hidden && !busy) document.querySelectorAll("time").forEach(t => { t.textContent = V.ago(t.dateTime, Date.now()); }); }, 30000);
follow();
