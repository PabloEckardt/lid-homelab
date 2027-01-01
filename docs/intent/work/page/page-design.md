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
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:/run/lid-homelab/page.sock alex@<machine>
```

Then they open `http://127.0.0.1:8765/`. `lid-homelab page` prints both lines with the lab's own names. The number is `page.port`, the port on the owner's computer.

The command keeps its terminal, so the owner closes the page's connection by ending it there. When the port on their computer is already in use, by another program or by an earlier run of the same command, ssh cannot listen on it. Left to itself, ssh would then warn and stay connected without the page, which looks as if it worked, and the browser reaches whatever holds the port, or nothing once that ends. `ExitOnForwardFailure=yes` makes it end at once with an error in place of that. It ends only when it can listen on none of the addresses it was given, so the command gives it one, `127.0.0.1`, and the address the owner opens is on that one too: with `localhost`, ssh would listen on `::1` as well, go on when only one of the two is taken, and leave the browser to pick between the page and the other program.

`lid-homelab page` says beside the command what such an error means: something on that computer has the port already. If it is an earlier run of this command and the address opens the page, the page is there through it. Otherwise ending that program and running the command again lets it through. That is all it says of it. The condition is there because an earlier run can also hold the port on a connection that has died, as after the computer slept.

Another number in the command would not help: the desk answers only on `page.port` (§ Keeping other web pages out). A port that stays taken on the owner's computer is a change to the lab, of `page.port` in its config, which the desk reads when it starts.

ssh connects to the socket as the account that logged in, so the desk sees which account asks, as it does on its other socket. Only the owner's account is answered. On a port of the lab's own, every account on the machine could connect, the agent account among them, and answer its own questions. It could also take the port while the desk is down, and show the owner a page that asks for the password.

The same holds for a forward whose near end is on the lab machine: that port is open to the agent account too, and ssh would vouch for it. So the command is for another computer, and `lid-homelab page` says so.

SELinux, which Fedora has on, also decides which sockets sshd may connect to: those of an account's own programs, and few of services. The page is the owner's own program, so it is run and labelled as one. systemd starts the desk in the domain of a login (`install` § What it does), and at each start the desk gives the page's socket the type `user_tmp_t`, which the sockets of a login have. If the label cannot be set, the desk says so in its log and serves the page all the same.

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
| *approve* | It is `posted`, and the owner has not sent the epic back since an agent last revised it |
| *question* | It is `waiting`; the question is shown |
| *addendum* | It is `amending`; why is shown |
| *look* | Its work is `held`; the reasons are shown |
| *failed*, *stopped* | It ended so; the reason is shown |
| *guided* | It is `running` and the owner guides it: its agent works with them, and cannot finish without them |
| *to land* | Its work is on a branch for the repo's own landing (Ways); the branch is named, with what the config says of how to land it |
| *quiet* | Its session stands still (Runner) |
| *no word* | It is running, or is approved and waits for nothing else, and nothing is heard from the machine that its card names, or that has to be updated or is not in the config any more (Runner). What the owner can do is said: see whether it is on, reaches this one and runs its service; update it; or add it again |
| *cannot start* | It is approved and something keeps it from starting that the owner has to put right: the lab repo or its branch is not there |

A merged walk whose change is *ready to apply*, *was taken back* or *needs your hands* waits too (Apply). An epic whose walks are all merged, with no such change, waits to be *closed*. One that lands together is *not landed* when two days have passed since the first work of it was gathered and it still is not on its branch. A damaged epic is listed with the reason.

**An epic's card** on the first screen has the reasons it waits for the owner, and a *timeline*: one stage for each step in which its walks can run, with walks of the same step stacked, each in the colour of its state. A walk that the owner drives has a dashed edge and a figure.

**An epic** shows the request, the done condition, each walk with its state in the order they run, and what the owner can do. A graph shows its walks and what each waits on.

**A draft is a picture.** As long as a walk can be approved, its box in the graph also says what the owner is about to decide on: who the risk check proposes should drive and the first reason, the kind of review, how many questions are open, how many warnings the preflight has, and its repo and machine where these are not the lab's own. A frame stands around walks that land together, with the branch they land on. A box leads to the walk's card further down on the same screen, where the owner answers, corrects and chooses.

**What the preflight found** stands on the card of each walk that can be approved: its warnings, how each check ended when it was tried and when that was, or that it is still being tried, and, folded, the hints for the agent. Under a `manual` verdict stands what would make it `auto`. A button beside each of the two puts the words into the form that sends the draft back, for the owner to change and send.

**What the owner has not seen** is shown on each card that revisions have changed, as the old and the new text of each part that differs from what they last left there (Record), until they approve the walk or send the epic back. The request, the done line and how the epic lands are shown in the same way. A card that is new says so, and a walk that was taken out is named.

**What comes next** stands with every walk in one sentence: what the owner has to do, on a blue ground, or that there is nothing to do and why, on a plain one. It is worked out from the record alone, so nothing an agent wrote is in it but names.

**A walk** shows its card, every event with its time and who caused it, and what the owner can do. For a walk that lands its epic, this is what the walk itself brought until it has handed in the whole. For work that has been handed in it shows what the merge would change on the branch as it is now, or did change, as `git diff` gives it, with none of the repo's or the owner's own diff programs run. That is not always what the agent's own commits changed: a merge can also take something out, or follow a file the owner has renamed. The buttons to accept and to return come below the changes, so that the way to them leads past what they are about. When the branch moves while the owner reads, and the same work would then do something else, the page says so and takes no acceptance until the owner has said that they looked again. All files are named first. Changes over 1 MiB are cut off there. The page then says so, gives the command that shows them all, and takes no acceptance until the owner has said that they looked.

**The walk's report comes before the files.** It is the page that the session leaves in the repo about how the work was done (Review), and the first thing an owner who reads no code can judge. It stands with its parts in order and its reviews as a table, under a line that says that the agent wrote it about its own work and that only its form was checked. Nothing that it says is left out, whatever its form. Where a walk lands others, their reports follow, folded, each under the name of its walk.

**What cannot be seen is made visible.** The record refuses hidden characters in text, but a file may hold them. In changes, each is shown as its number, such as `⟨U+202E⟩`, and so are a carriage return that is not at a line's end and a space that is not the plain one. More than 40 blanks in a row are shown as their number, and marks piled on one letter are cut after the fourth. Lines wrap, so that nothing stands beyond the edge of the screen.

The page updates by itself within a second or so of a change, and not more often than once a second, since an agent can make the record change without end. It does not redraw under a pointer that is down. What the owner has typed or chosen stays as it is meanwhile, and what they are looking at stays in its place. If the desk cannot be reached, it says so, and since when.

Times are shown in the time zone of the owner's browser.

## What the owner can do

| Action | Where | Password |
|---|---|---|
| Answer an open question, correct a card, take a walk out, choose how the epic lands: each a revision | A draft | no |
| Send the draft back, with what should be different | A draft | no |
| Approve walks, each with its mode, review and models | An epic | yes |
| Sign an addendum | A walk | yes |
| Decline an addendum with a reason; write one for a walk that has failed | A walk | no |
| Accept held work | A walk | yes |
| Answer a question; return held work with a reason | A walk | no |
| Stop a walk | A walk | no |
| Copy the command that attaches to a session | A walk | no |
| Write a note | An epic, a walk | no |
| Close, trash, restore | An epic | no |
| Set the password, change it | The first screen | yes |

**On the machine.** Where a merged walk ships a change, its screen shows that change, what became of it and what can be done about it, above all else, with what was merged folded away: `docs/intent/apply/apply-design.md` § On the page.

**Revising.** The owner corrects a card in a form that holds its parts as they are. What they send is a whole new post, made from the one their page shows, so a revision by an agent in between is not lost: the desk then refuses, the page shows the new one, and what the owner typed is still there.

**Sending back** leaves the draft as it is and says what should be different. The page then gives the command that starts an agent, for when the one that posted the draft is gone. The epic does not wait for the owner until an agent has revised it. They can approve it all the same.

**Approving.** Every walk that can be approved is listed with the verdict on its card and the reasons, and with its mode, and can be left out, but for the walks of an epic that lands together, which are approved together. For these the page says that whichever walk is done last may change the files of all of them, so that its agent's model is the one that counts, and that the whole is reviewed once more when all are done. A walk with an open question cannot be approved, and the page says which question. A question stands with each of its choices on a line of its own, and with its answer below them. The verdict's mode is chosen beforehand, and `manual` while there is no verdict. The owner may choose the other one, and what they sign names the verdict they were shown (Risk). With each walk stands the kind of review that is proposed and the path that decided it (Review), and, folded, the model for each role; the owner may change both. The page says that the driver's model is seen to, and that the kind of review and the other models are what the agent is told. The button names how many walks it approves. While any part of a card, of what was asked for, or of what has changed in either has not been on the screen, the button says to read it first. Going to the end of a long card is not enough: an approval of what was never opened is no approval.

**An addendum** is shown as what differs: each part of the card with its old and its new text, and for a scope the paths that come and go. Above it stands why it is needed, that any session of the lab may have proposed it, and the verdict on the card that would result. Signing works once all of what differs has been on the screen. The mode and the review that are chosen beforehand are the stricter of what was approved and what the new card would be proposed, and the models stay as they were.

**A choice is made for one card.** The mode, the review and the models that the owner picks belong to the card, or to the addendum, that they were picked for. When an agent puts another in its place, the page proposes anew.

**A password is typed for what is on the screen.** When an agent revises the epic, or proposes another addendum, while the owner types their password, the page empties the field and says that something has changed. An Enter that is already on its way then signs nothing.

**An action is about what was shown.** Each sends what the owner had in front of them: the SHA-256 of the card and of what was asked, how the epic lands, the held commit with the merge that was shown, the revision, or how many events the walk had. When that has changed, the desk refuses, and the page shows the new state. Stopping a walk is about nothing that was shown, and is never refused for that: an agent that makes events without end could otherwise not be stopped.

**Closing or trashing an epic with gathered work** leaves that work out of the branch. The page says so beside the button. It stays in the repo under the epic's gathering ref.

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
| With SELinux on | The desk is run and labelled as the owner's own program | A rule that lets sshd connect to services; leaving it as systemd has it | A rule would hold for every service on the machine, and would be one more thing to keep in step with the system's own. Left alone, the page works on Fedora 44 only as long as its policy marks ssh sessions as permissive, which means that what it would refuse is logged and let pass. The price is that SELinux keeps fewer confined programs from the socket. The desk still answers none that does not run as the owner. |
| When the port is taken | ssh ends with an error, in its terminal, listening on `127.0.0.1` alone | ssh's default, a warning and a connection without the page; `-f` to go to the background once the port is open; `localhost`, which is both `127.0.0.1` and `::1` | The default looks as if it worked. In the background the terminal is free, but closing the connection means finding that ssh and stopping it. With two addresses, ssh goes on when only one is taken. |
| Reading needs the password | No | A login | ssh is the login. |
| Remembering the password | No | For some minutes, in the page | A forgotten open tab could then approve. |
| *Epic* and *walk* on the page | Kept, and explained | Plainer words on the page alone | The owner would have to translate between the page, the command line and what agents say. |
| Explaining a term | A button that opens a short text | The browser's own `title`; a help page | A `title` cannot be reached by touch or keyboard. A help page is not where the question comes up. |
| Correcting a draft | On the page, by the owner, as a new revision | Only through an agent; an editor for the JSON | A wrong word should not cost a session, and an owner should not have to learn a format. |
| What a revision is compared with | What the owner last left there | The one before it; the one the owner last read | A change could be hidden behind a second, smaller one. The desk does not know what was read, but it knows what the owner last acted on. |
| Dark scheme | None | One that follows the browser | Every state's colour would be needed twice, and checked twice for contrast. |
| Made with | One HTML file, two scripts, one style sheet and three typefaces, by hand | A framework and a build step | An owner can read what asks for their password. |
| Live updates | A request that waits for a change | WebSocket; asking every few seconds | The desk already has waiting requests. |

## Open Questions & Future Decisions

### Deferred
1. A browser on the lab machine itself. It needs a way in that the agent account cannot use, such as an address with a secret that is good once.

## Relies on

- Who asks, waiting, and one change at a time (`desk` § Who may ask for what, § Waiting).
- What is signed and what an owner has to have seen (`approval` § What needs the password, § The statement; WORK-APPROVAL-022, WORK-APPROVAL-023).
- Revisions and addenda (`record` § Revisions, § An addendum; WORK-RECORD-050, WORK-RECORD-060). Pinned by `tests/test_page.py`.
- The kind of review that is proposed (`review` § Which one a walk gets; WORK-REVIEW-001). Pinned by `tests/test_page.py`.
- States and events (`record` § Events, § States).
- The desk's domain with SELinux on (`install` § What it does; INSTALL-090). Pinned by `test_the_desk_runs_as_a_program_of_the_owners` in `tests/test_install.py`.
- ssh forwards a local port to a socket (`ssh -L port:remote_socket`, OpenSSH 6.7 and later: https://man.openbsd.org/ssh), and connects to it as the account that logged in.
- With `ExitOnForwardFailure=yes`, ssh ends the connection when it cannot set up a forward it was asked for, such as when it cannot listen on the local port (`ssh_config`(5): https://man.openbsd.org/ssh_config#ExitOnForwardFailure). It ends only when it can listen on none of the addresses of a forward, which OpenSSH 10.2 shows. Pinned by `test_the_command_ends_when_its_port_is_taken` in `tests/test_page.py`: it takes the options and the forward from the printed text, runs them against a throwaway sshd of the test's own account with a socket of its own, and sees that the command stays up with the port free and ends with an error within seconds while another program holds `127.0.0.1` alone on that port. It is skipped where no sshd is found in `/usr/sbin` or on the path.
- Fedora's SELinux policy lets an ssh session connect to a socket of type `user_tmp_t` that a program in the domain of a login listens on (`selinux-policy-targeted` 43.3 on Fedora 44 and 43.10 on Fedora 43, asked with `sesearch`). Not pinned: the containers of `tests/system` have no SELinux, so it takes a virtual machine.

## References

- `docs/intent/work/work-design.md` § The line between the two accounts
