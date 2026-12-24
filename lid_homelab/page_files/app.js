// The owner's page. Text of the record is only ever set as text, never as markup.
// Design: docs/intent/work/page/page-design.md
import * as V from "/view.js";

const $ = id => document.getElementById(id);
const S = { view: null, mark: "", since: null };
const typed = new Map();    // what stands in fields, by their key, so that drawing anew loses nothing
const unfolded = new Map(); // which folds are open, by their key, once the owner has touched them
const read = new Set();     // cards of which every part has been on the screen
const parts = new Map();    // card: which of its parts have been on the screen
const results = new Map();  // what came of the last try, by the form's key
const looked = new Map();   // what the owner was shown that held work would do, by walk and hold
const offered = new Map(); // the mode that was chosen beforehand, by walk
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
const tag = (state, words) => el("span", { className: `tag ${(V.STATES[state] || ["", ""])[1]}`, textContent: words || V.STATES[state][0] });
const text = value => el("p", { className: "text", textContent: value });
const link = (words, epic, walk) => el("a", { href: V.address(epic, walk), textContent: words });
const time = at => el("time", { className: "quiet", dateTime: at, title: new Date(at).toLocaleString(), textContent: V.ago(at, Date.now()) });

// ---- Asking the desk ----

async function post(action, body) {
  try {
    const r = await fetch(`/api/${action}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const got = await r.json();
    return r.ok ? { ok: true } : { ok: false, wrong: Boolean(got.wrong_password), why: (got.refused || ["The desk refused, without a reason."]).join("\n") };
  } catch {
    return { ok: false, why: "The desk did not answer. Look at the record before you try again: it may have been done." };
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
      $("away").textContent = `The desk cannot be reached since ${S.since.toLocaleTimeString()}. Is the ssh command still running? What you see may be out of date. (${e.message})`;
      $("away").hidden = false;
      await new Promise(done => setTimeout(done, 2000));
    }
  }
}

// ---- Fields and forms, which outlive a drawing ----

function field(key, label, kind) {
  const id = `f-${key}`;
  const more = { id, value: typed.get(key) || "", oninput: e => typed.set(key, e.target.value) };
  const e = kind === "password" ? el("input", { ...more, type: "password", autocomplete: "off" }) : el("textarea", more);
  return el("div", {}, el("label", { htmlFor: id, textContent: label }), e);
}

/** A button with what it needs. make() gives the request's body, or a string that says what is missing. */
function form(key, { words, main, fields = [], action, make, blocked = "", done = "" }) {
  const passwords = fields.filter(f => f[2] === "password").map(f => f[0]);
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
    if (got.ok) for (const f of fields) typed.delete(f[0]);
    results.set(key, got.ok ? { good: true, why: done } : got);
    if (!got.ok) { loaded.clear(); asked.clear(); }  // the branch may have moved; what is shown is asked for anew
    $("said").textContent = got.ok ? done || "Done." : got.why;
    draw();
    if (got.wrong) $(`f-${passwords[0]}`)?.focus();
  };
  return el("form", { className: "form", onsubmit: send }, fields.map(f => field(...f)),
    el("div", { className: "row" }, el("button", { type: "submit", id: `b-${key}`, className: main ? "main" : "", disabled: Boolean(busy || blocked), textContent: busy === key ? "One moment…" : words }),
      blocked ? el("span", { className: "quiet", textContent: blocked }) : null),
    out && out.why ? el("p", { className: `told text ${out.good ? "good" : "bad"}`, textContent: out.why }) : null);
}

function fold(key, words, kids, open = false) {
  const e = el("details", { open: unfolded.get(key) ?? open }, el("summary", { textContent: words, id: `s-${key}` }), ...kids);
  e.addEventListener("toggle", () => { if (e.isConnected && e.open !== (unfolded.get(key) ?? open)) unfolded.set(key, e.open); });
  return e;
}

const pass = key => [`${key}-password`, "Your password", "password"];
const given = key => typed.get(key) || "";

// ---- Screens ----

function passwordForm() {
  const change = S.view.password_set, key = "set";
  const fields = [...(change ? [["set-old", "The password now", "password"]] : []), ["set-new", "New password, 8 characters or more", "password"], ["set-again", "The same once more", "password"]];
  const make = () => given("set-new") !== given("set-again") ? "The two new passwords differ." : change ? { old: given("set-old"), new: given("set-new") } : { new: given("set-new") };
  return form(key, { words: change ? "Change the password" : "Set the password", main: !change, fields, make, action: change ? "change-password" : "set-password", done: change ? "The password is changed." : "The password is set." });
}

function epicCard(epic) {
  const merged = epic.walks.filter(w => w.state === "merged").length, last = epic.events[epic.events.length - 1];
  return el("article", { className: `card ${epic.waiting.length ? "yours" : ""}` },
    el("div", { className: "row" }, el("h3", {}, epic.damaged ? epic.name : link(epic.name, epic.name)),
      epic.walks.length ? el("span", { className: "quiet", textContent: `${merged} of ${V.count(epic.walks.length, "walk")} merged` }) : null,
      last ? el("span", { className: "end" }, time(last.at)) : null),
    epic.waiting.length ? el("ul", { className: "waits" }, epic.waiting.map(w => el("li", {},
      el("div", { className: "row" }, el("span", { className: `tag ${["failed", "stopped", "damaged", "cannot start", "rolled-back", "broken"].includes(w.label) ? "bad" : "yours"}`, textContent: V.LABELS[w.label] }),
        w.walk ? link(w.walk, epic.name, w.walk) : null),
      w.text ? text(w.text) : null))) : null);
}

function firstScreen() {
  const g = V.groups(S.view.epics), out = [];
  if (!S.view.password_set) {
    out.push(el("section", { className: "card yours" }, el("h2", { textContent: "First, set your password" }),
      el("p", { textContent: "Nothing an agent posts can start until you approve it with this password. It is stored nowhere and cannot be recovered, so keep it somewhere safe. Do not use your login password." }), passwordForm()));
  }
  out.push(el("h1", { textContent: "Needs you" }), ...(g.yours.length ? g.yours.map(epicCard) : [el("p", { className: "quiet", textContent: "Nothing waits for you." })]));
  out.push(el("h2", { textContent: "Under way" }), ...(g.working.length ? g.working.map(epicCard) : [el("p", { className: "quiet", textContent: "Nothing is running." })]));
  if (g.closed.length) out.push(fold("closed", `Closed (${g.closed.length})`, g.closed.map(epicCard)));
  if (g.trashed.length) out.push(fold("trash", `Trash (${g.trashed.length})`, g.trashed.map(epicCard)));
  if (S.view.password_set) out.push(fold("password", "Password", [passwordForm()]));
  return out;
}

const watcher = new IntersectionObserver(seen => {
  let news = false;
  for (const { isIntersecting, target } of seen) {
    if (!isIntersecting) continue;
    const { card, part, all } = target.dataset, had = parts.get(card) || new Set();
    parts.set(card, had.add(part));
    if (had.size === Number(all) && !read.has(card)) { read.add(card); news = true; }
  }
  if (news) drawSoon();
});

/** Text that has to be read: cutUp() makes it, in small parts, and done() has the page note when all of them have been on the screen. */
function toRead(key) {
  const made = [];
  return {
    cutUp: (words, mono) => el("p", { className: `text${mono ? " mono" : ""}` }, V.pieces(words).map(piece => { const e = el("span", { textContent: piece }); made.push(e); return e; })),
    done: () => made.forEach((e, i) => { e.dataset.card = key; e.dataset.part = i; e.dataset.all = made.length; watcher.observe(e); }),
  };
}

function cardText(epic, walk) {
  const c = walk.card, { cutUp, done } = toRead(V.cardKey(epic, walk));
  const item = (words, value, mono) => [el("dt", { textContent: words }), el("dd", {}, cutUp(value, mono))];
  const all = el("dl", {}, item("What changes", c.change), item("Why", c.why), item("How to tell that it works", c.validate),
    item("What it may change", c.scope.join("\n"), true), item("Goes into", c.merge_into, true), c.waits_on.length ? item("Waits on", c.waits_on.join(", ")) : null);
  done();
  return all;
}

/** The verdict on a card or a change, with its reasons. */
function riskOf(walk, about) {
  const [words, reasons] = V.risk(walk, about), low = walk.risk[about] && walk.risk[about].verdict === "auto";
  return el("div", { className: `risk ${low ? "low" : "high"}` }, el("p", {}, el("strong", { textContent: words + (reasons ? ":" : ".") })), reasons ? text(reasons) : null);
}

function approval(epic, walks) {
  const key = `approve-${epic.name}`, open = walks.filter(V.canApprove);
  if (!open.length || epic.over) return null;
  const isIn = w => given(`${key}/${w.name}-in`) !== "no", mode = w => {
    // Under a password that is being typed, a verdict that arrives may take the walk from an agent, and never give it to one.
    const name = `${key}/${w.name}`;
    if (!given(`${key}-password`) || !offered.has(name) || V.proposed(w) === "manual") offered.set(name, V.proposed(w));
    return given(`${name}-mode`) || offered.get(name);
  };
  const chosen = open.filter(isIn);
  const set = (k, v) => () => { typed.set(k, v); draw(); };
  const picks = open.map(w => el("div", { className: "pickone" }, el("div", { className: "row" },
    el("label", { className: "pick" }, el("input", { type: "checkbox", id: `p-${key}/${w.name}`, checked: isIn(w), onchange: set(`${key}/${w.name}-in`, isIn(w) ? "no" : "") }), w.name),
    el("span", { className: "row end", role: "radiogroup", "aria-label": `Who drives ${w.name}` }, [["auto", "an agent alone"], ["manual", "I drive it"]].map(([m, words]) =>
      el("label", { className: "pick" }, el("input", { type: "radio", id: `p-${key}/${w.name}-${m}`, name: `${key}/${w.name}`, checked: mode(w) === m, onchange: set(`${key}/${w.name}-mode`, m) }), words)))), riskOf(w, "card")));
  const make = () => ({ epic: epic.name, password: given(`${key}-password`), walks: Object.fromEntries(chosen.map(w => [w.name, { card: w.sha256, mode: mode(w), verdict: V.verdict(w) }])) });
  const blocked = S.view.password_set ? V.approveProblem(epic, chosen, read) : "Set your password first, on the first screen.";
  return el("section", { className: "card yours" }, el("h2", { textContent: "Approve" }), el("fieldset", { className: "picks" }, el("legend", { className: "unseen", textContent: "Walks to approve" }), picks),
    form(key, { words: `Approve ${V.count(chosen.length, "walk")}`, main: true, fields: [pass(key)], action: "approve", make, blocked, done: "Approved." }));
}

function events(list, name) {
  return el("ol", { className: "events" }, list.map(e => {
    const [did, said] = V.told(e, S.view.owner);
    return el("li", {}, el("div", { className: "row" }, el("span", {}, did, name && e.walk ? [": ", link(e.walk, name, e.walk)] : null), el("span", { className: "end" }, time(e.at))), said ? text(said) : null);
  }));
}

const note = (epic, walk) => {
  const key = `note-${epic.name}/${walk ? walk.name : ""}`;
  return form(key, { words: "Add the note", fields: [[key, "A note, for later"]], action: "note", make: () => ({ epic: epic.name, walk: walk ? walk.name : null, text: given(key) }) });
};

function epicScreen(epic) {
  if (epic.damaged) return [el("h1", { textContent: epic.name }), el("p", { textContent: "This epic cannot be read, so nothing can be done with it here:" }), text(epic.damaged)];
  const walks = V.inOrder(epic.walks), over = epic.over, stuck = V.isBusy(epic) ? "Not while a walk is under way." : "";
  const act = (action, words, done, blocked) => form(`${action}-${epic.name}`, { words, action, make: () => ({ epic: epic.name }), blocked, done });
  const all = V.isDone(epic);
  return [
    el("div", { className: "row" }, el("h1", { textContent: epic.name }), tag(epic.state)),
    el("section", { className: "card" }, el("dl", {}, el("dt", { textContent: "What you asked for" }), el("dd", {}, text(epic.request)), el("dt", { textContent: "Done when" }), el("dd", {}, text(epic.done)))),
    all && !over ? el("section", { className: "card yours" }, el("p", { textContent: "Every walk is done. If it does what you asked for, close the epic." }), act("close", "Close the epic", "Closed.")) : null,
    el("h2", { textContent: V.count(walks.length, "walk") + ", in the order they run" }),
    walks.map(w => el("article", { className: "card" }, el("div", { className: "row" }, el("h3", {}, link(w.name, epic.name, w.name)), tag(w.state), w.machine ? el("span", { className: `tag ${V.MACHINE[w.machine][1]}`, textContent: V.MACHINE[w.machine][0] }) : null, w.quiet ? el("span", { className: "tag yours", textContent: V.LABELS.quiet }) : null),
      w.state === "approved" && w.kept ? el("p", { className: "quiet", textContent: `Not started yet: ${w.kept}` }) : null,
      fold(`card-${epic.name}/${w.name}`, "The card", [cardText(epic, w)], V.canApprove(w) && !over))),
    approval(epic, walks),
    fold(`events-${epic.name}`, "What has happened", [events(epic.events, epic.name)]),
    fold(`manage-${epic.name}`, "Notes, closing and the trash", [note(epic, null),
      over === "trashed" ? act("restore", "Take it out of the trash", "It is back.") : null,
      !over && !all ? act("close", "Close the epic as it is", "Closed.", stuck) : null,
      !over ? act("trash", "Move it to the trash", "It is in the trash.", stuck) : null]),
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

function changes(epic, walk, got) {
  const key = `${epic.name}/${walk.name}`;
  if (!got) return [el("p", { className: "quiet", textContent: "Reading the changes…" })];
  if (!got.ok) return [el("p", { className: "told bad text", textContent: got.refused.join("\n") })];
  const list = V.files(got.ok.text), { files, count, cut, command } = got.ok;
  return [
    el("p", { className: "text mono", id: "files", textContent: count ? files.join("\n") + (count > files.length ? `\nand ${count - files.length} more` : "") : "It changes nothing on its branch." }),
    cut ? el("div", { className: "card yours" }, el("p", { textContent: "There is more than is shown here. This command, run on the lab machine, shows all of it:" }), el("p", { className: "text mono", textContent: command })) : null,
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
    changed ? el("div", { className: "told bad" }, el("p", { textContent: "The branch has moved since you opened this, and merging would now change something else than you were shown. Look at the changes above again." }),
      el("button", { type: "button", id: `again-${epic.name}/${walk.name}`, textContent: "I have looked again", onclick: () => { looked.set(hold, effect); draw(); } })) : null,
    form(key, { words: "Accept and merge", main: true, fields: [pass(key)], action: "accept", blocked,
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
  const reason = [...walk.events].reverse().find(e => !V.isBeside(e)).reason, out = [el("div", { className: "row" }, el("h2", { textContent: "On the machine" }), el("span", { className: `tag ${V.MACHINE[state][1]}`, textContent: V.MACHINE[state][0] }))];
  if (reason) out.push(el("section", { className: "card yours" }, text(reason), state === "broken" ? el("p", { textContent: "The machine is in a state that nobody planned. Look at what the scripts said, and put it right by hand." }) : null));
  if (got && !shown) return [...out, el("p", { className: "told bad text", textContent: got.refused.join("\n") })];
  if (!shown) return [...out, el("p", { className: "quiet", textContent: "Reading the change…" })];
  const { cutUp, done } = toRead(shown.package), block = (words, value) => [el("h3", { textContent: words }), el("div", { className: "script" }, cutUp(value, true))];
  const open = ["to-apply", "rolled-back", "undone", "set-aside"].includes(state);
  const all = [el("p", { textContent: "These scripts run as root, on this machine." }), ...block("What it touches", shown.touches.join("\n") || "It lists nothing that it touches, so nothing is saved first."),
    ...block("do", shown.do), ...block("check: is the result healthy?", shown.check), ...block("undo", shown.undo.trim() ? shown.undo : "(empty: the saved files are put back, and nothing else is done)"), ...shown.files.flatMap(f => [...block("It uses", `${f.path}${f.program ? "\n(a program)" : ""}`), el("div", { className: "script" }, cutUp(f.text || "(empty)", true))])];
  done();
  if (open) out.push(riskOf(walk, "change"));
  out.push(fold(`package-${key}`, "The change", all, open), output(epic, walk));
  const aside = ["to-apply", "rolled-back", "broken"].includes(state) ? form(`aside-${key}`, { words: state === "broken" ? "I have dealt with it" : "Set it aside", action: "set-aside", make: () => about, done: "Set aside." }) : null;
  if (open) out.push(el("section", { className: "card yours", id: "apply" }, el("h2", { textContent: "Your decision" }), form(`apply-${key}`, { words: "Apply it to the machine", main: true, fields: [pass(`apply-${key}`)], action: "apply",
    blocked: V.applyProblem(shown, read), make: () => ({ epic: epic.name, walk: walk.name, package: shown.package, password: given(`apply-${key}-password`) }), done: "It is being applied." }), aside));
  else if (state === "applied") out.push(fold(`undo-${key}`, "Undo it", [
    shown.changed.length ? el("div", { className: "card yours" }, el("p", { textContent: "These are not as the change left them. To undo it puts back what was there before, and takes out whatever changed them since:" }), el("p", { className: "text mono", textContent: shown.changed.join("\n") })) : null,
    form(`undo-${key}`, { words: "Undo it on the machine", fields: [pass(`undo-${key}`)], action: "undo", blocked: V.undoProblem(shown), make: () => ({ epic: epic.name, walk: walk.name, changed: shown.changed, password: given(`undo-${key}-password`) }), done: "It is being undone." })].filter(Boolean)));
  else if (aside) out.push(aside);
  return out;
}

function walkScreen(epic, walk) {
  const key = `${epic.name}/${walk.name}`, got = walk.commit ? lookAt(epic, walk) : null, about = { epic: epic.name, walk: walk.name, seen: walk.events.length };
  const last = [...walk.events].reverse().find(e => !V.isBeside(e)), command = `lid-homelab attach ${epic.name} ${walk.name}`;
  const now = [];
  if (walk.quiet) now.push(el("section", { className: "card yours" }, el("p", { textContent: "Its session has stood still for a while. It may be waiting for an answer on its screen. Attach to it to see." })));
  if (walk.state === "approved" && walk.kept) now.push(el("p", { className: "quiet", textContent: `Not started yet: ${walk.kept}` }));
  if (walk.state === "checking") now.push(el("p", { className: "quiet", textContent: "Its work is in, and is being checked." + (walk.risk.waits === null ? "" : ` ${V.risk(walk, "work").filter(Boolean).join(": ")}.`) }));
  if (walk.state === "waiting") now.push(el("section", { className: "card yours" }, el("h2", { textContent: "It asks" }), text(last.question),
    form(`answer-${key}`, { words: "Answer", main: true, fields: [[`answer-${key}`, "Your answer"]], action: "answer", make: () => ({ ...about, text: given(`answer-${key}`) }), done: "Answered." })));
  if (walk.state === "held") now.push(el("section", { className: "card yours" }, el("h2", { textContent: "Its work is held for you" }), text(last.reasons.join("\n")),
    el("p", { textContent: "Look at what it changes. Below that you accept it or return it." })));
  const decide = walk.state !== "held" ? null : el("section", { className: "card yours", id: "decide" }, el("h2", { textContent: "Your decision" }), acceptForm(epic, walk, got),
    form(`return-${key}`, { words: "Return it", fields: [[`return-${key}`, "Or say what has to change"]], action: "return", make: () => ({ ...about, text: given(`return-${key}`) }), done: "Returned." }));
  if (["failed", "stopped"].includes(walk.state) && !epic.over) now.push(el("section", { className: "card yours" }, last.reason ? text(last.reason) : null, el("p", {}, "To let it start again, approve it anew on ", link("its epic", epic.name), ".")));
  return [
    el("div", { className: "row" }, el("h1", { textContent: walk.name }), tag(walk.state)), ...now,
    walk.machine ? el("section", {}, machine(epic, walk, about)) : null,
    V.hasSession(walk) ? el("section", { className: "card" }, el("p", { textContent: "To look at its session, and type in it, run this on the lab machine. All it shows comes from the agents' account, so never type a password there." }),
      el("div", { className: "command" }, el("code", { textContent: command }), el("button", { type: "button", id: `copy-${key}`, textContent: "Copy", onclick: async e => { const b = e.target; await navigator.clipboard.writeText(command); b.textContent = "Copied"; $("said").textContent = "Copied"; } }))) : null,
    fold(`card-${key}`, "The card", [cardText(epic, walk)], true),
    // Once a change waits for the owner, what was merged is the past, and is not to stand between them and it.
    walk.commit && walk.machine ? fold(`changed-${key}`, "What it changed in the repo", changes(epic, walk, got).filter(Boolean))
    : walk.commit ? el("section", {}, el("h2", { textContent: walk.state === "merged" ? "What it changed" : "What it changes" }), ...changes(epic, walk, got)) : null,
    decide,
    el("h2", { textContent: "What has happened" }), events(walk.events, null),
    note(epic, walk),
    V.canStop(walk) ? form(`stop-${key}`, { words: "Stop this walk", action: "stop", make: () => about, done: "Stopped." }) : null,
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
  $("where").replaceChildren(...(epic ? [link(epic.name, epic.name)] : []), ...(walk ? [link(walk.name, epic.name, walk.name)] : []));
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
  draw();
  scrollTo(0, 0);
});
setInterval(() => { if (!document.hidden && !busy) document.querySelectorAll("time").forEach(t => { t.textContent = V.ago(t.dateTime, Date.now()); }); }, 30000);
follow();
