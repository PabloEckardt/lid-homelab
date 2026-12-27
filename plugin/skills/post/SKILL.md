---
name: post
description: Post an epic to this lab's record, a draft that the owner reads and approves on the page before anything starts. Use when the owner asks to post an epic, to break a request into walks, or to put work on the page.
---

# Post an epic

An epic is something the owner asked for, with the walks that deliver it. A walk is one change to the lab repo, carried out by one agent session through LID. A post is a draft: it starts nothing, and it cannot be changed afterwards. The owner reads every card before approving, so write for that reader.

## Before you write

- **The lab repo comes first.** When it has no commit yet, there is no lab to change. Ask the owner to run `lid-homelab interview` as themselves, in a terminal outside of Claude Code. You cannot run it for them, and with `!` in this session it does not work either.
- **Post only when the owner has asked for this post.** You may offer; then wait. A yes to one epic is not a yes to the next.
- **Read the lab repo's design documents** that the change touches. Without that you cannot name its scope.
- **Ask the owner about what is not settled**: a choice between two designs, or how to tell that it is done. Do not settle it yourself inside a card.

## The post

A JSON object, every key required and no other accepted:

```json
{
  "name": "photo-backup",
  "request": "Back up my photos every night, I lost a week of them in March.",
  "done": "This morning's photos are on the second disk without anybody having done anything.",
  "walks": [
    {
      "name": "nightly-timer",
      "waits_on": [],
      "change": "A systemd timer runs the photo backup every night at 02:00, in place of the weekly one.",
      "why": "The weekly run loses up to a week of photos.",
      "validate": "systemd-analyze calendar accepts the timer's time, and the backup's tests pass.",
      "scope": ["services/photo-backup/**", "docs/intent/photo-backup/**"],
      "merge_into": "main"
    }
  ]
}
```

- `request` is what the owner said, in their words. Do not improve it.
- `done` is what the owner will see when the whole epic works.
- `change` is one change that can be checked by itself. If you need "and also", it is two walks.
- `why` is what goes wrong without it.
- `validate` is what somebody can run or look at. Agents have no rights on the machine. What only root can do goes in the walk's change, whose own check the owner sees.
- `scope` lists every path the change must touch, its design documents, specs and tests included; `/**` at the end covers all below a folder. Work outside it is returned, and so is a guess that is too narrow. A scope wider than the change gives the owner more to worry about.
- `waits_on` names walks of this epic that must be merged first. Walks whose scopes overlap run one after the other in any case.
- `merge_into` is the branch the work goes into, nearly always the lab repo's main one. It has to exist.
- Names are lower-case letters, digits and hyphens.

Never put a password, a key or a token in a card. The record is kept for good.

## Posting

Write the post to a file and run:

```
lid-homelab post <file>
```

If it is refused, it says everything that is wrong at once. Put that right and post again. If the `request` is refused for a character in it, ask the owner before you change their words.

Then tell the owner in a few lines: the epic's name, its walks and anything you were unsure of. Each card is then read for risk by somebody else, and the page proposes which walks the owner drives. The owner chooses that when approving. So name plainly in the card what a walk does to data, storage, the network, remote access, secrets, backups or money.
