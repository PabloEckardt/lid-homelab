// The owner's page in a real browser, from the first password to a merge.
//   tests/browser/run [folder for pictures]
// It needs Chrome or Chromium, Node 22 or later, and runs in a network of its own.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createInterface } from "node:readline";
import { after, before, test } from "node:test";

const HERE = import.meta.dirname, PICTURES = process.env.PICTURES, PASSWORD = "a good password";
const REPORT = readFileSync(join(HERE, "../../plugin/skills/walk/reviews.md"), "utf8").match(/```markdown\n([^]*?)\n```/)[1];
let lab, answers, chrome, socket, next = 0;
const calls = new Map(), logs = [];
const sleep = ms => new Promise(done => setTimeout(done, ms));

async function tell(...words) {
  lab.stdin.write(JSON.stringify(words) + "\n");
  const [, got] = (await answers.next()).value.match(/^done ?(.*)$/) || assert.fail(words.join(" ").slice(0, 80));
  return got ? JSON.parse(got) : undefined;
}
function send(method, params = {}) {
  const id = ++next;
  socket.send(JSON.stringify({ id, method, params }));
  return new Promise((ok, bad) => calls.set(id, { ok, bad }));
}
async function run(code) {
  const { result, exceptionDetails } = await send("Runtime.evaluate", { expression: `(async () => { ${code} })()`, awaitPromise: true, returnByValue: true });
  if (exceptionDetails) throw new Error(exceptionDetails.exception?.description || exceptionDetails.text);
  return result.value;
}
const shown = async () => (await run("return document.querySelector('main').innerText")).toLowerCase();
async function until(code, what) {
  for (let i = 0; i < 200; i++) { if (await run(`return ${code}`)) return; await sleep(50); }
  assert.fail(`${what}\n--- the page ends with ---\n${(await shown()).slice(-600)}`);
}
// Capitals on the screen may be the style's, so words are compared without regard to them.
const says = words => `(document.querySelector('main')?.innerText.toLowerCase() ?? "").includes(${JSON.stringify(words.toLowerCase())})`;
const sees = words => until(says(words), `it does not show: ${words}`);
async function type(id, words, anew = false) {
  await until(`document.getElementById(${JSON.stringify(id)})`, `there is no field ${id}`);
  assert.ok(await run(`const e = document.getElementById(${JSON.stringify(id)}); if (!e) return false; e.focus(); if (${anew}) e.select(); return true`), `there is no field ${id}`);
  await send("Input.insertText", { text: words });
}
// Where a button is once it lies still: what the page has asked for may still arrive above it.
async function place(id) {
  for (let i = 0, last; i < 100; i++) {
    const at = await run(`const e = document.getElementById(${JSON.stringify(id)}); if (!e) return null; e.scrollIntoView({ block: 'center' }); await new Promise(requestAnimationFrame); const f = e.getBoundingClientRect(), x = f.x + f.width / 2, y = f.y + f.height / 2; return e.isConnected && e.contains(document.elementFromPoint(x, y)) ? [x, y] : null`);
    if (at && String(at) === String(last)) return at;
    last = at;
    await sleep(60);
  }
  assert.fail(`the button ${id} does not lie still, or something covers it`);
}
async function press(id) {
  await until(`document.getElementById(${JSON.stringify(id)})`, `there is no button ${id}`);
  const at = await place(id);
  for (const kind of ["mousePressed", "mouseReleased"]) await send("Input.dispatchMouseEvent", { type: kind, x: at[0], y: at[1], button: "left", clickCount: 1 });
}
const go = async hash => { await run(`location.hash = ${JSON.stringify(hash)}`); await sleep(100); };
async function picture(name, width = 1100, dark = false) {
  if (!PICTURES) return;
  await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: dark ? "dark" : "light" }] });
  await send("Emulation.setDeviceMetricsOverride", { width, height: 900, deviceScaleFactor: 1, mobile: width < 500 });
  await sleep(200);
  const height = Math.min(4000, await run("return document.documentElement.scrollHeight"));
  assert.ok(await run("return document.documentElement.scrollWidth <= innerWidth"), `${name}: the page is wider than the screen`);
  const { data } = await send("Page.captureScreenshot", { captureBeyondViewport: true, clip: { x: 0, y: 0, width, height, scale: 1 } });
  writeFileSync(join(PICTURES, `${name}.png`), Buffer.from(data, "base64"));
  await send("Emulation.setDeviceMetricsOverride", { width: 1100, height: 700, deviceScaleFactor: 1, mobile: false });
  await send("Emulation.setEmulatedMedia", { features: [] });
}

before(async () => {
  lab = spawn("python3", ["-B", join(HERE, "lab.py")], { stdio: ["pipe", "pipe", "inherit"] });
  answers = createInterface({ input: lab.stdout })[Symbol.asyncIterator]();
  assert.equal((await answers.next()).value, "ready");
  chrome = spawn(process.env.CHROME, ["--headless=new", "--no-sandbox", "--disable-gpu", "--no-first-run", "--remote-debugging-port=0", `--user-data-dir=${mkdtempSync(join(tmpdir(), "chrome-"))}`, "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
  let port;
  for await (const line of createInterface({ input: chrome.stderr })) if ((port = line.match(/ws:\/\/127\.0\.0\.1:(\d+)/)?.[1])) break;
  chrome.stderr.resume();
  const page = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(t => t.type === "page");
  socket = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise(ok => socket.addEventListener("open", ok));
  socket.addEventListener("message", ({ data }) => {
    const got = JSON.parse(data);
    if (got.id) { const { ok, bad } = calls.get(got.id); calls.delete(got.id); got.error ? bad(new Error(got.error.message)) : ok(got.result); }
    if (got.method === "Runtime.exceptionThrown") logs.push(got.params.exceptionDetails.exception?.description || got.params.exceptionDetails.text);
    if (got.method === "Log.entryAdded" && got.params.entry.source === "security") logs.push(got.params.entry.text);
  });
  for (const what of ["Page", "Runtime", "Log"]) await send(`${what}.enable`);
  await send("Emulation.setDeviceMetricsOverride", { width: 1100, height: 700, deviceScaleFactor: 1, mobile: false });
});
after(() => { socket?.close(); chrome?.kill(); lab?.kill(); });

/** The id of what is chosen for a walk: it belongs to the card, or the addendum, that is on the screen. */
const pickId = (form, end) => run(`const e = [...document.querySelectorAll('[id]')].find(e => e.id.slice(2).startsWith(${JSON.stringify(form)} + "/") && e.id.endsWith(${JSON.stringify(end)})); return e ? e.id : null`);
const click = async (form, end) => run(`document.getElementById(${JSON.stringify(await pickId(form, end))}).click()`);
const readAll = async () => { for (let y = 0; y < await run("return document.documentElement.scrollHeight"); y += 300) { await run(`scrollTo(0, ${y})`); await sleep(40); } };

const EVIL = "<img src=x onerror=\"window.taken=1\"><script>window.taken=1</script>";
const card = (name, more) => ({ name, waits_on: [], change: `Run the photo backup every night at 02:00. ${EVIL}`, why: "It ran once a week, and a week of photos was lost in March.",
  validate: "systemctl list-timers shows backup.timer for 02:00, and this morning's copy is on the second disk.", scope: ["services/**"], merge_into: "main", repo: "lab", machine: "main", checks: [], try: null, unclear: "ask", questions: [], ...more });

// @spec WORK-PAGE-034, WORK-PAGE-023
test("the password comes first", async () => {
  // @spec WORK-PAGE-049
  await send("Page.navigate", { url: "http://localhost:8765/" });
  await sees("Nothing here yet");
  await sees("cd /srv/lab && sudo -u agent -H /usr/bin/claude");
  await picture("0-nothing-yet");
  await tell("post", { name: "photo-backup", request: `Back up my photos every night. ${EVIL}`, done: "Last night's photos are on the second disk.", lands: "each", walks: [
    card("nightly-timer"), card("mail-on-failure", { waits_on: ["nightly-timer"], change: "Send me a mail when a backup fails.\n\n" + "It says which disk and what went wrong.\n".repeat(45) })] });
  await send("Page.navigate", { url: "http://localhost:8765/" });
  await sees("First, choose an approval password");
  assert.ok((await shown()).startsWith("first, choose an approval password"));
  await picture("1-first-start");
  await type("f-set-new", PASSWORD);
  await type("f-set-again", "something else");
  await press("b-set");
  await sees("The two new passwords differ.");
  await run("for (const id of ['f-set-new', 'f-set-again']) { const e = document.getElementById(id); e.value = ''; e.dispatchEvent(new Event('input')); }");
  await type("f-set-new", PASSWORD);
  await type("f-set-again", PASSWORD);
  await press("b-set");
  await until(`!${says("First, choose an approval password")}`, "the password was not set");
  await sees("needs your approval");
  // @spec WORK-PAGE-052
  assert.deepEqual(await run("const e = document.getElementById('said'), f = e.getBoundingClientRect(); return [e.className, e.textContent.includes('sudo lid-homelab trust'), f.top >= 0 && f.bottom <= innerHeight && f.height > 20]"), ["said", true, true]);
  // @spec WORK-PAGE-043, WORK-PAGE-046
  assert.deepEqual(await run("return [...document.querySelectorAll('.tl .stage')].map(s => [...s.children].map(a => a.getAttribute('aria-label')))"), [["Step 1: nightly-timer, needs your approval"], ["Step 2: mail-on-failure, needs your approval"]]);
  await picture("2-needs-you");
});

// @spec WORK-PAGE-024, WORK-PAGE-022, WORK-PAGE-023, WORK-PAGE-031
test("approving takes the whole card on the screen, and the right password", async () => {
  await go("#/photo-backup");
  // @spec WORK-PAGE-040, WORK-PAGE-041
  const chosen = () => run("return ['nightly-timer', 'mail-on-failure'].map(w => document.querySelector(`[id^='p-approve-photo-backup/${w}/'][id$='-mode-auto']`).checked)");
  await sees("Risk check: under way.");
  // @spec WORK-PAGE-044, WORK-PAGE-045
  assert.deepEqual(await run("return [document.querySelectorAll('.graph .node').length, document.querySelectorAll('.graph .arrow').length]"), [2, 1]);
  assert.deepEqual(await run("return [...document.querySelectorAll('.next')].map(e => e.innerText)"), ["Your turn: read the plan, then approve it.", "Your turn: read the plan, then approve it."]);
  assert.deepEqual(await chosen(), [false, false]);
  await tell("unread", "Claude Code failed: Not logged in");
  await sees("Risk check: could not be done yet, so treat it as risky:");
  await sees("Not logged in");
  await click("approve-photo-backup/mail-on-failure", "-mode-auto");
  await type("f-approve-photo-backup-password", "half");
  await tell("read", { "nightly-timer": "low", "mail-on-failure": "high" }, `A mail could carry a password. ${EVIL}`);
  await sees("Risk check: we suggest you guide this one:");
  await sees("Risk check: low:")
  await sees("The risk check advises against letting the agent work alone here.");  // @spec WORK-PAGE-053;
  assert.deepEqual(await chosen(), [false, true], "the mode changed under a password that was being typed");
  await run("const e = document.getElementById('f-approve-photo-backup-password'); e.value = ''; e.dispatchEvent(new Event('input', { bubbles: true }))");
  await tell("event", "photo-backup", "nightly-timer", "noted", { text: "So that it is drawn anew." });
  await sleep(1200);
  assert.deepEqual(await chosen(), [true, true], "the verdict's mode is not chosen, or the owner's own choice was lost");
  await until("/Read the whole plan first: .*mail-on-failure/.test(document.querySelector('main').innerText)", "it does not say what is unread");
  assert.ok(await run("return document.getElementById('b-approve-photo-backup').disabled"));
  await picture("3-epic");
  // @spec WORK-PAGE-050, WORK-PAGE-051
  const tip = () => run("const e = document.getElementById('tip'), q = document.querySelector('.q[aria-expanded=true]'); return [e.hidden ? null : e.textContent, q ? q.id : null, q ? q.getAttribute('aria-describedby') : null]");
  const at = id => run(`const e = document.getElementById(${JSON.stringify(id)}); e.scrollIntoView({ block: 'center' }); await new Promise(requestAnimationFrame); const f = e.getBoundingClientRect(); return [f.x + f.width / 2, f.y + f.height / 2]`);
  const move = ([x, y]) => send("Input.dispatchMouseEvent", { type: "mouseMoved", x, y });
  await move(await at("t-walk-"));
  assert.deepEqual(await tip(), ["One change, made by one agent in one session.", "t-walk-", "tip"]);
  await move([5, 5]);
  await sleep(400);
  assert.deepEqual(await tip(), [null, null, null], "it stays after the pointer has left");
  await press("t-scope-nightly-timer");
  await move([5, 5]);
  await tell("event", "photo-backup", "nightly-timer", "noted", { text: "Drawn once more." });
  await sleep(1500);
  assert.equal((await tip())[1], "t-scope-nightly-timer", "a click does not keep it, or a drawing closes it");
  assert.ok(await run("const f = document.getElementById('tip').getBoundingClientRect(); return f.left >= 0 && f.right <= innerWidth && f.top >= 0 && f.bottom <= innerHeight"), "it stands beyond the edge");
  await picture("3b-explained");
  for (const type of ["keyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
  assert.equal((await tip())[0], null);
  await run("document.getElementById('t-epic-').focus()");
  for (const type of ["keyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: type === "keyDown" ? "\r" : undefined });
  assert.equal((await tip())[1], "t-epic-");
  await run("document.querySelector('h1').dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 2 }))");
  assert.equal((await tip())[0], null);
  await run("scrollTo(0, 0)");
  await sleep(100);
  await run("scrollTo(0, document.documentElement.scrollHeight)");  // the End key: the middle is never on the screen
  await sleep(300);
  assert.ok(await run("return document.getElementById('b-approve-photo-backup').disabled"), "a card counts as read of which only the ends were seen");
  await readAll();
  await until("!document.getElementById('b-approve-photo-backup').disabled", "the button stays off after the cards were read");
  await click("approve-photo-backup/mail-on-failure", "-mode-manual");
  await type("f-approve-photo-backup-password", "wrong password");
  await press("b-approve-photo-backup");
  await sees("Wrong approval password");
  assert.equal(await run("return document.getElementById('f-approve-photo-backup-password').value"), "");
  await type("f-approve-photo-backup-password", PASSWORD);
  await press("b-approve-photo-backup");
  await until("!document.getElementById('b-approve-photo-backup')", "it was not approved");
  await run("document.getElementById('s-events-photo-backup').click()");
  await sees("Alex approved: you guide it, standard review");
  await sees("Alex approved: agent works alone, standard review");
});

// @spec WORK-PAGE-030, WORK-PAGE-032, WORK-PAGE-035
test("a question arrives by itself, and what was typed stays", async () => {
  await go("#/photo-backup/nightly-timer");
  await tell("start", "photo-backup", "nightly-timer");
  await sees("lid-homelab attach photo-backup nightly-timer");
  for (const fold of ["events", "noting-note"]) await run(`document.getElementById("s-${fold}-photo-backup/nightly-timer").click()`);
  await tell("event", "photo-backup", "nightly-timer", "asked", { question: `Which disk? sda or sdb? ${EVIL}` });
  await sees("Which disk?");
  await type("f-answer-photo-backup/nightly-timer", "The second");
  await tell("event", "photo-backup", "nightly-timer", "noted", { text: "Still here." });
  await sees("Still here.");
  assert.deepEqual(await run("const e = document.activeElement; return [e.id, e.value, e.selectionStart]"), ["f-answer-photo-backup/nightly-timer", "The second", 10]);
  await send("Input.insertText", { text: ", sdb." });
  await picture("4-question");
  await go("#");
  await sees("has a question");
  await go("#/photo-backup/nightly-timer");
  await press("b-answer-photo-backup/nightly-timer");
  await sees("Alex answered");
  await sees("The second, sdb.");
  assert.equal(await run("return document.getElementById('f-answer-photo-backup/nightly-timer')"), null);
});

// @spec WORK-PAGE-037
test("a flood of changes leaves the page usable", async () => {
  await go("#/photo-backup/nightly-timer");
  await run("window.draws = 0; new MutationObserver(all => { if (all.some(m => m.target.id === 'main')) window.draws += 1; }).observe(document.getElementById('main'), { childList: true })");
  const flood = tell("flood", "photo-backup", "nightly-timer", 4);
  await sleep(1500);
  const at = await run("const e = document.getElementById('b-note-photo-backup/nightly-timer'); e.scrollIntoView({ block: 'center' }); await new Promise(requestAnimationFrame); const f = e.getBoundingClientRect(); return [f.x + 10, f.y + 10]");
  await run("window.clicks = 0; document.addEventListener('click', e => { if (e.target.id === 'b-note-photo-backup/nightly-timer') window.clicks += 1; }, true)");
  for (let i = 0; i < 5; i++) {
    await send("Input.dispatchMouseEvent", { type: "mousePressed", x: at[0], y: at[1], button: "left", clickCount: 1 });
    await sleep(250);
    await send("Input.dispatchMouseEvent", { type: "mouseReleased", x: at[0], y: at[1], button: "left", clickCount: 1 });
    await sleep(100);
  }
  const clicks = await run("return window.clicks");
  await flood;
  assert.equal(clicks, 5);
  assert.ok(await run("return window.draws") < 20, `drawn ${await run("return window.draws")} times`);
});

// @spec WORK-PAGE-030
test("a session that stands still", async () => {
  await tell("quiet", "photo-backup", "nightly-timer");
  await sees("has not moved for a while");
});

// @spec WORK-PAGE-031, WORK-PAGE-012, WORK-PAGE-038
test("held work is looked at and merged", async () => {
  // As if it landed another walk, whose report the desk gives after its own
  await run(`const real = window.fetch; window.fetch = async (...asked) => { const got = await real(...asked); if (!String(asked[0]).includes("/api/changes")) return got;
    const said = await got.json(); if (said.ok) said.ok.reports.push({ ...said.ok.reports[0], walk: "other-walk", path: "docs/walks/x/other-walk.md" }); return new Response(JSON.stringify(said), { status: got.status }); };`);
  await tell("hand_in", "photo-backup", "nightly-timer", { "services/backup.timer": "[Timer]\nOnCalendar=02:00\n\n[Install]\nWantedBy=timers.target\n", "services/.envrc": `export DISK=sdb # ${EVIL} \u202e ${"x".repeat(500)}\n`,
    "changes/photo-backup/nightly-timer/do": `# ${EVIL}\ncp services/hello.txt {TOP}/etc/backup.timer\necho copied it\nsleep 3\n${"# a line to scroll past\n".repeat(120)}`, "changes/photo-backup/nightly-timer/check": "test -s {TOP}/etc/backup.timer\n",
    "changes/photo-backup/nightly-timer/undo": "put-back || true; echo took it back\n", "changes/photo-backup/nightly-timer/change.toml": 'touches = ["{TOP}/etc/backup.timer"]\nuses = ["services/hello.txt"]\n', "services/hello.txt": "hello\n",
    "docs/walks/photo-backup/nightly-timer.md": REPORT.replace("| code | opus | nothing |", `| code | opus | ${EVIL} |`).replace("\n## Tried", "\nA third round still found one.\n\n## Tried") });
  await sees("ready for your review");
  // @spec WORK-PAGE-082
  await sees("The agent wrote this about its own work. lid-homelab has checked its form and not what it says.");
  assert.deepEqual(await run("return [...document.querySelectorAll('#report dt')].map(e => e.innerText.toLowerCase())"), ["what changed", "reviews", "tried", "decided", "left", "not checked"]);
  assert.deepEqual(await run("return [...document.querySelectorAll('#report tbody tr')].map(e => [...e.children].map(c => c.textContent))[2]"), ["code", "opus", EVIL, "0"]);
  await sees("A third round still found one.");
  assert.ok(await run("const at = e => e.getBoundingClientRect(); return [...document.querySelectorAll('#report dt')].every(e => at(e).right <= at(e.nextElementSibling).left && at(e.nextElementSibling).width > at(e).width)"), "the parts of the report do not stand beside their headings");
  assert.deepEqual(await run("const e = [...document.querySelectorAll('details')].find(e => e.textContent.includes('The report of other-walk')); return [e.open, e.querySelectorAll('tbody tr').length, document.querySelectorAll('#report').length]"), [false, 4, 1]);
  assert.ok(await run("return document.getElementById('report').getBoundingClientRect().bottom < document.getElementById('files').getBoundingClientRect().top"), "the files come before the report");
  await sees("services/.envrc");
  await sees("⟨U+202E⟩");
  assert.ok(!(await shown()).includes("has not moved for a while"));
  assert.ok(await run("const all = [...document.querySelectorAll('.diff span')]; return all.length > 0 && all.every(e => e.getBoundingClientRect().right <= innerWidth && e.scrollWidth <= e.clientWidth + 1)"), "a line of the changes runs off the screen");
  await sees("+OnCalendar=02:00");
  // @spec WORK-PAGE-047
  assert.deepEqual(await run("await document.fonts.ready; const e = getComputedStyle(document.querySelector('.diff span')); return [e.fontVariantLigatures, document.fonts.check('13px \"JetBrains Mono\"')]"), ["none", true]);
  await picture("5-held");
  assert.ok(await run("return document.getElementById('decide').getBoundingClientRect().top > [...document.querySelectorAll('.diff')].pop().getBoundingClientRect().bottom"), "the decision comes before what it is about");
  // @spec WORK-PAGE-039
  // The branch moves while the owner reads: first without a difference to this work, then with one.
  await tell("move", "photo-backup", "nightly-timer", null);
  await sees("Nothing to do with it.");
  await sleep(1500);
  assert.ok(!(await shown()).includes("the repo has changed"));
  await tell("move", "photo-backup", "nightly-timer", "services/start.timer");
  await sees("The repo has changed since you opened this");
  await sees("services/start.timer");
  assert.ok(await run("return document.getElementById('b-accept-photo-backup/nightly-timer').disabled"));
  await picture("6-moved");
  await press("again-photo-backup/nightly-timer");
  await sleep(200);
  assert.ok(!(await run("return document.getElementById('b-accept-photo-backup/nightly-timer').disabled")));
  await type("f-accept-photo-backup/nightly-timer-password", PASSWORD);
  await press("b-accept-photo-backup/nightly-timer");
  await sees("lid-homelab added the work to its repo");
  await sees("What it changed in the repo");
});

// @spec APPLY-010, APPLY-011
test("a change is read, applied to the machine and undone", async () => {
  await sees("On the machine");
  await sees("ready to apply");
  await sees("Risk check: read this one closely:");  // @spec WORK-PAGE-042
  await sees("It touches backups: ");
  assert.ok(await run("const e = document.querySelector('.risk.high'); return Boolean(e.compareDocumentPosition(document.querySelector('.script')) & Node.DOCUMENT_POSITION_FOLLOWING)"), "the verdict comes after the scripts");
  await sees("services/hello.txt");
  await sees("does not know your password yet");
  assert.ok(await run("return document.getElementById('b-apply-photo-backup/nightly-timer').disabled"));
  await tell("trust");
  await until(`!${says("does not know your password yet")}`, "it does not notice that the helper knows the password now");
  const blocked = () => run("return document.getElementById('b-apply-photo-backup/nightly-timer').disabled");
  await run("scrollTo(0, 0)");
  await sleep(200);
  await run("scrollTo(0, document.documentElement.scrollHeight)");
  await sleep(300);
  assert.ok(await blocked(), "it can be applied though the middle was never on the screen");
  await sees("Read all of it first");
  for (let y = 0; y < await run("return document.documentElement.scrollHeight"); y += 500) { await run(`scrollTo(0, ${y})`); await sleep(60); }
  await sleep(300);
  assert.ok(!(await blocked()), "it cannot be applied though all of it was read");
  await picture("8-to-apply");
  assert.ok(await run("return document.getElementById('apply').getBoundingClientRect().top < document.getElementById('s-changed-photo-backup/nightly-timer').getBoundingClientRect().top"), "the change comes after what was merged");
  await type("f-apply-photo-backup/nightly-timer-password", "not the password");
  await press("b-apply-photo-backup/nightly-timer");
  await sees("Wrong approval password");
  await type("f-apply-photo-backup/nightly-timer-password", PASSWORD);
  await press("b-apply-photo-backup/nightly-timer");
  await sees("being applied");
  await sees("copied it");  // while the script still runs
  await until(`${says("ran the scripts, and the result passed its test")}`, "it is not applied");
  await picture("9-applied");
  await run("document.querySelector('[id=\"s-undo-photo-backup/nightly-timer\"]').click()");
  await sleep(200);
  await type("f-undo-photo-backup/nightly-timer-password", PASSWORD);
  await press("b-undo-photo-backup/nightly-timer");
  await until(`${says("lid-homelab undid the change")} || ${says("needs repair by hand")}`, "it is not undone");
  assert.ok(!(await shown()).includes("needs repair by hand"));
});

// @spec WORK-PAGE-060, WORK-PAGE-061, WORK-PAGE-062, WORK-PAGE-065, WORK-PAGE-066, WORK-PAGE-067, WORK-PAGE-070, WORK-PAGE-072
test("a draft is answered, corrected, sent back and seen again", async () => {
  const music = (more, second = {}) => ({ name: "music", request: "Play my music in every room.", done: "Two rooms play the same song.", lands: "together", walks: [
    card("player", { change: "Install the player.", scope: ["services/player/**"], checks: [{ run: "test -e services/player/unit", now: "fails" }], questions: [{ ask: `Which room first? ${EVIL}`, choices: ["Kitchen", "Study"], answer: null }], ...more }),
    card("speakers", { waits_on: ["player"], change: "Add the speakers.", scope: ["services/speakers/**"], ...second })] });
  await tell("post", music());
  await go("#/music");
  await sees("Which room first?");
  await sees("Added to main all at once");
  await sees("standard review \u00b7 1 open question");
  await sees("The walk done last puts it together");
  await until("/Answer the open questions first: player/.test(document.getElementById('b-approve-music').parentElement.innerText)", "it does not say what is open");
  await picture("10-draft");
  await press("b-ask-music/player");
  await sees("Choose or write an answer first.");
  await run("[...document.querySelectorAll('input[type=radio]')].find(e => e.id.endsWith('-pick-Kitchen')).click()");
  await press("b-ask-music/player");
  await until("!document.getElementById('b-ask-music/player')", "it was not answered");
  await sees("Your answer: Kitchen");
  assert.ok(!(await shown()).includes("changed since you last looked"), "the owner's own answer is shown to them as news");
  // An agent changes the draft while the owner corrects a part of it
  await press("s-correct-music/player");
  await type("f-correct-music/player/change", " Quietly.");
  const answered = { questions: [{ ask: `Which room first? ${EVIL}`, choices: ["Kitchen", "Study"], answer: "Kitchen" }] };
  await tell("revise", music({ ...answered, scope: ["services/player/**", "docs/music.md"] }, { change: `Add the speakers, and a switch. ${EVIL}` }), 2);
  await sees("Changed since you last looked");
  assert.deepEqual(await run("return [...document.querySelectorAll('#w-player .differs .add')].map(e => e.innerText.replace(/\\s+/g, ' ').toLowerCase())"), ["new docs/music.md"]);
  await picture("11-changed");
  await press("b-correct-music/player");
  await sees("music is at revision 3, and this was made from revision 2");
  assert.equal(await run("return document.getElementById('f-correct-music/player/change').value"), "Install the player. Quietly.");
  await press("b-correct-music/player");
  await until("[...document.querySelectorAll('#w-player dd')][0].innerText === 'Install the player. Quietly.'", "it was not corrected");
  assert.ok(await run("return document.querySelector('#w-player .differs') !== null"), "what the agent changed was not seen, and is not shown any more");
  await type("f-back-music", "Leave out the switch.");
  await press("b-back-music");
  await sees("You sent this back");
  await sees("lid-homelab draft music");
  assert.ok(await run("return document.querySelector('.differs') === null"));
  await picture("12-sent-back");
  await go("#");
  assert.ok(!(await run("return document.getElementById('main').innerText.split(/under way/i)[0].includes('music')")), "a draft that was sent back still waits for the owner");
  await go("#/music");
  await run("document.getElementById('p-lands-music-each').click()");
  await press("b-lands-music");
  await until("!document.querySelector('.graph .frame')", "it still lands together");
  await tell("revise", { ...music({ ...answered, change: "Install the player. Quietly." }), lands: "each", walks: [music({ ...answered, change: "Install the player. Quietly." }).walks[0]] }, 5);
  await sees("Taken out: speakers");
});

// @spec WORK-PAGE-083, WORK-PAGE-084, WORK-RUNNER-084
test("a walk on another machine", async () => {
  await tell("post", { name: "games", request: "Tidy my games.", done: "They are in folders.", lands: "each", walks: [card("sort", { scope: ["games/**"] })] });
  await go("#/games");
  await press("s-correct-games/sort");
  assert.equal(await run("return document.getElementById('f-correct-games/sort/machine').value"), "main");
  await type("f-correct-games/sort/machine", "attic", true);
  await press("b-correct-games/sort");
  await until("/machine attic/.test(document.querySelector('.graph').textContent) && [...document.querySelectorAll('#w-sort dd')].some(e => e.innerText === 'attic')", "it does not say which machine");
  await tell("approve", "games", "sort", PASSWORD);
  await tell("silent", "attic", 200);
  await go("#");
  await sees("no word from its machine");
  await sees("Nothing has been heard from attic for more than 3 minutes.");
  await tell("start", "games", "sort");
  await go("#/games/sort");
  await sees("Your turn: Nothing has been heard from attic");
  await sees("Run this on the machine attic to open it.");
  await picture("14-another-machine");
  await tell("silent", "attic", 3);
  await sees("Nothing to do. An agent is at work on it.");
});

// @spec WORK-WAYS-023, WORK-WAYS-026, WORK-WAYS-027, WORK-WAYS-040
test("work in a repo with its own way", async () => {
  await tell("post", { name: "prices", request: "Show the price with tax.", done: "It does.", lands: "each", walks: [card("tax", { repo: "shop", scope: ["src/**"], change: "Add the tax." })] });
  await go("#/prices");
  await sees("Proposed: the repo's own, from its skill our-way");
  await sees("The agent works as the repo's own skill our-way says.");
  await sees("put on a branch in your repo shop for you to land");
  await readAll();
  await click("approve-prices/tax", "-mode-auto");
  await type("f-approve-prices-password", PASSWORD);
  await picture("15-own-way");
  await press("b-approve-prices");
  await until("!document.getElementById('b-approve-prices')", "it was not approved");
  assert.equal((await tell("approved", "prices", "tax")).review, "own");
  await tell("start", "prices", "tax");
  await tell("hand_in", "prices", "tax", { "src/price.py": "print(1.19)\n", "src/.envrc": "TAX=19\n", "docs/walks/prices/tax.md": REPORT });
  await go("#/prices/tax");  // held first, like any other work with such a file
  await type("f-accept-prices/tax-password", PASSWORD);
  await sees("Puts these changes on a branch in your repo shop, for you to land on main.");
  await press("b-accept-prices/tax");
  await sees("Your turn: land its work, the way this repo does it.");
  await go("#");
  await sees("ready for you to land");
  await go("#/prices/tax");
  await sees("make land BRANCH=lid-homelab/prices/tax");
  await sees("print(1.19)");
  await press("b-landed-prices/tax");
  await sees("main has not moved since the work was handed over");
  await picture("16-to-land");
  await tell("land", "prices", "tax");
  await sees("Nothing to do. Its work is in your repo shop.");
  await sees("print(1.19)");
  await picture("17-landed");
});

// @spec WORK-PAGE-024, WORK-PAGE-067, WORK-PAGE-074, WORK-PAGE-077
test("a plan that changes while the password is typed", async () => {
  const films = (validate, request, ...more) => ({ name: "films", request, done: "They are there.", lands: "each", walks: [card("copy", { validate, scope: ["films/**"] }), ...more] });
  await tell("post", films("Each film plays.\nNothing in /srv/films is deleted by it.", "Copy my films. Never delete one."));
  await go("#/films");
  await sees("Copy my films. Never delete one.");
  await readAll();
  await until("!document.getElementById('b-approve-films').disabled", "it cannot be approved though all of it was read");
  await click("approve-films/copy", "-mode-auto");
  assert.match(await pickId("approve-films/copy", "-mode-auto"), /[0-9a-f]{64}/, "a choice belongs to a part of the card's hash, which another card can share");
  await type("f-approve-films-password", PASSWORD);
  await tell("revise", films("Each film plays.", "Copy my films. Delete them after that.", card("sort", { scope: ["sort/**"] })), 1);
  await sees("This has changed while you typed your password. Look at what is new, and type it again.");
  assert.deepEqual(await run("return [document.getElementById('f-approve-films-password').value, document.getElementById('b-approve-films').disabled]"), ["", true]);
  assert.ok(!(await run(`return document.getElementById(${JSON.stringify(await pickId("approve-films/copy", "-mode-auto"))}).checked`)), "what was chosen for the card of before counts for the new one");
  assert.deepEqual(await run("return [...document.querySelectorAll('.differs .del, .differs .add')].map(e => e.innerText.replace(/\\s+/g, ' '))"),
    ["Before Copy my films. Never delete one.", "Now Copy my films. Delete them after that.", "Before Each film plays. Nothing in /srv/films is deleted by it.", "Now Each film plays."].map(words => words.replace(/^(\w+)/, w => w.toUpperCase())));
  await sees("New since you last looked");
  await picture("12b-changed-while-typing");
  await readAll();
  await until("!document.getElementById('b-approve-films').disabled", "it cannot be approved though what is new was read");
  await tell("trash", "films");
});

// @spec WORK-PAGE-063, WORK-PAGE-064, WORK-PAGE-068, WORK-PAGE-071
test("a review and models are chosen, and an addendum is read and signed", async () => {
  await go("#/music");
  await sees("Proposed: standard");
  await readAll();
  const pick = (id, value) => run(`const e = document.getElementById(${JSON.stringify(id)}); e.value = ${JSON.stringify(value)}; e.dispatchEvent(new Event('change'))`);
  await pick(await pickId("approve-music/player", "-review"), "precise");
  await sees("Other agents look at every step.");
  await run("document.querySelector('[id^=\"s-models-approve-music/player/\"]').click()");
  await sees("lid-homelab starts the agent with the first of these. The others, and the kind of review, are what the agent is told to do.");
  await pick(await pickId("approve-music/player", "-model-worker"), "haiku");
  await click("approve-music/player", "-mode-auto");
  await type("f-approve-music-password", PASSWORD);
  await picture("13-choices");
  await press("b-approve-music");
  await until("!document.getElementById('b-approve-music')", "it was not approved");
  assert.deepEqual(await tell("approved", "music", "player"), { mode: "auto", review: "precise", worker: "haiku" });
  await tell("start", "music", "player");
  await tell("event", "music", "player", "proposed", { why: `It has to open a port. ${EVIL}`, changes: { scope: ["services/player/**", "etc/ssh/**"], change: "Install the player and open its port.\n" + "A line to scroll past.\n".repeat(60) } });
  await go("#");
  await sees("asks to change its plan");
  await go("#/music/player");
  await sees("Any agent in your lab can have asked for this.");
  await sees("Proposed: security, because of etc/ssh/**");
  const beforehand = async () => run(`return [document.getElementById(${JSON.stringify(await pickId("sign-music/player", "-review"))}).value, document.getElementById(${JSON.stringify(await pickId("sign-music/player", "-mode-manual"))}).checked]`);
  assert.deepEqual(await beforehand(), ["security", true]);
  await run("scrollTo(0, 0)");
  assert.ok(await run("return document.getElementById('b-sign-music/player').disabled"));
  await sees("Read all that changes first.");
  await picture("14-addendum");
  await run("for (const e of document.querySelectorAll('.differs .part > div')) e.scrollTop = 0");
  for (let i = 0; i < 40; i++) {
    await run(`const e = [...document.querySelectorAll('.differs .part > div')].find(e => e.scrollHeight > e.clientHeight && e.scrollTop + e.clientHeight < e.scrollHeight - 2); if (e) { e.scrollIntoView({ block: 'center' }); e.scrollTop += 200; } else scrollBy(0, 300)`);
    await sleep(40);
  }
  await until("!document.getElementById('b-sign-music/player').disabled", "it cannot be signed though all that differs was on the screen");
  // @spec WORK-PAGE-074, WORK-PAGE-077
  // Another addendum takes its place while the password is typed: neither that nor what was chosen counts for it
  await click("sign-music/player", "-mode-auto");
  await pick(await pickId("sign-music/player", "-review"), "light");
  await type("f-sign-music/player-password", PASSWORD);
  await tell("event", "music", "player", "failed", { reason: "It gave up." });
  await tell("event", "music", "player", "proposed", { why: "It has to open a port.", changes: { scope: ["services/player/**", "etc/ssh/**", "etc/sudoers"] } });
  await sees("This has changed while you typed your password.");
  assert.equal(await run("return document.getElementById('f-sign-music/player-password').value"), "");
  assert.deepEqual(await beforehand(), ["security", true]);
  await readAll();
  await until("!document.getElementById('b-sign-music/player').disabled", "the second cannot be signed though it was read");
  await type("f-sign-music/player-password", PASSWORD);
  await press("b-sign-music/player");
  await until("!document.getElementById('b-sign-music/player')", "it was not signed");
  await sees("etc/sudoers");
  // One that failed, whose plan the owner changes
  await tell("post", { name: "lights", request: "Lights at night.", done: "They go on.", lands: "each", walks: [card("lamp", { scope: ["lamps/**"] })] });
  await tell("approve", "lights", "lamp", PASSWORD);
  await tell("start", "lights", "lamp");
  await tell("event", "lights", "lamp", "failed", { reason: "It has to change docs/lamp.md too." });
  await go("#/lights/lamp");
  await press("s-amend-lights/lamp");
  await type("f-amend-lights/lamp-why", "It may.");
  await type("f-amend-lights/lamp/scope", "\ndocs/lamp.md");
  await picture("15-amend");
  await press("b-amend-lights/lamp");
  await sees("You want to change its plan");
  await type("f-decline-sign-lights/lamp", "Not now.");
  await press("b-decline-sign-lights/lamp");
  await until("!document.getElementById('b-decline-sign-lights/lamp')", "it was not declined");
  await press("s-events-lights/lamp");
  await sees("Alex declined the change to its plan");
});

// @spec WORK-PAGE-033
test("the desk goes away and comes back", async () => {
  await tell("end");
  await until("!document.getElementById('away').hidden", "it does not say that the desk is away");
  assert.match(await run("return document.getElementById('away').innerText"), /Lost contact with the lab machine at/);
  await tell("begin");
  await until("document.getElementById('away').hidden", "it does not notice that the desk is back");
});

test("nothing of what an agent wrote ran, and nothing went wrong unseen", async () => {
  await go("#");
  await picture("6-dark", 1100, true);
  await go("#/photo-backup");
  await picture("7-phone", 390);
  assert.equal(await run("return window.taken ?? null"), null);
  assert.equal(await run("return document.querySelectorAll('main img, main script').length"), 0);
  assert.deepEqual(logs, []);
});

// @spec WORK-PAGE-078, WORK-PAGE-079, WORK-PAGE-080, WORK-PAGE-081
test("what is found out about a draft before it is approved", async () => {
  const lamps = (one, two = {}) => ({ name: "lamps", request: "Switch my lamps on at dusk.", done: "They are on at dusk.", lands: "each", walks: [
    card("timer", { change: "Add a timer.", scope: ["services/lamps/**"], checks: [{ run: "test -e services/backup.timer", now: "passes" }, { run: "test -e services/lamps", now: "fails" }], ...one }),
    card("rules", { change: "Let the timer reach the lamps.", scope: ["services/lamps/rules"], checks: [{ run: "sh tests/lamps.sh", now: "fails" }], ...two })] });
  await tell("post", lamps());
  await go("#/lamps");
  await sees(`\`sh tests/lamps.sh\` runs tests/lamps.sh, which is not in the repo`);
  await sees("light review \u00b7 1 warning".replace("light", "standard"));
  await sees("What it has to pass is being tried.");
  await sees("timer and rules change the same files. Added all at once");
  await tell("tried", [0, ""], [0, `It is there. ${EVIL}`]);
  await tell("tried", [2, "sh: tests/lamps.sh: not found"]);
  await sees("passed, as the plan says");
  await sees("passed, and the plan says that it fails today");
  await sees("failed, as the plan says");
  await sees("just now");
  // The risk check would have the owner guide one, and then says what would change that
  await tell("read", { timer: "low", rules: "high" }, "It opens a port.");
  await sees("What would let the agent do it alone is being looked for.");
  await tell("advise", "split", "Have the rules listen on this machine alone.");
  await sees("Have the rules listen on this machine alone.");
  // A new warning while the password is typed
  await readAll();
  await type("f-approve-lamps-password", PASSWORD);
  await type("f-back-lamps", "Not before six.");
  const pressed = id => press(`follow-lamps/${id}`);
  await pressed("rules-way");
  await pressed("rules-0");
  await until("document.getElementById('follow-lamps/rules-0').disabled", "it can be added twice");
  const said = await run("return document.getElementById('f-back-lamps').value");
  assert.match(said, /^Not before six\.\n\nrules: Have the rules listen on this machine alone\.\n\nrules: `sh tests\/lamps\.sh` runs /);
  assert.equal(await run("return document.getElementById('f-approve-lamps-password').value"), PASSWORD);
  assert.equal((await tell("state", "lamps")).sent_back, null, "it was sent by itself");
  await picture("13-beforehand");
  await picture("13-beforehand-narrow", 390);
  await picture("13-beforehand-dark", 1100, true);
  await tell("post", { ...lamps(), name: "bulbs", walks: [lamps().walks[0]] });
  await tell("revise", lamps({}, { scope: Array.from({ length: 13 }, (_, i) => `services/lamps/${i}`) }), 1);
  await sees("This walk is large: its scope has 13 paths.");
  await sees("This has changed while you typed your password. Look at what is new, and type it again.");
  await press("s-hints-lamps/timer");
  await sees("The walk timer of the epic bulbs changes the same files, and can be approved as well.");
  await press("b-back-lamps");
  await sees("You sent this back");
  assert.match((await tell("state", "lamps")).sent_back, /^Not before six/);
});
