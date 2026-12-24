# Privacy scan specs

Design: `privacy-design.md`. Code: `tools/privacy-scan`, `tools/install-hooks`, `tools/privacy-hook`, `.github/workflows/check.yml`. Tests: `tests/test_privacy.py`.

## What is found

- [x] **PRIVACY-001**: When scanned text holds an IPv4 address, whatever stands beside it other than another digit, zero-padded or inside a longer dotted run included, the privacy scan shall report it as `ipv4`, unless it is loopback, unspecified, multicast, in a documentation range, starts with 255, or is the base address of a private, shared or link-local block.
- [x] **PRIVACY-002**: When scanned text holds a global, unique-local or link-local IPv6 address outside the documentation ranges, one with a colon directly before or after it included, the privacy scan shall report it as `ipv6`, unless it is `2000::`, `fc00::`, `fd00::` or `fe80::`, the base addresses of those blocks.
- [x] **PRIVACY-003**: When scanned text holds a run of six to fifteen two-digit hexadecimal pairs joined by colons or by hyphens, the privacy scan shall report it as `mac`, unless the run is of six or seven pairs and its first or last six are all zeros, all ones or in the documentation range.
- [x] **PRIVACY-004**: When scanned text holds an email address, one written with `%40` for the `@` or followed by further labels included, the privacy scan shall report it as `email`, unless the design's table lets it through.
- [x] **PRIVACY-005**: When scanned text holds a folder directly under a `home` or `Users` folder, in a path that is absolute or starts with a variable, whether or not backslashes stand before its slashes, or directly under a drive's `\Users` in any letter case, the privacy scan shall report it as `home`, unless the folder is `alex`, `lidagent` or `lidreader` or the path belongs to an `http` or `https` address.
- [x] **PRIVACY-006**: When scanned text holds a dotted name with the label `lan`, or the labels `ts` and `net` in a row, anywhere after its first label, the privacy scan shall report it as `host`.
- [x] **PRIVACY-007**: When scanned text holds the first line of a private key or a token, of a form the design's table names, the privacy scan shall report it as `secret`.
- [x] **PRIVACY-008**: When scanned text holds an entry of the private names list, in any letter case and any Unicode encoding of its accents, and not next to another letter or digit, the privacy scan shall report it as `name`.
- [x] **PRIVACY-009**: When a scanned file holds a zero byte, or a scanned file, message or person's details are not valid UTF-8, the privacy scan shall report it as `binary`.

## Names list and exceptions

- [x] **PRIVACY-020**: If the private names list is missing or holds no name, then the privacy scan shall say that it checked only the general kinds, and where `--require-names` is given it shall exit with status 2.
- [x] **PRIVACY-025**: The privacy scan shall read the private names list without a leading byte-order mark and without comments, which begin at a `#` that starts a line or follows a space.
- [x] **PRIVACY-021**: If the private names list holds a name shorter than three characters, then the privacy scan shall exit with status 2 and give the line's number.
- [x] **PRIVACY-022**: When the whole text of a finding is listed under its kind in `.privacy-allow`, the privacy scan shall not report that finding. `--staged` and `--message` shall read the file from git's index; `--push` and `--history` shall read it from the commit at the tip of every ref, from `HEAD` and from each commit being pushed, and count an entry found in any of them.
- [x] **PRIVACY-023**: When `.privacy-allow` lists a binary file's path with the blob id of the scanned contents, the privacy scan shall not report that file as `binary`; an entry with another blob id shall not count.
- [x] **PRIVACY-024**: If a line of `.privacy-allow` that is not blank or a comment lacks a kind, a text or a reason, or names the kind `name`, `secret` or an unknown one, then the privacy scan shall exit with status 2 and give the line's number.

## Modes

- [x] **PRIVACY-030**: When run with `--staged`, the privacy scan shall scan the full staged contents and the path of each file the next commit adds or changes, and shall not read the working tree's copy.
- [x] **PRIVACY-031**: When run with `--staged`, the privacy scan shall scan the names and email addresses of the author and committer that git would record on the next commit.
- [x] **PRIVACY-032**: When run with `--message`, the privacy scan shall scan the named file down to git's scissors line, lines that start with `#` included.
- [x] **PRIVACY-033**: When run with `--history`, the privacy scan shall scan every version of every file, every path, and the people and message of every commit and annotated tag, reachable from any ref or from `HEAD`, and every ref's name, including what later commits removed, what a merge commit alone introduced and a tag held in a merge commit's headers. It shall leave out only lines made wholly of base64 characters between the first and last line of a signature.
- [x] **PRIVACY-036**: When run with `--push`, the privacy scan shall scan what `--history` scans (PRIVACY-033) for the commits and tags named on standard input in the form git gives a `pre-push` hook, and the names their refs will have on the remote, and nothing reachable only from other refs.
- [x] **PRIVACY-034**: If the repo is a shallow clone or has a grafts file, or a ref or tag to be scanned points at something other than a commit or a tag, then the privacy scan run with `--history` or `--push` shall exit with status 2.
- [x] **PRIVACY-035**: If git fails, an object or a file cannot be read, or the scan itself fails, then the privacy scan shall exit with status 2.

## Output

- [x] **PRIVACY-040**: For each finding the privacy scan shall print one line with its place and its kind, and, for a file in `--history` or `--push`, the earliest scanned commit that held that version of the file, and shall never print the text that was found, wherever it was found.
- [x] **PRIVACY-041**: The privacy scan shall exit with status 0 when it reports nothing and with status 1 when it reports a finding.

## Where it runs

- [x] **PRIVACY-050**: While the hooks are installed, git shall refuse a commit or a merge commit that adds or changes a file holding a finding, or whose people or message hold one, on a branch that does not hold the scan too.
- [x] **PRIVACY-052**: While the hooks are installed, git shall refuse a push that would send a finding, however the commit holding it was made.
- [x] **PRIVACY-055**: The installed hooks shall run the copy of the scan installed with them, whatever the working tree holds, and shall say so when the working tree's scan differs from it.
- [x] **PRIVACY-053**: When `tools/install-hooks` is run, it shall install the hooks for every working tree of the repo, replacing hooks it installed earlier.
- [x] **PRIVACY-054**: If a hook that `tools/install-hooks` did not write is in the way, or git is set to use another hooks folder, then `tools/install-hooks` shall change nothing, say which, and exit with status 1.
- [x] **PRIVACY-051**: The CI workflow shall run the tests and `--history` on every push and pull request, on a full clone.
