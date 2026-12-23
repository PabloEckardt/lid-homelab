# lid-homelab

A package for starting a homelab that agents build and you stay in charge of. You say what you want; an agent designs, builds and applies it; risky changes come to you; and for anything on the machine you can ask why it is there.

It is built on [Linked-Intent Development](https://github.com/jszmajda/lid): every change goes from design to requirements to tests to code, and the reasons are kept.

**It is not usable yet.** What exists is the design, the config file and its checks, and the scan that keeps private details out of this repo. The [high-level design](docs/high-level-design.md) says what is coming and in what order.

## Working on it

You need git and Python 3.11 or later. The `lid-homelab` command itself always uses `/usr/bin/python3`, which is new enough on Debian 12 and later and on Fedora, and too old on a Mac. There is nothing to install.

```sh
python3 tools/install-hooks                               # once per clone: scan commits and pushes
python3 -m unittest discover -s tests -t .                # the tests
bin/lid-homelab config check --file config.example.toml
```

This repo is public, so nothing in it may describe a real person's lab. The hooks look for addresses, home folders, emails and keys in each commit and in everything you push. To have them look for your own machine and account names too, list those, one to a line, in `~/.config/lid-homelab/private-names`. The [privacy scan's design](docs/intent/privacy/privacy-design.md) has the details.

## License

MIT
