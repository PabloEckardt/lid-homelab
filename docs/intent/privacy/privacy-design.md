---
parent: high-level-design
prefix: PRIVACY
---

# Privacy scan

## Context and Design Philosophy

This repo is public, and the people who work on it run real labs. An address pasted into a test, or a home folder in an example, tells the world something about somebody's network, and a public git history cannot be taken back. The scan looks at every commit as it is made, and at everything a push would publish before it leaves the machine.

It is a tool for working on this repo. It is not installed on an owner's machine.

It blocks and lets a person make an exception, because the other order publishes first. What it cannot read, it reports.

## What it looks for

| Kind | Found | Let through |
|---|---|---|
| `ipv4` | Any IPv4 address, public ones included: a home's public address identifies it best. Four numbers inside a longer dotted run count, as in a packet dump's `address.port` | Loopback, unspecified, multicast, the documentation ranges, anything starting with 255, and the bare base addresses of the private and link-local blocks, which name a range and not a machine |
| `ipv6` | Global, unique-local and link-local addresses | The documentation ranges, and the bare base addresses of those three blocks and of `fd00::/8` |
| `mac` | Six to fifteen pairs joined by colons or hyphens, as a firewall's log joins two addresses. A longer run is a key's fingerprint | All zeros, all ones, and the documentation range, when the run is one address |
| `email` | Email addresses, with `%40` for the `@` too | `example` domains and the reserved test domains, GitHub's no-reply addresses, `git@github.com`, `noreply@anthropic.com`, and systemd unit names such as `backup@home.service` |
| `home` | A folder under a `home` or `Users` folder in an absolute path or one that starts with a variable, its slashes escaped or not, and under a drive's `\Users` | The made-up accounts `alex`, `lidagent` and `lidreader`; web addresses and relative paths, where `home` is a page |
| `host` | Dotted names with `lan`, or `ts.net`, anywhere after the first label, so that `box.ts.net.crt` counts | — |
| `secret` | The first line of a private key (PEM, OpenSSH, SSH2, PuTTY), and tokens that start `ghp_`, `gho_`, `ghu_`, `ghs_`, `ghr_`, `github_pat_`, `sk-`, `AKIA`, `ASIA`, `xox` and a letter, `xapp-`, `tskey-` or `AGE-SECRET-KEY-` and are as long as real ones | — |
| `name` | Any entry of the private names list | — |
| `binary` | A file holding a zero byte or not valid UTF-8, since a screenshot can show anything; a message or a person's name that is not valid UTF-8 | — |

A secret of no known shape, such as a password in prose, is not found. The scan lowers the chance of a leak, and whoever commits still reads the diff.

**The private names list** is a file outside the repo, `~/.config/lid-homelab/private-names`, with one name to a line: machine names, accounts, projects. A `#` at the start of a line or after a space begins a comment. A name matches whatever its letter case and however its accents are encoded, when it is not part of a longer run of letters and digits. It has at least three characters. The list cannot live in the repo, as it would publish what it protects. So a scan with no list, or an empty one, says that it checked only the general kinds, and `--require-names` makes that a failure.

## Exceptions

`.privacy-allow` at the root of the repo lists what a person has judged fine, one to a line, with the reason:

```
ipv4: 9.9.9.9 -- a public DNS resolver, used as an example upstream
binary: docs/page.png@<blob id> -- made on a blank VM
```

The text has to be the whole of what was found. A binary file is named with its path and its git blob id, so a changed picture is looked at again. `name` and `secret` have no exceptions: a name in the public file would give away the list, and a real secret is never fine. A line that cannot be read stops the scan. For a commit the file is read from git's index, so an exception counts once it is staged. For `--push` and `--history` it is read from the commit at the tip of every ref, from `HEAD` and from each commit being pushed, and an exception in any of them counts. So what is checked out makes no difference, and an exception that was never committed does not count.

## Modes

`tools/privacy-scan` takes exactly one of:

- `--staged`: the full new contents and the path of every file the next commit adds or changes, and the author and committer that commit would carry.
- `--message <file>`: a commit message being written, down to git's scissors line. Lines that start with `#` are read too: git keeps them when the message comes from `-m`, and the scan cannot tell.
- `--push`: everything reachable from what a push is about to send, which git's `pre-push` hook gives on standard input, and the names the refs will have.
- `--history`: the same for every ref and `HEAD`, and every ref's name. Run by CI, and by hand with `--require-names` before the repo is first published.

`--push` and `--history` read every version of every file, every path, and every commit's and annotated tag's people, message and other headers, a tag merged into a commit included. The one thing left out is the encoded lines of a complete signature, whose random letters spell a short name now and then. They refuse a shallow clone or a repo with a grafts file, whose history is incomplete, and a ref or tag that points at something other than a commit.

## Hooks

`tools/install-hooks` puts four hooks, and a copy of the scan, into the repo's own hooks folder inside `.git`:

| Hook | Runs |
|---|---|
| `pre-commit`, `pre-merge-commit` | `--staged` |
| `commit-msg` | `--message` |
| `pre-push` | `--push` |

They live outside the working tree so that they still run on a branch that does not hold them, such as an empty one started for a website. A hook always runs the copy, whatever is checked out, so an old commit or somebody else's branch cannot change what is checked. When the working tree holds a different scan, the hook says so and names `tools/install-hooks`, which brings the copy up to date. The installer replaces its own earlier hooks. It refuses, and changes nothing, when another hook is in the way or git is set to look for hooks elsewhere.

The commit hooks give early notice. Git runs none of them for a cherry-pick, a rebase, a revert or a tag, so the push is the check that counts. A person can still pass any hook with `--no-verify`, and the scan does not try to prevent it. CI looks again after a push, when a leak is already public but can be dealt with quickly. It has no names list, because its log is public.

## What it prints

One line for each finding: where it is and its kind, never the text that was found, since a scan's output is copied into logs and issues. In `--push` and `--history` a finding in a file names the earliest commit that held that version of the file. A path or a person's details that hold a finding are described and not printed. The last line counts the findings and says how to allow one.

The exit status is 0 when nothing was found, 1 when something was, and 2 when the scan could not be done, an error of its own included. The hooks treat 2 as they treat 1: the commit or push stops.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Tool | A script in this repo | gitleaks or trufflehog | They look for credentials. Addresses, home folders and private names are the likelier leak here, and each contributor would have a binary to install. Either can be added to CI beside this. |
| Doubtful text | Reported | Let through | A four-part version number or a setting named `x.lan.y` is reported now and then, and a line in the allow file settles it. A missed address cannot be taken back. |
| Where the hooks live | Copied into `.git` | `core.hooksPath` set to a folder of the repo | With a folder of the working tree, a branch that lacks it has no hooks, and git says nothing. |
| Which scan a hook runs | The installed copy | The working tree's | An older branch may hold a scan that lacks what the hook asks for, and a refusal for that reason teaches people to pass `--no-verify`. |
| What a push scans | All that is reachable from it | Only what the remote lacks | What the remote holds is asked over the network and can be out of date. The whole history takes seconds at this repo's size. |
| Where exceptions live | One file with reasons | A comment beside the text | One file shows a reviewer everything that was ever let through. |
| How much of a changed file is read | All of it | Only the added lines | It is simpler, and it catches text committed before a name joined the list. |
| Printing what was found | Never | Masked | A masked address or name is often still recognisable. |

## References

- `docs/high-level-design.md` § Two repos
- Documentation ranges: RFC 5737 (IPv4), RFC 3849 and RFC 9637 (IPv6), RFC 7042 (MAC). Reserved domains: RFC 2606.
