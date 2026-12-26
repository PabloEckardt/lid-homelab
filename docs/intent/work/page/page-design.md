---
parent: work
prefix: WORK-PAGE
---

# Page

## Context and Design Philosophy

The page is where the owner reads, decides and signs. It answers two questions, in this order: what waits for me, and what is going on. Everything an agent wrote is shown whole and as plain text, since the owner's yes covers what they saw.

It is served by the desk itself, so it shows the record as it is, and what the owner does there is one more change the desk makes.

## Reaching it

The page has no network port. The desk serves it on a second socket, `/run/lid-homelab/page.sock`, and the owner reaches that over ssh from the computer they sit at:

```
ssh -N -L 8765:/run/lid-homelab/page.sock alex@<machine>
```

Then they open `http://localhost:8765/`. `lid-homelab page` prints both lines with the lab's own names. The number is `page.port`, the port on the owner's computer.

ssh connects to the socket as the account that logged in, so the desk sees which account asks, as it does on its other socket. Only the owner's account is answered. On a port of the lab's own, every account on the machine could connect, the agent account among them, and answer its own questions. It could also take the port while the desk is down, and show the owner a page that asks for the password.

The same holds for a forward whose near end is on the lab machine: that port is open to the agent account too, and ssh would vouch for it. So the command is for another computer, and `lid-homelab page` says so.

## Keeping other web pages out

Any web page open in the owner's browser can send requests to `localhost`. So the desk answers a request only when:

- its `Host` is `localhost` or `127.0.0.1` with `page.port`, which stops a page that has pointed its own name at this address;
- when it changes something, its `Origin` is that same address and its content type is JSON, which a browser does not let another page send without asking first.

The page loads nothing from elsewhere and runs only its own script file (`Content-Security-Policy`), cannot be shown inside another page, and is not kept by the browser.

## What it shows

**The first screen** has *Needs you*, with a line for each thing that waits and what it is; *Under way*; and, folded, what is closed and what is in the trash. When no password is set, setting one comes first, since nothing can be approved without it. While there is no epic at all, it says instead how to ask an agent for something, with the command that starts one on this lab machine.

What waits for the owner is one of these, for a walk:

| Label | When |
|---|---|
| *approve* | It is `posted` |
| *question* | It is `waiting`; the question is shown |
| *look* | Its work is `held`; the reasons are shown |
| *failed*, *stopped* | It ended so; the reason is shown |
| *guided* | It is `running` and the owner guides it: its agent works with them, and cannot finish without them |
| *quiet* | Its session stands still (Runner) |
| *cannot start* | It is approved and something keeps it from starting that the owner has to put right: the lab repo or its branch is not there |

A merged walk whose change is *ready to apply*, *was taken back* or *needs your hands* waits too (Apply). An epic whose walks are all merged, with no such change, waits to be *closed*. A damaged epic is listed with the reason.

**An epic's card** on the first screen has the reasons it waits for the owner, and a *timeline*: one stage for each step in which its walks can run, with walks of the same step stacked, each in the colour of its state. A walk that the owner drives has a dashed edge and a figure.

**An epic** shows the request, the done condition, each walk with its state in the order they run, and what the owner can do. Where it has more than one walk, a graph shows what each waits on.

**What comes next** stands with every walk in one sentence: what the owner has to do, on a blue ground, or that there is nothing to do and why, on a plain one. It is worked out from the record alone, so nothing an agent wrote is in it but names.

**A walk** shows its card, every event with its time and who caused it, and what the owner can do. For work that has been handed in it shows what the merge would change on the branch as it is now, or did change, as `git diff` gives it, with none of the repo's or the owner's own diff programs run. That is not always what the agent's own commits changed: a merge can also take something out, or follow a file the owner has renamed. The buttons to accept and to return come below the changes, so that the way to them leads past what they are about. When the branch moves while the owner reads, and the same work would then do something else, the page says so and takes no acceptance until the owner has said that they looked again. All files are named first. Changes over 1 MiB are cut off there. The page then says so, gives the command that shows them all, and takes no acceptance until the owner has said that they looked.

**What cannot be seen is made visible.** The record refuses hidden characters in text, but a file may hold them. In changes, each is shown as its number, such as `⟨U+202E⟩`, and so are a carriage return that is not at a line's end and a space that is not the plain one. More than 40 blanks in a row are shown as their number, and marks piled on one letter are cut after the fourth. Lines wrap, so that nothing stands beyond the edge of the screen.

The page updates by itself within a second or so of a change, and not more often than once a second, since an agent can make the record change without end. It does not redraw under a pointer that is down. What the owner has typed or chosen stays as it is meanwhile, and what they are looking at stays in its place. If the desk cannot be reached, it says so, and since when.

Times are shown in the time zone of the owner's browser.

## What the owner can do

| Action | Where | Password |
|---|---|---|
| Approve walks, each as `auto` or `manual` | An epic | yes |
| Accept held work | A walk | yes |
| Answer a question; return held work with a reason | A walk | no |
| Stop a walk | A walk | no |
| Copy the command that attaches to a session | A walk | no |
| Write a note | An epic, a walk | no |
| Close, trash, restore | An epic | no |
| Set the password, change it | The first screen | yes |

**On the machine.** Where a merged walk ships a change, its screen shows that change, what became of it and what can be done about it, above all else, with what was merged folded away: `docs/intent/apply/apply-design.md` § On the page.

**Approving.** Every walk that can be approved is listed with the verdict on its card and the reasons, and with its mode, and can be left out. The verdict's mode is chosen beforehand, and `manual` while there is no verdict. The owner may choose the other one, and what they sign names the verdict they were shown (Risk). The button names how many walks it approves. While any part of a card has not been on the screen, the button says to read it first. Going to the end of a long card is not enough: an approval of what was never opened is no approval.

**An action is about what was shown.** Each sends what the owner had in front of them: the card's SHA-256, the held commit with the merge that was shown, or how many events the walk had. When that has changed, the desk refuses, and the page shows the new state.

**The password** is sent with the one request that needs it. The page empties the field after every try, and stores it nowhere.

## In plain words

The page is for somebody who has never heard of an epic or a walk. It says what a thing is, what the owner has to do, and what a button brings about.

- **One name for one thing.** The page keeps *epic* and *walk*, since the command line, the agents and the record use them, and explains both. A state has the same words wherever it stands.
- **What a button brings about stands beside it**, always in sight: that scripts run as root, what is saved and what is not, that closing is final, that stopping starts over, what an agent may do alone. When the owner's choice goes against the risk check, the page says so there.
- **A term is explained behind a "?"** beside it, in one or two short sentences. Nothing that matters for a decision is only there. The "?" is a button: a pointer opens it by resting on it, a click or a tap keeps it open, Escape or a click elsewhere closes it. A screen reader hears the question it answers and then the explanation. One is open at a time, and it stays open when the page is drawn anew. There is none beside a button, whose own words have to do.
- **What came of an action** is said in a strip at the top of the screen, until the owner goes on.

## How it looks

Hard black edges, flat colours and small offset shadows, so that what is a box, what is a button and what is a state can be told apart at a glance. A colour means a state and nothing else; blue is for what the owner can or has to do. The state is always there in words as well. A panel with a black head is a decision: it takes a password or an answer.

There is one scheme, a light one, in every browser: the colours of the states are chosen on it, and dark text on them can be read. Three typefaces come with the package, under the SIL Open Font License, and none is loaded from elsewhere. Scripts and changes are set without ligatures, which would show two characters as one sign.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| How it is reached | ssh to a socket | A port on the loopback address; a port on the network with a certificate and a login | The first is open to the agent account. The second is a login page to defend, on a machine that may face the internet. ssh is already there. |
| Reading needs the password | No | A login | ssh is the login. |
| Remembering the password | No | For some minutes, in the page | A forgotten open tab could then approve. |
| *Epic* and *walk* on the page | Kept, and explained | Plainer words on the page alone | The owner would have to translate between the page, the command line and what agents say. |
| Explaining a term | A button that opens a short text | The browser's own `title`; a help page | A `title` cannot be reached by touch or keyboard. A help page is not where the question comes up. |
| Dark scheme | None | One that follows the browser | Every state's colour would be needed twice, and checked twice for contrast. |
| Made with | One HTML file, two scripts, one style sheet and three typefaces, by hand | A framework and a build step | An owner can read what asks for their password. |
| Live updates | A request that waits for a change | WebSocket; asking every few seconds | The desk already has waiting requests. |

## Open Questions & Future Decisions

### Deferred
1. A browser on the lab machine itself. It needs a way in that the agent account cannot use, such as an address with a secret that is good once.

## Relies on

- Who asks, waiting, and one change at a time (`desk` § Who may ask for what, § Waiting).
- What is signed and what an owner has to have seen (`approval` § What needs the password, § The statement; WORK-APPROVAL-022, WORK-APPROVAL-023).
- States and events (`record` § Events, § States).
- ssh forwards a local port to a socket (`ssh -L port:remote_socket`, OpenSSH 6.7 and later: https://man.openbsd.org/ssh), and connects to it as the account that logged in.

## References

- `docs/intent/work/work-design.md` § The line between the two accounts
