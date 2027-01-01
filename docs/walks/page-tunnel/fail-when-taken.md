# fail-when-taken

## What changed
`lid-homelab page` now prints `ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:<port>:/run/lid-homelab/page.sock <owner>@<machine>`, and the address to open is `http://127.0.0.1:<port>/`. When the port is already taken on the owner's computer, this ssh ends at once with an error and does not stay connected without the page. The command still runs in its own terminal, as the owner chose. Below it is a new line: if ssh says the port is in use, something on that computer has it. If that is an earlier run of this command and the address opens the page, the page is there through it. Otherwise, end that program and run the command again. The page's design and specs (WORK-PAGE-085, WORK-PAGE-086) say the same. A new test runs the printed command against a throwaway sshd with the port taken.

## Reviews
| Review | Model | Found | Mended |
|---|---|---|---|
| design | opus | 2 wrong: advising another port number gets the page refused, because the desk answers only on `page.port`; and with no address ssh also listens on `::1` and goes on when only 127.0.0.1 is taken. 1 blind: nothing tested real ssh. Round 2: 1 two readings on whether to print the `page.port` advice, 1 blind on what the test had to do | 5 |
| tests | opus | 1 wrong: the ssh test could not pass under `tests/run`, whose namespace root makes sshd refuse to start. 1 blind: the "earlier run" clause was not pinned. Rounds 2–3: the check for that clause refused a right wording, and then still let a denial through | 3 |
| code | opus | nothing | 0 |
| final | opus | 1 wrong: "an earlier run means the page is there" is untrue when that run's connection has died, as after the computer slept. 1 blind: a planted reversal of that advice passed. Round 2: still blind to two rewordings; 1 two readings in the design | 4 |

## Tried
- `tests/run`: 736 tests, ok. `node --test tests/page.test.mjs`: 33 pass.
- Both of the card's checks pass. The `try` prints the command, the address and the new line.
- `tools/privacy-scan --push` finds nothing.
- The new ssh test runs under `tests/run` and is not skipped. With the port free, the command stays up and the port answers. With another program holding 127.0.0.1 alone, it ends with exit 255: `bind [127.0.0.1]:N: Address already in use`, then `Could not request local forwarding.`
- Planted: `ExitOnForwardFailure` left out. `test_the_command_ends_when_its_port_is_taken` failed ("the command went on with its port taken"), and so did `test_how_to_reach_it`.
- Planted: `-L localhost:<port>` and a bare `-L <port>`. Both tests failed.
- Planted (by the final review): the earlier-run advice reversed in three wordings. `test_how_to_reach_it` caught each once it asserted the text word for word.

## Decided
- **127.0.0.1 in place of localhost.** The card asks only for `ExitOnForwardFailure=yes`, but with `localhost` ssh listens on two addresses and does not end when only one is taken, which is the card's `why` again. So the forward and the address are both on 127.0.0.1. The desk already answers that address. Old `http://localhost:<port>/` bookmarks still work where the browser falls back to 127.0.0.1. This is easy to change back.
- **No "use another port" advice.** The desk answers only on `page.port`, so another number would get the page refused. A port that stays taken is a change of `page.port` in the lab's config, which the desk reads when it starts. The design says so; the printed text does not, since that change is for a walk.
- **The advice is asserted word for word**, because looser checks let reversed advice through three times.

## Left
- The command sets no `ServerAliveInterval`, so an ssh whose laptop slept can hold the port on a dead connection. The text now tells the owner to end it then, but ssh does not notice it by itself.
- An earlier run aimed at a second lab on the same port shows that lab's page. The owner has to notice the name.
- Where no sshd is found in `/usr/sbin` or on the path, the ssh test is skipped. `tests/run` counts it as left out.

## Not checked
- `tests/system/run`: podman cannot set up its user namespace from this account (`newuidmap: write to uid_map failed`), so the one changed line in `tests/system/inside.py` has not been run.
- ssh on macOS or Windows: the error wording and the two-address behaviour are from OpenSSH 10.2 on Linux.
- The whole way from the owner's own computer to the page through a real lab.
