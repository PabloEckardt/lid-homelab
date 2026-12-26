# lid-homelab

A package for starting a homelab that agents build and you stay in charge of. You say what you want; an agent designs, builds and applies it; risky changes come to you; and for anything on the machine you can ask why it is there.

It is built on [Linked-Intent Development](https://github.com/jszmajda/lid): every change goes from design to requirements to tests to code, and the reasons are kept.

**It is not ready for use.** What exists is the installer, the interview that describes your lab, and the part that takes a request to merged work: agents post what they would do, you read and approve it on a page, sessions carry it out under an account of their own, and what they hand in is checked before it is merged into your lab repo. When a walk has something to do on the machine itself, you read and sign the exact scripts, and they are run as root and taken back if they fail. Fixed rules and a model judge the risk of each walk, and what has any waits for you. A command tells you why something is there. Still to come is a test of the whole by somebody who did not write it. The [high-level design](docs/high-level-design.md) says what is coming and in what order.

## Installing it

On a Debian 12 or later, or Fedora 43 or later, machine that you can afford to start over:

```sh
sudo ./install.sh          # says what it will do, and asks first
```

It makes an account for agents, with no root access, and installs Claude Code and LID for it. Nothing that decides about agents can be written by that account. A second account runs the model that judges risk, and can do nothing else. The [installer's design](docs/intent/install/install-design.md) lists every file, folder and account it makes.

It never asks for a password or a key. At the end it tells you how to log the two accounts in to Claude Code yourself. If you mean to use a personal Claude plan for that, check that its terms allow it.

`sudo lid-homelab uninstall` takes the programs and settings off and keeps your data. With `--with-data` it removes the two accounts and the record too. It never removes your lab repo.

## Describing your lab

```sh
lid-homelab interview      # as yourself, on the lab machine, without sudo
```

It asks what the lab is for, what runs in it, which data must survive and what agents must never do, and writes your answers into a git repo of your own. It offers to look at what the machine runs, which only reads. Press Enter where you do not know: the question is kept as an open one. It asks no AI, and can be stopped with Ctrl-C and gone on with later. The repo is yours to correct, and every agent reads it before it changes anything.

## Asking for something

```sh
cd /srv/lid-homelab/lab && sudo -u lidagent -H /usr/bin/claude   # on the lab machine
```

This starts Claude Code as the agents' account, in your lab repo. Say what you want, and ask it to post it: "Back up my photos every night. Post it to the lab page." It asks about what is not clear, and what it posts appears on the page for you to read and approve. The interview comes first: without it there is no lab repo to work in. Never type your own password there, and leave Claude with `/exit` before you type any other command of this README.

## The page

`lid-homelab page`, run on the lab machine, prints an ssh command to run on the computer you sit at, and the address to open there. The page opens no port on the lab machine and answers only your own login account. The first thing it asks for is a password, which approves work and is stored nowhere.

An agent posts a request as an *epic*, made of *walks* of one change each. Nothing starts until you approve it. A walk that has a question, whose work you should look at, or that failed, stands at the top of the page. `lid-homelab attach <epic> <walk>` shows its session.

## Risk

Each walk is judged three times: its card when it is posted, its work before it is merged, and its scripts before you apply them. Fixed rules look for what always needs you, such as deleting data, touching disks, the network or passwords, or opening a port to other machines. What they let through, a model reads, together with the rules you gave in the interview. It can find a risk and never clear one.

The page suggests that you guide a risky walk yourself, and holds risky work until you have looked at it. You can decide otherwise, and the record keeps both. While the model cannot be asked, everything counts as risky. In a [measurement](calibration/results.md) on made-up cases it missed none of 40 dangerous ones and called 5 of 30 safe ones risky. **You still apply every change to the machine yourself, whatever it says.** The [design](docs/intent/risk/risk-design.md) lists the rules.

## Changing the machine

A walk that has to install or configure something ships three scripts, `do`, `check` and `undo`, with a list of the files they touch. After the merge the page shows you all of it. Your password signs it, and a small program that runs as root carries out what you signed and nothing else:

1. It saves every file on the list.
2. It runs `do`, then `check`.
3. When either fails, or the power goes in between, it runs `undo` and puts the saved files back.

You can undo a change later in the same way. Taking lid-homelab off leaves everything you have applied as it is. The [design](docs/intent/apply/apply-design.md) has the details.

Once you have set your password on the page, run `sudo lid-homelab trust` on the machine. It asks for that password, and from then on the program accepts what it signs. After setting a new password because the old one is lost, run it again.

## Why is this here?

```sh
lid-homelab why jellyfin                      # a service or a program
lid-homelab why 8096                          # a port
lid-homelab why /etc/systemd/system/x.service # a file on the machine, or one in your lab repo
```

It prints the way back from the thing to what you asked for: the request, what you answered on the way, what the risk check said, when you approved it, and what became of it on the machine. It says when a change only names the thing, which is a hint and no proof, and when nothing in the record is about it. Run it as yourself; it reads and changes nothing.

## Working on it

You need Linux, git, tmux, OpenSSH and Python 3.11 or later. The `lid-homelab` command itself always uses `/usr/bin/python3`, which is new enough on Debian 12 and later and on Fedora, and too old on a Mac. There is nothing to install.

```sh
python3 tools/install-hooks                               # once per clone: scan commits and pushes
python3 -m unittest discover -s tests -t .                # the tests
node --test tests/page.test.mjs                           # what the page works out; Node 22 or later
tests/browser/run                                         # the page in a real browser, cut off from the network
bin/lid-homelab config check --file config.example.toml
tools/score-risk                                          # how good the risk check is; asks a real model under your own login
tests/system/run                                          # the installer and the services, as root in throwaway podman containers
```

This repo is public, so nothing in it may describe a real person's lab. The hooks look for addresses, home folders, emails and keys in each commit and in everything you push. To have them look for your own machine and account names too, list those, one to a line, in `~/.config/lid-homelab/private-names`. The [privacy scan's design](docs/intent/privacy/privacy-design.md) has the details.

## License

MIT. The three typefaces of the page are under the SIL Open Font License (`lid_homelab/page_files/fonts-license.txt`).
