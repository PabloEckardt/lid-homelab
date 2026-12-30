# lid-homelab

A package for starting a homelab that agents build and you stay in charge of. You say what you want; an agent designs, builds and applies it; risky changes come to you; and for anything on the machine you can ask why it is there.

> **This is a draft.** Everything below works and is tested, but only its author has used it so far. Try it on a spare machine or a virtual machine, not on one you depend on. If something is unclear or breaks, please open an issue: that is what this draft is for.

## What it does

- **You ask in plain words.** "Back up my photos every night." An agent writes a plan, with questions for you where something is unclear.
- **Nothing starts without you.** You read each plan on a web page, answer, correct it or send it back, and approve it with a password that agents never see.
- **A plan is tried before you read it.** What it forgot, what else changes the same files and whether its checks work today is found out while it is a draft. When a plan needs you, the page says what would let the agent do it alone.
- **Care follows what is at stake.** A note gets a light review, a change to how your data is stored a thorough one. You see which is proposed and why, and choose the review and the AI models yourself.
- **Agents build it for you.** They design, test and write each change under an account of their own, without root. Let one work alone, or guide it step by step.
- **Other agents look for what is wrong with it,** and plant a fault to see whether the tests notice. Each change leaves a one-page report of what they found and what nobody checked.
- **Risky changes come to you.** Fixed rules and an AI model look for danger, such as deleting data, opening ports or creating accounts. Harmless ones, such as a new document, can go in without another question.
- **You sign what runs as root.** You see the exact scripts first, and agents have no other way to root.
- **Changes can be undone.** Each one brings its own check and its own undo. When the check fails, it is taken back by itself.
- **You can ask why.** `lid-homelab why 8096` tells you which service uses that port, who asked for it, when and for what reason.
- **Other machines can lend a hand.** A second machine can run agents for the first. It holds nothing and decides nothing.
- **It starts with an interview.** A few questions about your lab, your data and your rules, which every agent is given in every session.
- **It is all yours to read.** Your lab is described in an ordinary git repo on your own machine: designs, reasons, scripts and history.

**You need** a machine with Debian 12 or later or Fedora 43 or later, and [Claude Code](https://code.claude.com/docs) with a Claude plan or API key.

**Not there yet:** changes to other machines than the one it is installed on, agents other than Claude Code, and low-risk changes that reach the machine without your signature. The [high-level design](docs/high-level-design.md) says why, and what this is not meant to be: it guards against agents that are wrong, and is no sandbox for hostile code.

It is built on [Linked-Intent Development](https://github.com/jszmajda/lid): every change goes from design to requirements to tests to code, and the reasons are kept.

## Getting started

1. [Install it](#installing-it), and log the two accounts in to Claude Code.
2. [Describe your lab](#describing-your-lab) in the interview.
3. [Open the page](#the-page) and set your approval password.
4. [Let changes run as root](#changing-the-machine): `sudo lid-homelab trust`.
5. [Ask for something small](#asking-for-something), and approve it on the page.

## Installing it

```sh
git clone https://github.com/PabloEckardt/lid-homelab
cd lid-homelab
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

This starts Claude Code as the agents' account, in your lab repo. Say what you want, and ask it to post it: "Back up my photos every night. Post it to the lab page." It asks about what is not clear, and what it posts appears on the page for you to answer, correct and approve. The interview comes first: without it there is no lab repo to work in. Never type your own password there, and leave Claude with `/exit` before you type any other command of this README.

## The page

`lid-homelab page`, run on the lab machine, prints an ssh command to run on the computer you sit at, and the address to open there. The page opens no port on the lab machine and answers only your own login account. The first thing it asks for is a password, which approves work and is stored nowhere.

An agent posts a request as an *epic*, made of *walks* of one change each. It is a draft at first: the page draws its walks as a picture, with who should drive each, the kind of review and what it asks you. You can answer and correct it there, or send it back with what should be different, and the page then shows you what an agent has changed since. Nothing starts until you approve it.

A walk that has a question, whose work you should look at, or that failed, stands at the top of the page. One that finds its plan too narrow asks you to sign a change to it. The walks of an epic can go into your repo one by one, or all at once when half of the work would leave something broken. `lid-homelab attach <epic> <walk>` shows a walk's session.

## Other repos

Walks can work in other git repos of yours too. Name each in `/etc/lid-homelab/config.toml`, as [config.example.toml](config.example.toml) shows, and restart the desk with `sudo systemctl restart lid-homelab-desk`. The repo has to be on this machine and belong to you, and nobody else may be able to write to it. There you can also name the paths that call for a precise or a security review.

A repo may have its own way of doing things, and keeps it. In the same place you can name the skill that tells agents how to work there, the command that makes a fresh copy ready, and how you land a branch. With the last one, finished work is put on a branch of its own instead of being merged. The page says how to land it, and sees when it is there. The [design](docs/intent/work/ways/ways-design.md) has the details.

## More machines

Another machine can carry walks for this one, such as one with more memory. It runs agents' sessions and nothing else: the record, the page, your repos and every decision stay here.

```sh
lid-homelab machine invite workshop                # here, as yourself: prints the command to run on the other
sudo lid-homelab machine add workshop 'ssh-ed25519 …'   # here, with the key that the other one printed
lid-homelab machine list                           # who has asked for work, and when
```

The other machine connects to this one over ssh, with a key that opens nothing but the way to ask for work and hand it in. This machine needs an ssh server that it can reach. A walk goes there when its plan names it, which you can change on the page. `sudo lid-homelab machine remove workshop` shuts it out again. Agents' accounts on all these machines trust each other, so add only machines on which you would let agents work anyway. The [design](docs/intent/machines/machines-design.md) has the details.

## Risk

Each walk is judged three times: its card when it is posted, its work before it is merged, and its scripts before you apply them. Fixed rules look for what always needs you, such as deleting data, touching disks, the network or passwords, or opening a port to other machines. What they let through, a model reads, together with the rules you gave in the interview. It can find a risk and never clear one.

The page suggests that you guide a risky walk yourself, and holds risky work until you have looked at it. You can decide otherwise, and the record keeps both. While the model cannot be asked, everything counts as risky. In a [measurement](calibration/results.md) on made-up cases it missed none of 40 dangerous ones and called 4 of 30 safe ones risky. **You still apply every change to the machine yourself, whatever it says.** The [design](docs/intent/risk/risk-design.md) lists the rules.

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
tests/run                                                 # the tests, in a namespace of their own
node --test tests/page.test.mjs                           # what the page works out; Node 22 or later
tests/browser/run                                         # the page in a real browser, cut off from the network
bin/lid-homelab config check --file config.example.toml
tools/score-risk                                          # how good the risk check is; asks a real model under your own login
tests/system/run                                          # the installer and the services, as root in throwaway podman containers
```

This repo is public, so nothing in it may describe a real person's lab. The hooks look for addresses, home folders, emails and keys in each commit and in everything you push. To have them look for your own machine and account names too, list those, one to a line, in `~/.config/lid-homelab/private-names`. The [privacy scan's design](docs/intent/privacy/privacy-design.md) has the details.

## License

MIT. The three typefaces of the page are under the SIL Open Font License (`lid_homelab/page_files/fonts-license.txt`).
