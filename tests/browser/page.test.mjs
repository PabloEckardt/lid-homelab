// The owner's page in a real browser, from the first password to a merge.
//   tests/browser/run [folder for pictures]
// It needs Chrome or Chromium, Node 22 or later, and runs in a network of its own.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createInterface } from "node:readline";
import { after, before, test } from "node:test";

const HERE = import.meta.dirname, PICTURES = process.env.PICTURES, PASSWORD = "a good password";
let lab, answers, chrome, socket, next = 0;
const calls = new Map(), logs = [];
const sleep = ms => new Promise(done => setTimeout(done, ms));

async function tell(...words) {
  lab.stdin.write(JSON.stringify(words) + "\n");
  assert.equal((await answers.next()).value, "done", words.join(" ").slice(0, 80));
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
async function type(id, words) {
  assert.ok(await run(`const e = document.getElementById(${JSON.stringify(id)}); if (!e) return false; e.focus(); return true`), `there is no field ${id}`);
  await send("Input.insertText", { text: words });
}
async function press(id) {
  await until(`document.getElementById(${JSON.stringify(id)})`, `there is no button ${id}`);
  const at = await run(`const e = document.getElementById(${JSON.stringify(id)}); e.scrollIntoView({ block: 'center' }); await new Promise(requestAnimationFrame); const f = document.getElementById(${JSON.stringify(id)}).getBoundingClientRect(); return [f.x + f.width / 2, f.y + f.height / 2]`);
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

const EVIL = "<img src=x onerror=\"window.taken=1\"><script>window.taken=1</script>";
const card = (name, more) => ({ name, waits_on: [], change: `Run the photo backup every night at 02:00. ${EVIL}`, why: "It ran once a week, and a week of photos was lost in March.",
  validate: "systemctl list-timers shows backup.timer for 02:00, and this morning's copy is on the second disk.", scope: ["services/**"], merge_into: "main", ...more });

// @spec WORK-PAGE-034, WORK-PAGE-023
test("the password comes first", async () => {
  // @spec WORK-PAGE-049
  await send("Page.navigate", { url: "http://localhost:8765/" });
  await sees("Nothing here yet");
  await sees("cd /srv/lab && sudo -u agent -H /usr/bin/claude");
  await picture("0-nothing-yet");
  await tell("post", { name: "photo-backup", request: `Back up my photos every night. ${EVIL}`, done: "Last night's photos are on the second disk.", walks: [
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
  const chosen = () => run("return ['nightly-timer', 'mail-on-failure'].map(w => document.getElementById(`p-approve-photo-backup/${w}-auto`).checked)");
  await sees("Risk check: under way.");
  // @spec WORK-PAGE-044, WORK-PAGE-045
  assert.deepEqual(await run("return [document.querySelectorAll('.graph .node').length, document.querySelectorAll('.graph .arrow').length]"), [2, 1]);
  assert.deepEqual(await run("return [...document.querySelectorAll('.next')].map(e => e.innerText)"), ["Your turn: read the plan, then approve it.", "Your turn: read the plan, then approve it."]);
  assert.deepEqual(await chosen(), [false, false]);
  await tell("unread", "Claude Code failed: Not logged in");
  await sees("Risk check: could not be done yet, so treat it as risky:");
  await sees("Not logged in");
  await run("document.getElementById('p-approve-photo-backup/mail-on-failure-auto').click()");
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
  for (let y = 0; y < 4000; y += 300) { await run(`scrollTo(0, ${y})`); await sleep(40); }
  await until("!document.getElementById('b-approve-photo-backup').disabled", "the button stays off after the cards were read");
  await run("document.getElementById('p-approve-photo-backup/mail-on-failure-manual').click()");
  await type("f-approve-photo-backup-password", "wrong password");
  await press("b-approve-photo-backup");
  await sees("Wrong approval password");
  assert.equal(await run("return document.getElementById('f-approve-photo-backup-password').value"), "");
  await type("f-approve-photo-backup-password", PASSWORD);
  await press("b-approve-photo-backup");
  await until("!document.getElementById('b-approve-photo-backup')", "it was not approved");
  await run("document.getElementById('s-events-photo-backup').click()");
  await sees("Alex approved: you guide it");
  await sees("Alex approved: agent works alone");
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
  await tell("hand_in", "photo-backup", "nightly-timer", { "services/backup.timer": "[Timer]\nOnCalendar=02:00\n\n[Install]\nWantedBy=timers.target\n", "services/.envrc": `export DISK=sdb # ${EVIL} \u202e ${"x".repeat(500)}\n`,
    "changes/photo-backup/nightly-timer/do": `# ${EVIL}\ncp services/hello.txt {TOP}/etc/backup.timer\necho copied it\nsleep 3\n${"# a line to scroll past\n".repeat(120)}`, "changes/photo-backup/nightly-timer/check": "test -s {TOP}/etc/backup.timer\n",
    "changes/photo-backup/nightly-timer/undo": "put-back || true; echo took it back\n", "changes/photo-backup/nightly-timer/change.toml": 'touches = ["{TOP}/etc/backup.timer"]\nuses = ["services/hello.txt"]\n', "services/hello.txt": "hello\n" });
  await sees("ready for your review");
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
  assert.ok(!(await shown()).includes("your lab repo has changed"));
  await tell("move", "photo-backup", "nightly-timer", "services/start.timer");
  await sees("Your lab repo has changed since you opened this");
  await sees("services/start.timer");
  assert.ok(await run("return document.getElementById('b-accept-photo-backup/nightly-timer').disabled"));
  await picture("6-moved");
  await press("again-photo-backup/nightly-timer");
  await sleep(200);
  assert.ok(!(await run("return document.getElementById('b-accept-photo-backup/nightly-timer').disabled")));
  await type("f-accept-photo-backup/nightly-timer-password", PASSWORD);
  await press("b-accept-photo-backup/nightly-timer");
  await sees("lid-homelab added the work to your lab repo");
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
