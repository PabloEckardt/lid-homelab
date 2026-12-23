---
parent: high-level-design
prefix: PRIVACY
---

# Privacy scan

## Context and Design Philosophy

This repo is public, and the people who work on it run real labs. An address pasted into a test, or a home folder in an example, tells the world something about somebody's network, and a public git history cannot be taken back. The scan stops such details before they are committed, and checks the whole history before it is published.

It is a tool for working on this repo. It is not installed on an owner's machine.

It blocks and lets a person make an exception, because the other order publishes first. What it cannot read, it reports.

## What it looks for

| Kind | Found | Let through |
|---|---|---|
| `ipv4` | Any IPv4 address, public ones included: a home's public address identifies it best | Loopback, unspecified, multicast, the documentation ranges, anything starting with 255, and the bare base addresses of the private and link-local blocks, which name a range and not a machine |
| `ipv6` | Global, unique-local and link-local addresses | The documentation ranges, and the bare base addresses of those three blocks and of `fd00::/8` |
| `mac` | Six pairs joined by colons or hyphens | All zeros, all ones, and the documentation range |
| `email` | Email addresses | `example` domains and the reserved test domains, GitHub's no-reply addresses, `git@github.com`, `noreply@anthropic.com`, and systemd unit names such as `backup@home.service` |
| `home` | A folder under `/home`, `/Users` or `C:\Users` | The made-up accounts `alex` and `lidagent` |
| `host` | Names ending in `.lan` or `.ts.net` | — |
| `secret` | Private key headers, and tokens with a known prefix (GitHub, Anthropic, OpenAI, AWS, Slack, Tailscale, age) | — |
| `name` | Any entry of the private names list | — |
| `binary` | A file holding a zero byte or not valid UTF-8, since a screenshot can show anything | — |

A secret of no known shape, such as a password in prose, is not found. The scan lowers the chance of a leak, and whoever commits still reads the diff.

**The private names list** is a file outside the repo, `~/.config/lid-homelab/private-names`, with one name to a line and `#` for comments: machine names, accounts, projects. A name matches whatever its letter case, when it is not part of a longer run of letters and digits. It has at least three characters. The list cannot live in the repo, as it would publish what it protects. So a scan with no list, or an empty one, says that it checked only the general kinds, and `--require-names` makes that a failure.

## Exceptions

`.privacy-allow` at the root of the repo lists what a person has judged fine, one to a line, with the reason:

```
ipv4: 9.9.9.9 -- a public DNS resolver, used as an example upstream
binary: docs/page.png@<blob id> -- made on a blank VM
```

The text has to be the whole of what was found. A binary file is named with its path and its git blob id, so a changed picture is looked at again. `name` and `secret` have no exceptions: a name in the public file would give away the list, and a real secret is never fine. A line that cannot be read stops the scan. The file is read from git's index, so an exception counts once it is staged.

## Modes

`tools/privacy-scan` takes exactly one of:

- `--staged`: the full new contents and the path of every file the next commit adds or changes, and the author and committer that commit would carry. Run by the `pre-commit` hook.
- `--message <file>`: a commit message being written, without its comment lines and without anything below git's scissors line. Run by the `commit-msg` hook.
- `--history`: every version of every file, every path, and every commit's and tag's people and message, on every ref and on `HEAD`. Run by CI on each push, and by hand with `--require-names` before the repo is first published. It refuses a shallow clone, whose history is incomplete.

The hooks live in `.githooks/`, and `git config core.hooksPath .githooks` turns them on. CI has no names list, because its log is public.

## What it prints

One line for each finding: where it is and its kind, never the text that was found, since a scan's output is copied into logs and issues. In `--history` a finding names the commit that brought it in. A path or a person's details that hold a finding are described and not printed. The last line counts the findings and says how to allow one.

The exit status is 0 when nothing was found, 1 when something was, and 2 when the scan could not be done. The hooks treat 2 as they treat 1: the commit stops.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Tool | A script in this repo | gitleaks or trufflehog | They look for credentials. Addresses, home folders and private names are the likelier leak here, and each contributor would have a binary to install. Either can be added to CI beside this. |
| Public IPv4 addresses | Found | Only the private ranges | A four-part version number is reported now and then, and a line in the allow file settles it. |
| Where exceptions live | One file with reasons | A comment beside the text | One file shows a reviewer everything that was ever let through. |
| How much of a changed file is read | All of it | Only the added lines | It is simpler, and it catches text committed before a name joined the list. |
| Printing what was found | Never | Masked | A masked address or name is often still recognisable. |

## References

- `docs/high-level-design.md` § Two repos
- Documentation ranges: RFC 5737 (IPv4), RFC 3849 and RFC 9637 (IPv6), RFC 7042 (MAC). Reserved domains: RFC 2606.
