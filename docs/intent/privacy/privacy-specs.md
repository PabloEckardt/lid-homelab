# Privacy scan specs

Design: `privacy-design.md`. Code: `tools/privacy-scan`, `.githooks/`, `.github/workflows/check.yml`. Tests: `tests/test_privacy.py`.

## What is found

- [x] **PRIVACY-001**: When scanned text holds an IPv4 address, the privacy scan shall report it as `ipv4`, unless it is loopback, unspecified, multicast, in a documentation range, starts with 255, or is the base address of a private, shared or link-local block.
- [x] **PRIVACY-002**: When scanned text holds a global, unique-local or link-local IPv6 address outside the documentation ranges, the privacy scan shall report it as `ipv6`, unless it is `2000::`, `fc00::`, `fd00::` or `fe80::`, the base addresses of those blocks.
- [x] **PRIVACY-003**: When scanned text holds a MAC address joined by colons or by hyphens, the privacy scan shall report it as `mac`, unless it is all zeros, all ones or in the documentation range.
- [x] **PRIVACY-004**: When scanned text holds an email address, the privacy scan shall report it as `email`, unless the design's table lets it through.
- [x] **PRIVACY-005**: When scanned text holds a folder directly under `/home`, `/Users` or a drive's `\Users`, the privacy scan shall report it as `home`, unless the folder is `alex` or `lidagent`.
- [x] **PRIVACY-006**: When scanned text holds a host name ending in `.lan` or `.ts.net`, the privacy scan shall report it as `host`.
- [x] **PRIVACY-007**: When scanned text holds a private key header or a token of a kind the design's table names, the privacy scan shall report it as `secret`.
- [x] **PRIVACY-008**: When scanned text holds an entry of the private names list, in any letter case and not next to another letter or digit, the privacy scan shall report it as `name`.
- [x] **PRIVACY-009**: When a scanned file holds a zero byte or is not valid UTF-8, the privacy scan shall report it as `binary`.

## Names list and exceptions

- [x] **PRIVACY-020**: If the private names list is missing or holds no name, then the privacy scan shall say that it checked only the general kinds, and where `--require-names` is given it shall exit with status 2.
- [x] **PRIVACY-021**: If the private names list holds a name shorter than three characters, then the privacy scan shall exit with status 2 and give the line's number.
- [x] **PRIVACY-022**: When the whole text of a finding is listed under its kind in `.privacy-allow` as git's index holds it, the privacy scan shall not report that finding.
- [x] **PRIVACY-023**: When `.privacy-allow` lists a binary file's path with the blob id of the scanned contents, the privacy scan shall not report that file as `binary`; an entry with another blob id shall not count.
- [x] **PRIVACY-024**: If a line of `.privacy-allow` that is not blank or a comment lacks a kind, a text or a reason, or names the kind `name`, `secret` or an unknown one, then the privacy scan shall exit with status 2 and give the line's number.

## Modes

- [x] **PRIVACY-030**: When run with `--staged`, the privacy scan shall scan the full staged contents and the path of each file the next commit adds or changes, and shall not read the working tree's copy.
- [x] **PRIVACY-031**: When run with `--staged`, the privacy scan shall scan the names and email addresses of the author and committer that git would record on the next commit.
- [x] **PRIVACY-032**: When run with `--message`, the privacy scan shall scan the named file, leaving out lines that start with `#` and everything from git's scissors line on.
- [x] **PRIVACY-033**: When run with `--history`, the privacy scan shall scan every version of every file, every path, and the people and message of every commit and annotated tag, reachable from any ref or from `HEAD`, including what later commits removed and what a merge commit alone introduced.
- [x] **PRIVACY-034**: If the repo is a shallow clone, then the privacy scan run with `--history` shall exit with status 2.
- [x] **PRIVACY-035**: If git fails or a file cannot be read during a scan, then the privacy scan shall exit with status 2.

## Output

- [x] **PRIVACY-040**: For each finding the privacy scan shall print one line with its place and its kind, and in `--history` the commit that brought it in, and shall never print the text that was found, wherever it was found.
- [x] **PRIVACY-041**: The privacy scan shall exit with status 0 when it reports nothing and with status 1 when it reports a finding.

## Where it runs

- [x] **PRIVACY-050**: While `core.hooksPath` is `.githooks`, a commit whose staged files, people or message hold a finding shall be refused.
- [x] **PRIVACY-051**: The CI workflow shall run the tests and `--history` on every push and pull request, on a full clone.
