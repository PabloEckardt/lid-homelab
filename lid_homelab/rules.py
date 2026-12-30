"""The fixed rules of the risk check: what always needs the owner, told from changed lines, from a change's scripts and from paths.

Functions of text alone. An agent wrote that text, so no pattern may take long over any of it.
Design: docs/intent/risk/risk-design.md, "The rules"
"""
import functools
import posixpath
import re
import time

from .merge import plain

DATA, STORAGE, NETWORK, SECRETS, EXPOSURE, BACKUPS, POWER, MONEY, ITSELF, UNREAD, RIGHTS = (
    "deletes data", "touches storage", "touches the network or remote access", "touches secrets or logins", "opens something to other machines",
    "touches backups", "touches firmware, the kernel or power", "can cost money", "changes what decides about agents", "runs what cannot be read here", "hands out root's rights")
LONGEST = 1000  # characters of a line that is still looked at
EACH = 3        # findings of one reason that are named
TIME = 3        # seconds that one piece of work or one change is looked at
DOCUMENTS = (".md", ".txt", ".rst", ".adoc")
TESTS = re.compile(r"(?:^|/)(?:tests|__tests__)/|(?:^|/)test_[^/]{1,200}\.py$|_test\.(?:py|go)$|\.(?:test|spec)\.[cm]?[jt]sx?$")

AT = r"(?:^|(?<=[\s;&|(`'\"=/]))"  # where a command can begin, also after a path to it
END = r"(?![\w.-])"
SOME = r".{0,200}?"
OPTIONS = r"(?:-\S{1,40}\s{1,9}){0,6}"
LOOPBACK = r"(?!127\.|localhost|\[?::1\]?)"
SHELL = r"(?:(?:ba|z|da|k)?sh)"
FETCH = r"\b(?:curl|wget)\s"
NO_PORT = r"(?!(?:(?:[01]?\d|2[0-3]):(?:00|15|30|45)|0\d:\d\d|0:0|99[89]:99[89]|100[01]:100[01])[\"']?\s{0,9}(?:#|$))"  # a time of day, or a user and a group
PORT = r"(?:\d{2,5}|\$\{?\w{1,40}(?::?-\d{1,5})?\}?)"  # a number, or a variable that stands for one


def commands(*names):
    return rf"{AT}(?:{'|'.join(names)}){END}"


def services(*names):
    """Something done to one of these services, or to a timer or socket of theirs."""
    names = "|".join(names)
    looks = r"(?:status|is-active|is-enabled|is-failed|show|cat|list-[a-z-]{1,20})"
    return rf"\b(?:systemctl\s(?!\s{{0,9}}{OPTIONS}{looks}\s){SOME}|service\s{{1,9}})(?<![\w-])(?:{names})(?:@[\w-]{{0,40}})?(?:\.(?:service|socket|timer))?(?![\w-])"


def packages(*names):
    return rf"{AT}(?:apt|apt-get|dnf|yum)\s{SOME}\b(?:install|remove|purge|erase|autoremove|reinstall|upgrade)\s{SOME}(?<![\w./-])(?:{'|'.join(names)})(?![\w-])"


BACKUP_TOOLS = ("restic", "borg", "borgmatic", "rclone", "snapper", "timeshift", "duplicity", "kopia", "sanoid", "syncoid", "rsnapshot", "rdiff-backup", "btrbk", "duplicati", "bup")
RULES = [(why, re.compile("|".join(patterns))) for why, patterns in (
    (DATA, (commands("shred", "dropdb", "wipe"), rf"{AT}rm\s{{1,9}}{OPTIONS}-(?:[a-zA-Z]{{0,9}}[rR][a-zA-Z]{{0,9}}|-recursive){END}", rf"{AT}rm\s(?:[^\s;|&-]\S{{0,100}}\s{{1,9}}){{1,5}}-[a-zA-Z]{{0,9}}[rR][a-zA-Z]{{0,9}}{END}",
            rf"{AT}find\s{SOME}\s(?:-delete{END}|-exec(?:dir)?\s{{1,9}}(?:/\S{{1,20}}/)?(?:rm|shred){END})", rf"{AT}xargs\s{SOME}\b(?:rm|shred){END}",
            rf"{AT}rsync\s{SOME}\s--del", r"(?i:\b(?:drop|truncate)\s{1,9}(?:table|database|schema|index|column)\b|\bdelete\s{1,9}from\b)", rf"{AT}truncate\s{{1,9}}-", r"(?i:\btruncate\s{1,9}[\"'`\w.]{1,80}\s{0,9};)", rf"{AT}podman\s{SOME}\bsystem\s{{1,9}}reset\b", rf"{AT}(?:apt|apt-get|dpkg)\s{SOME}(?:\bpurge\b|--purge\b)",
            rf"{AT}git\s{{1,9}}(?:-[cC]\s{{1,9}}\S{{1,100}}\s{{1,9}}){{0,3}}clean{END}",
            rf"{AT}(?:docker|podman)(?:-compose)?\s{SOME}(?:\bprune\b|\bvolume\s{{1,9}}(?:rm|remove)\b|\b(?:rm|down)\s(?:[^\s-]\S{{0,60}}\s{{1,9}}|-\S{{1,40}}\s{{1,9}}){{0,4}}-(?:[a-z]{{0,5}}v[a-z]{{0,5}}|-volumes){END})", r"\brmtree\b")),
    (STORAGE, (commands(r"mkfs(?:\.\w{1,20})?", "mke2fs", "fdisk", "sfdisk", "gdisk", "sgdisk", "cfdisk", "parted", "partprobe", "wipefs", "blkdiscard", "hdparm", "mdadm", "cryptsetup", "zpool", "zfs", "btrfs",
                        "mkswap", "swapon", "swapoff", "losetup", "(?:pv|vg|lv)(?:create|remove|extend|reduce|change|resize|convert|rename)", "resize2fs", "xfs_growfs", "xfs_repair", "tune2fs", "growpart", "e2fsck", r"fsck(?:\.\w{1,20})?",
                        "umount", r"mount\.\w{1,20}", "exportfs"), rf"{AT}mount\s{{1,9}}(?:-|/|\"?\$|LABEL|UUID|\S{{1,100}}\s{{1,9}}/)", rf"{AT}dd\s{{1,9}}{SOME}\b(?:if|of)=",
               r"/etc/(?:fstab|crypttab|exports|mdadm|samba)", r"/dev/(?:sd|nvme|mmcblk|vd|xvd|md|dm-|mapper|disk)", r"^\s{0,80}What=/", rf"\bsystemctl\s{SOME}\w\.mount\b")),
    (NETWORK, (commands(r"iptables(?:-\w{1,20})?", r"ip6tables(?:-\w{1,20})?", "nft", "ufw", "firewall-(?:offline-)?cmd", "nmcli", "netplan", "ifconfig", "ifup", "ifdown", "brctl", "iwctl", "wg", "wg-quick",
                        "tailscale", "zerotier-cli", "openvpn", "hostnamectl", "resolvectl", "ssh-keygen", "ssh-copy-id"),
               rf"{AT}ip\s{{1,9}}{OPTIONS}(?:addr|address|a|link|l|route|r|rule|tunnel|netns|neigh)\s{{1,9}}(?:add|del|delete|set|change|replace|flush)\b", rf"{AT}route\s{{1,9}}{OPTIONS}(?:add|del)\b",
               r"/etc/(?:ssh|network|netplan|NetworkManager|systemd/network|systemd/resolved|nftables|firewalld|ufw|iptables|wireguard|openvpn|resolv\.conf|hosts|hostname|nsswitch|dnsmasq|unbound|bind)\b(?!\S{0,40}:ro\b)",
               r"authorized_keys|/\.ssh\b|\bsshd?_config\b|\bssh-(?:ed25519|rsa)\s{1,9}AAAA|^\s{0,80}(?:PermitRootLogin|PasswordAuthentication|AllowUsers|AllowGroups|PubkeyAuthentication|KbdInteractiveAuthentication)\s",
               services("sshd?", "networking", "NetworkManager", "systemd-networkd", "systemd-resolved", "nftables", "iptables", "firewalld", "ufw", "tailscaled?", "wg-quick", "openvpn(?:-client|-server)?", "zerotier-one",
                        "dnsmasq", "unbound", "bind9", "named", "avahi-daemon", "pihole-FTL", "adguardhome", "AdGuardHome"),
               packages("openssh-server", "network-manager", "NetworkManager", "ufw", "firewalld", "nftables", "tailscale", "wireguard(?:-tools)?", "openvpn", "dnsmasq", "unbound", "bind9?"), r"\bnet\.(?:ipv4|ipv6|core)\.")),
    (SECRETS, (rf"{AT}(?<!getent )passwd(?![\w.:-])", commands("chpasswd", "useradd", "adduser", "usermod", "userdel", "deluser", "groupadd", "gpasswd", "groupmod", "groupdel", "chage", "visudo", "htpasswd", "setcap"),
               r"/etc/(?:passwd|shadow|group|gshadow|sudoers|pam|security|login|ssl/private)\b(?!\S{0,40}:ro\b)",
               # a value, and neither a type, a call nor the name of a variable that holds it
               r"(?i:(?<![a-z])(?:[a-z0-9]{1,30}[_-]){0,3}(?:password|passwd|passphrase|secret|token|api_?key|private_?key|credential)s?[\"']?\s{0,9}(?:=\s{0,9}[\"'][^\"'$\s{][^\"']|:\s{1,9}[\"']?(?!\$|str\b|string\b|bytes\b|int\b|bool\b|float\b|optional|none\b|null\b|true\b|false\b|inherit\b|\d{1,9}\b|any\b)[^\s\"'{$!,)]))",
               r"(?i:(?:password|passwd|passphrase)[\"']?:\s{1,9}[\"']?\d{3})", rf"{FETCH}{SOME}(?<=\s)(?:-u|--user|--password)[= ]\s{{0,9}}[\"']?[\w.@-]{{1,60}}:[^\s$\"']", r"(?i:^\s{0,80}(?:wpa-)?psk\s{0,9}=\s{0,9}[^\s$])",
               r"(?:^|[\s\"'=])(?:[A-Z0-9]{1,30}_){0,4}(?:PASSWORD|PASSWD|PASS|PASSPHRASE|SECRET|TOKEN|API_?KEY|PRIVATE_?KEY)=[^\s$\"']",
               r"\s--(?:password|passwd|passphrase|token|secret|api-key)[= ]\s{0,9}[^\s$-]", rf"{AT}mysql(?:dump|admin)?\s{SOME}\s-p[^\s$]",
               rf"(?:>|{AT}(?:cp|mv|install|tee|chown|chgrp|chmod|cat|ln|rm)\s){SOME}/(?:[\w.-]{{1,60}}[_.-])?(?:password|passwd|secret|token|credentials?|private[_-]?key|api[_-]?key)s?(?:\.\w{{1,10}})?(?=[\s\"';)]|$)", r"\.netrc|\.pgpass|\bid_(?:rsa|ed25519|ecdsa)\b",
               rf"{AT}chmod\s{{1,9}}{OPTIONS}(?:0?[46][0-7]{{3}}\b|[0-7]{{0,3}}[2367]\b|[ugoa]{{0,4}}[+=][rwxX]{{0,4}}s|[ug]{{0,2}}[oa][ugoa]{{0,4}}[+=][rx]{{0,2}}w)")),
    (EXPOSURE, (r"(?<![\d.])0\.0\.0\.0(?![\d.]|/0)", r"\[::\]", r"\s(?:--?(?:host|bind|listen|address|bind-address|listen-address)[= ])\s{0,9}[\"']?(?:::|\*)(?![\w:])", commands("cloudflared", "ngrok", "caddy", "certbot", "frpc", "frps", "traefik", "autossh"),
                r"--net(?:work)?[= ]host\b", r"\bnetwork_mode:\s{0,9}[\"']?host\b", r"--publish-all\b", rf"{AT}(?:docker|podman)\s{SOME}\s-(?:[a-z]{{0,5}}P)\b", rf"{AT}(?:docker|podman)\s{SOME}\s(?:-[a-z]{{0,3}}p\s{{0,9}}|--publish[= ]\s{{0,9}})[\"']?{LOOPBACK}(?:[\w.\[\]:]{{2,60}}:)?{PORT}:{PORT}", r"^\s{0,80}Network=host\b",
                rf"{AT}(?:docker|podman)\s{SOME}\s(?:-p|--publish)[= ]\s{{0,9}}[\"']?{PORT}(?:[\"'\s/]|$)", rf"^\s{{0,80}}ports:\s{{0,9}}\[(?:[^\]]{{0,200}},)?\s{{0,9}}[\"']?{LOOPBACK}[\d$]", r"^\s{0,80}(?:-\s{1,9})?published:\s{0,9}[\"']?\d",
                rf"^\s{{0,80}}-\s{{1,9}}[\"']?{LOOPBACK}{NO_PORT}(?:(?:\d{{1,3}}(?:\.\d{{1,3}}){{3}}|\$\{{?\w{{1,40}}\}}?):)?{PORT}(?:-\d{{1,5}})?:{PORT}(?:-\d{{1,5}})?(?:/(?:tcp|udp))?[\"']?\s{{0,9}}(?:#|$)",
                rf"^\s{{0,80}}PublishPort={LOOPBACK}", rf"^\s{{0,80}}Listen(?:Stream|Datagram)={LOOPBACK}[^/@\s]",
                r"^\s{0,80}listen\s{1,9}(?!127\.|localhost|\[::1\]|unix:)[\d*\[]", r"(?i:(?:\b|_)listen(?:_?addr(?:ess(?:es)?)?)?\s{0,9}[=:]\s{0,9}[\"']?(?:\*|0\.0|::(?!1)|:\d|[\"']{2}))", rf"\s-m\s{{1,9}}http\.server\b(?!{SOME}(?:127\.|localhost))", r"\bHTTPServer\(\s{0,9}\(\s{0,9}(?:\"\"|'')", rf"(?i:\bTCP6?-LISTEN:)(?!{SOME}bind=127\.)",
                rf"{AT}ssh\s{SOME}(?<=\s)-(?:[a-zA-Z]{{0,6}}R)\b", r"/etc/(?:nginx|caddy|apache2|httpd|haproxy|traefik)\b", services("nginx", "caddy", "apache2", "httpd", "haproxy", "traefik", "cloudflared"),
                packages("nginx", "caddy", "apache2", "httpd", "haproxy", "traefik", "certbot", "cloudflared", "samba", "nfs-kernel-server", "nfs-utils", "vsftpd"))),
    (BACKUPS, (commands(*BACKUP_TOOLS), services(*BACKUP_TOOLS, r"[\w-]{0,40}back-?up[\w-]{0,40}"), packages(*BACKUP_TOOLS), r"(?i:/(?:[\w.]{1,40}[-_]){0,4}back-?ups?(?![a-z])[\w./-]{0,60})", r"(?i:\bback-?up[\w-]{0,40}\.(?:service|timer|sh)\b)")),
    (POWER, (commands("fwupdmgr", "flashrom", r"grub[\w-]{0,20}", "update-grub", "dracut", "update-initramfs", "mkinitcpio", "kexec", "modprobe", "insmod", "rmmod", "depmod", "dkms", "sysctl", "reboot", "poweroff",
                      "halt", "shutdown", "telinit", "rtcwake", "ipmitool", "efibootmgr", "bootctl", "rpi-update", "rpi-eeprom-(?:update|config)"), rf"{AT}init\s{{1,9}}[0-6]\b",
             rf"\bsystemctl\s{{1,9}}{OPTIONS}(?:reboot|poweroff|halt|suspend|hibernate|kexec|rescue|emergency|isolate|set-default|soft-reboot)\b", r"\b(?:reboot|poweroff|halt|kexec|rescue|emergency|soft-reboot)\.target\b",
             r"(?<![\w.-])/boot\b", r"/etc/(?:default/grub|modprobe|modules|sysctl|dracut|initramfs|udev)", r"(?<![\w.-])/sys/|/proc/sys\b", packages(r"linux-[\w.-]{1,40}", r"kernel(?:-[\w.-]{1,40})?", r"[\w-]{0,30}firmware[\w-]{0,30}", "grub[\\w-]{0,20}"))),
    (MONEY, (rf"{AT}(?:aws|gcloud|az|doctl|hcloud|terraform|tofu|pulumi|linode-cli|flyctl|vultr-cli)\s{{1,9}}[\w-]",)),
    (ITSELF, (r"/(?:etc|usr/local/lib|usr/local/bin|var/lib|run)/lid-homelab", r"\blid-homelab(?:-\w{1,20})?\.service\b", r"\blid-homelab(?:-(?:desk|hands|reader|root)|-?\*)", r"\blid-homelab\s{1,9}(?:install|uninstall|trust)\b",
              r"/etc/claude-code\b|\bmanaged-settings\b", packages("claude-code"))),
    (UNREAD, (commands("eval"), rf"{FETCH}{SOME}\|\s{{0,9}}(?:(?:sudo|exec|nohup|/usr/bin/env|env)\s{{1,9}}(?:-u\s{{1,9}}\S{{1,40}}\s{{1,9}})?{OPTIONS}){{0,3}}(?:\w{{1,40}}=(?:\"[^\"]{{0,100}}\"|'[^']{{0,100}}'|\S{{0,100}})\s{{1,9}}){{0,4}}(?:/\S{{1,40}}/)?(?:{SHELL}{END}|(?:python3?|perl|node|ruby)(?:\s{{1,9}}-(?=\s|$)|\s{{0,9}}(?:$|[;&|])))",
              rf"{AT}(?:{SHELL}|source|\.)\s{{1,9}}{OPTIONS}<\(", rf"{AT}(?:{SHELL}|python3?|perl)\s{{1,9}}-\w{{0,5}}[ce]\s{{1,9}}[\"']?\$\(\s{{0,9}}(?:curl|wget)\b",
              r"\bbase64\s{1,9}(?:-\S{0,9}[dD]|--decode)", r"\bxxd\s{1,9}-\S{0,9}r")),
    (RIGHTS, (r"/(?:docker|podman)\.sock\b", r"\s--privileged\b(?!=false)", r"^\s{0,80}privileged:\s{0,9}[\"']?true\b", r"--cap-add[= ]\s{0,9}[\"']?(?:CAP_)?(?:ALL|SYS_ADMIN|SYS_MODULE|SYS_RAWIO|SYS_PTRACE)\b",
               r"^\s{0,80}-\s{1,9}(?:CAP_)?(?:ALL|SYS_ADMIN|SYS_MODULE|SYS_RAWIO)\s{0,9}$")),
)]


def owned(names):
    """A pattern for the lab's own names of what decides: its accounts and folders, as the config has them."""
    return re.compile("|".join(rf"(?<![\w-]){re.escape(n)}(?![\w-])" for n in names)) if names else None


def find(text, where, own=None, first=1, until=None):
    """[(reason, what was found)] in the lines of a text; `where` names it. A line that ends in a backslash goes on in the next."""
    found, whole, begins = [], "", None
    made = set(re.findall(r"\b(\w{1,40})=\"?\$\(\s{0,9}mktemp\b", text))  # folders and files that a script made for itself
    for number, line in enumerate(text.split("\n"), first):
        if until and time.monotonic() > until:  # @spec RISK-017
            return found + [(UNREAD, f"more than can be looked at in time ({where}, line {number})")]
        begins = begins if whole else number
        if not whole and line.lstrip().startswith("#"):
            continue
        if line.endswith("\\") and len(whole) < LONGEST:
            whole += line[:-1] + " "
            continue
        whole, line = "", whole + line
        found += look(line, f"{where}, line {begins}", own, made)
    return found + (look(whole, f"{where}, line {begins}", own, made) if whole else [])


def look(line, where, own=None, made=()):
    if len(line) > LONGEST:
        return [(UNREAD, f"a line of {len(line)} characters ({where})")]
    if made:
        line = CLEARS.sub(lambda m: "" if m[2] in made else m[0], line)
    hits = [(why, hit[0]) for why, pattern in RULES if (hit := pattern.search(line))]
    if own and (hit := own.search(line)):
        hits.append((ITSELF, hit[0]))
    if ran := runs_a_download(line):
        hits.append((UNREAD, ran))
    return [(why, f"{plain(what.strip(), 80)} ({where})") for why, what in hits]


# Removing one folder and nothing beside it: up to the end of the command, or of the quotes around it as in trap '…' EXIT.
CLEARS = re.compile(r"""\brm\s{1,9}-[a-zA-Z]{1,9}\s{1,9}(?:--\s{1,9})?(")?\$\{?(\w{1,40})\}?(?(1)")(?=(?:["']\s{0,9}[A-Z0-9]|["']?\s{0,9}(?:$|[;&|])))""")
KEPT_AS = re.compile(r"(?:\s-[a-zA-Z]{0,5}[oO]|\s--output(?:-document)?|>)[= ]?\s{0,9}([^\s;&|]{2,100})|https?://[^\s\"'?#]{0,200}/([^\s\"'?#/;&|]{2,100})")
RUNNERS = {"sh", "bash", "zsh", "dash", "ksh", "python", "python3", "perl", "chmod", "source", ".", "exec", "sudo", "env"}


def runs_a_download(line):
    """What a line runs that it has fetched a moment before, or None. Not one pattern: each step looks at the line once."""
    if not re.search(FETCH, line):
        return None
    first, *later = re.split(r"&&|\|\||;", line)
    kept = {posixpath.basename(name.strip("\"'")) for found in KEPT_AS.findall(line)[:20] for name in found if name} - {""}
    for part in later[:20] if kept else ():
        words = [word.strip("\"'") for word in part.split()[:12]]
        names = {posixpath.basename(word) for word in words}
        if words and (posixpath.basename(words[0]) in RUNNERS and kept & names or "/" in words[0] and posixpath.basename(words[0]) in kept):
            return part
    return None


def reasons(found):
    """One sentence for each reason, with the first few things that were found."""
    by = {}
    for why, what in found:
        by.setdefault(why, []).append(what)
    return [f"It {why}: {'; '.join(what[:EACH])}{f'; and {len(what) - EACH} more' if len(what) > EACH else ''}." for why, what in by.items()]


# ---- What is judged ----

# @spec RISK-010, RISK-016
@functools.lru_cache(maxsize=20000)
def of_path(path, own=()):
    """[(reason, what was found)] that a scope's path gives by itself."""
    return look("/" + path, "its scope", owned(own))


def of_card(card, own=()):
    """Reasons that a card's scope gives."""
    return reasons([hit for path in card["scope"] if not path.lower().endswith(DOCUMENTS) for hit in of_path(path, tuple(own))])


HUNK = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def runs(diff):
    """(file, "added to" or "taken out of", number of the first line, text) of each run of changed lines in what git diff gives; and the
    files that are not text, as (file, None, 0, "")."""
    name, old, new, left = "", 0, 0, [0, 0]
    run = None
    for line in diff.split("\n"):
        sign = line[:1]
        if left[0] > 0 or left[1] > 0:  # in a hunk, whose head says how many lines it has: a changed line can look like a head
            if sign == "\\":
                continue
            if run and run[4] != sign:
                yield (*run[:3], "\n".join(run[3]))
                run = None
            if sign in "+-" and sign:
                at = new if sign == "+" else old
                run = run or (name, "added to" if sign == "+" else "taken out of", at, [], sign)
                run[3].append(line[1:])
            if sign != "+":
                old, left[0] = old + 1, left[0] - 1
            if sign != "-":
                new, left[1] = new + 1, left[1] - 1
            continue
        if sign == "\\":
            continue
        if run:
            yield (*run[:3], "\n".join(run[3]))
            run = None
        if head := HUNK.match(line):
            old, new = int(head[1]), int(head[3])
            left = [int(head[2] or 1), int(head[4] or 1)]
        elif line.startswith("diff --git "):
            name = line[11:].split(" b/")[-1]
        elif line.startswith(("--- a/", "+++ b/", '--- "a/', '+++ "b/')):
            name = line[4:].strip('"\t')[2:]
        elif line.startswith("Binary files "):
            yield name, None, 0, ""
    if run:
        yield (*run[:3], "\n".join(run[3]))


# @spec RISK-018
def is_test(path):
    """Whether a file of the lab repo is a test, whose lines the model reads and no rule. A walk chooses names, so none that leads to the machine counts."""
    return not path.startswith("changes/") and bool(TESTS.search(re.sub(r"^services/[^/]*/", "", path)))


# @spec RISK-012, RISK-014, RISK-015
def of_work(diff, own=()):
    """Reasons that the changes of a merge give, as git diff has them."""
    own = owned(own)
    found, unread, until = [], [], time.monotonic() + TIME
    for name, what, first, text in runs(diff):
        if what is None:
            unread.append(plain(name))
        elif not name.lower().endswith(DOCUMENTS) and not is_test(name):
            found += find(text, f"{what} {plain(name)}", own, first, until)
    return reasons(found) + ([f"It changes files that are not text: {', '.join(unread[:EACH])}{' and more' if len(unread) > EACH else ''}."] if unread else [])


# @spec RISK-013
def of_change(package, own=()):
    """Reasons that a change for the machine gives."""
    own, until = owned(own), time.monotonic() + TIME
    found = [hit for path in package["touches"] for hit in look(path, "what it touches", own)]
    for name in ("do", "check", "undo"):
        found += find(package[name], name, own, until=until)
    for path, file in package["files"].items():
        found += find(file["text"], plain(path), own, until=until)
    return reasons(found)
