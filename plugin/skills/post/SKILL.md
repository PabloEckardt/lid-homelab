---
name: post
description: Post an epic to lid-homelab, a draft that the owner answers and approves on its page, or revise one. Use when the owner asks to post an epic, break a request into walks or change a draft, for the lab repo or one that `lid-homelab config show` lists, and for no other.
---

# Post an epic

An epic is something the owner asked for, with its walks. A walk is one change to a repo, made by one agent session. A post is a draft and starts nothing. The owner reads every card, so write for them.

## Before you write

- **The lab repo comes first.** While it has no commit, there is no lab to change. The owner has to run `lid-homelab interview` themselves, in a terminal outside of Claude Code. You cannot run it, nor does `!` in this session.
- **Post only when the owner has asked for this post.** You may offer; then wait.
- **Read the design documents** that the change touches, or you cannot name its scope.

## The post

A JSON object, every key required and no other accepted:

```json
{
  "name": "photo-backup",
  "request": "Back up my photos every night, I lost a week of them in March.",
  "done": "This morning's photos are on the second disk without anybody having done anything.",
  "lands": "each",
  "walks": [
    {
      "name": "nightly-timer",
      "waits_on": [],
      "repo": "lab",
      "machine": "main",
      "change": "A systemd timer runs the photo backup every night, in place of the weekly one.",
      "why": "The weekly run loses up to a week of photos.",
      "validate": "The timer's time is every night, and the backup's tests pass.",
      "checks": [{"run": "grep -q 'OnCalendar=.*02:00' services/photo-backup/backup.timer", "now": "fails"}],
      "try": {"run": "systemd-analyze calendar 02:00", "on": "nothing: it only prints when that is"},
      "scope": ["services/photo-backup/**", "docs/intent/photo-backup/**"],
      "merge_into": "main",
      "unclear": "ask",
      "questions": [{"ask": "How long are old copies kept? A year needs a larger disk.", "choices": ["A month", "A year"], "answer": null}]
    }
  ]
}
```

- `request` is what the owner said, in their words.
- `done` is what the owner will see when the whole epic works.
- `lands`: `each` walk's work goes in when it is done; `together` when half of it would leave something broken.
- `change` can be checked by itself. "And also" makes it two walks.
- `why` is what goes wrong without it.
- `validate` is what somebody can look at.
- `checks` are commands that pass once the walk is done. `now` is how each ends today: run it. One that `fails` shows that the walk did something. Each is tried beforehand in a fresh copy of the repo, without a network or the machine's data.
- `try` is one real use of the result and what it works on, which must be safe, or null.
- `scope` lists every path the change must touch, documents and tests too; `/**` covers all below a folder. Work outside it is returned.
- `waits_on` names walks of this epic that come first.
- `merge_into` is a branch that exists, nearly always the main one. `repo` is `lab` unless the owner has others. One with its own skill is worked in that way; but pushing and landing stay the owner's, so ask nothing about them.
- `machine` is where the agent works (`lid-homelab machine list`). What has to see the services here, or ships a change, belongs on `main`.
- `questions` are the owner's to settle, with choices and what follows from each.
- `unclear`: `narrow` lets the session take the narrower of two readings where it would otherwise `ask`.

Never put a password, a key or a token in a card. Say plainly what a walk does to data, storage, the network, remote access or secrets, and whether it can be undone. That is read for risk.

## Posting, and staying with it

1. `lid-homelab post <file>`. A refusal names all that is wrong. Ask before you change the owner's words.
2. Tell the owner its name, its walks and what you were unsure of. They answer, correct and approve on the page (`lid-homelab page` says how to open it). Never ask for the password.
3. `lid-homelab draft <epic> --wait` returns once the checks and the risk show something for you, or the owner has done something. Run it in the background: that can take hours.
4. Follow up every warning and hint in one revision, before the owner reads the draft: add the missing file, mend the check, leave a hint that is wrong. `to_make_it_auto` says what would let the walk run without the owner. Do that where the request stays whole, and never word a risk away.
5. If they sent it back, change the post that it prints and keep their answers and corrections.
6. `lid-homelab revise <file> --of <revision>` posts the new version. To wait again, after this or when there was nothing to change, run `lid-homelab draft <epic> --wait --after <event>` with the `event` it printed last, until all is approved.
