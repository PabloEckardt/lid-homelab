---
name: change
description: Write the change that a walk ships for the machine itself, as do, check and undo scripts that the owner reads, signs and has run as root. Use when a walk of a lid-homelab has to install, configure, start, move or remove something on the machine.
---

# Write a change

Merging changes the repo and not the machine. Whatever has to happen on the machine goes in your walk's own folder, `changes/<epic>/<walk>/`, which is always in your scope. After the merge the owner reads all of it on the page and signs it, and a helper runs it as root. You never run it yourself.

## The four files

`change.toml`:

```toml
touches = ["/etc/systemd/system/films.service"]
uses = ["services/films/films.service"]
```

- `touches`: every file and folder that `do` writes, moves or deletes, as absolute paths. The helper saves each before `do` runs and puts it back when the change fails. A file you leave out is not saved. Name single files, not `/etc` or a folder of data: more than 200 MiB is refused, and so is a mounted disk. Every folder on the way has to be root's own: inside a folder that a service or a person owns, nothing can be named but the folder itself.
- `uses`: files of this repo that the scripts read. `/**` at the end covers all below a folder. The scripts see these under the same paths, and nothing else of the repo.

`do` makes the change:

```bash
install -m 644 services/films/films.service /etc/systemd/system/films.service
systemctl daemon-reload
systemctl enable --now films.service
```

`check` ends with status 0 when the result is healthy, and changes nothing:

```bash
systemctl is-active --quiet films.service
curl --fail --silent --show-error --retry 10 --retry-connrefused http://localhost:8096/ > /dev/null
```

`undo` takes it back:

```bash
systemctl disable --now films.service || true
put-back
systemctl daemon-reload
```

`put-back` puts the saved files back at that moment. Without it they are put back after `undo` ends. This `undo` is for a service that `do` brings in. **For one that is there already,** look first at whether it is enabled and running, and have `undo` leave it so: `put-back`, `systemctl daemon-reload`, `systemctl restart films.service`.

## How they run

- Each runs with `bash -eu -o pipefail`: the first command that fails ends it. No input, no terminal, nobody to answer a question. `do` and `undo` have 30 minutes, `check` has 10.
- When `do` or `check` fails, or the power goes, `undo` runs. So **`undo` has to work after a `do` that stopped anywhere, and when it runs twice.**
- What a script leaves running in the background is ended. Start things through systemd or a container manager.
- Never restart the machine or `lid-homelab-root` in a script: that counts as a failure, and the change is taken back. Ask the owner to restart it afterwards.
- When `do` mounts something, `undo` has to unmount it before `put-back`.
- What they print is shown to the owner. Never print a secret, and never write one here: read it from where the owner keeps it, and `ask` them to put it there first.

## What makes a good one

- **Short and plain.** The owner reads every line of it, and every line of what it uses, before typing their password. It is at most 256 KiB of plain text.
- **`check` would fail if `do` had not run.** Look at what the owner cares about, that the service answers, and not only that a command ended well.
- **`undo` leaves nothing behind**: packages, accounts and firewall rules that `do` added are not in `touches`, so take them out yourself.
- **Data is never deleted in `do`.** Move it aside, and say in your report where it is.
- **A folder may be missing on the machine,** as `/etc/sysusers.d` can be. Have `do` make it first with `mkdir -p`. Name the file in `touches` and not the folder: one that was missing goes again with the file.
- Fetch programs from a fixed version, and compare them with a checksum that stands in the script.
- One change that would cut the owner off, to the network, ssh or the firewall, can pass its own check on the machine. Say so with `ask` before you write it.

Test what you can without root: `bash -n` on each script, `systemd-analyze verify` on a unit. Say in your report, under *Not checked*, what you could not test.
