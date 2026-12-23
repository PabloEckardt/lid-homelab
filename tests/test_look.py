"""The look, against stand-ins for the programs it asks. Nothing here asks the real machine."""
import os
import stat
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from lid_homelab import look

SS = """\
tcp LISTEN 0 128 0.0.0.0:22 0.0.0.0:* ino:1 sk:1 cgroup:/system.slice/sshd.service <->
tcp LISTEN 0 128 [::]:22 [::]:* ino:1 sk:1 cgroup:/system.slice/sshd.service v6only:1 <->
tcp LISTEN 0 128 *:8096 *:* uid:990 ino:2 sk:2 cgroup:/system.slice/films.service <->
udp UNCONN 0 0 0.0.0.0:1900 0.0.0.0:* uid:990 ino:3 sk:3 cgroup:/system.slice/films.service <->
tcp LISTEN 0 128 127.0.0.1:5432 0.0.0.0:* ino:4 sk:4 cgroup:/system.slice/system-postgresql.slice/postgresql@15-main.service <->
tcp LISTEN 0 128 127.0.0.53%lo:53 0.0.0.0:* ino:5 sk:5 cgroup:/system.slice/systemd-resolved.service <->
tcp LISTEN 0 128 [::1]:631 [::]:* ino:6 sk:6 cgroup:/system.slice/cups.service <->
tcp LISTEN 0 128 0.0.0.0:8787 0.0.0.0:* uid:1000 ino:7 sk:7 cgroup:/user.slice/user-1000.slice/user@1000.service/app.slice/board.service/inner <->
tcp LISTEN 0 128 0.0.0.0:9999 0.0.0.0:* uid:0 ino:8 sk:8 cgroup:/user.slice/user-1000.slice/session-3.scope <->
tcp LISTEN 0 128 0.0.0.0:6666 0.0.0.0:* uid:65534 ino:9 sk:9 cgroup:/user.slice/user-1001.slice/user@1001.service/app.slice/tunnel.service <->
tcp LISTEN 0 128 0.0.0.0:6667 0.0.0.0:* uid:65534 ino:9 sk:9 cgroup:/user.slice/user-1001.slice/user@1001.service/x\x0ctcp LISTEN 0 128 0.0.0.0:22 0.0.0.0:* ino:1 sk:1 cgroup:/system.slice/backup.service <->
tcp LISTEN 0 128 0.0.0.0:8200 0.0.0.0:* ino:12 sk:12 cgroup:/system.slice/media.service <->
tcp LISTEN 0 128 *:9090 *:* ino:10 sk:10 cgroup:/init.scope <->
tcp LISTEN 0 128 0.0.0.0:\u00b2 0.0.0.0:* ino:11 sk:11 cgroup:/system.slice/odd.service <->
tcp LISTEN 0
"""
UNITS = [("sshd.service", "/usr/lib/systemd/system/sshd.service", "", "OpenSSH"), ("films.service", "/usr/lib/systemd/system/films.service", "", "Film server"),
         ("postgresql@15-main.service", "/usr/lib/systemd/system/postgresql@.service", "", "PostgreSQL"), ("tunnel.service", "/etc/systemd/system/tunnel.service", "", "A $(tunnel) = \x1b[2J\nActiveState=failed"),
         ("backup.timer", "/etc/systemd/system/backup.timer", "", "Nightly\nActiveState=active"), ("logrotate.timer", "/usr/lib/systemd/system/logrotate.timer", "", "Logs"),
         ("sync.timer", "/etc/systemd/system/sync.timer", "", "t"), ("sync.service", "/etc/systemd/system/sync.service", "", "s"),
         ("notes.service", "/run/systemd/generator/notes.service", "/etc/containers/systemd/notes.container", "Notes"),
         ("systemd-backup.service", "/etc/systemd/system/systemd-backup.service", "", "Own"), ("ssh.socket", "/usr/lib/systemd/system/ssh.socket", "", "s\nListen=0.0.0.0:22 (Stream)"),
         ("cockpit.socket", "/usr/lib/systemd/system/cockpit.socket", "", "Web console\nListen=/run/c (Stream)\nListen=[::]:9090 (Stream)\nListen=127.0.0.1:9091 (Stream)"),
         ("cups.socket", "/usr/lib/systemd/system/cups.socket", "", "Printing\nListen=127.0.0.1:631 (Stream)"), ("media.service", "/usr/lib/systemd/system/media.service", "", "m"),
         ("lid-homelab-desk.service", "/etc/systemd/system/lid-homelab-desk.service", "", "desk")]
UID = 1000


class Look(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bin, self.home, self.log = Path(tmp.name, "bin"), Path(tmp.name, "home"), Path(tmp.name, "log")
        self.bin.mkdir()
        self.home.mkdir()
        patch = mock.patch.dict(os.environ, {"PATH": f"{self.bin}:/usr/bin:/bin"})
        patch.start()
        self.addCleanup(patch.stop)
        user = [("board.service", f"{self.home}/.config/systemd/user/board.service", "", "Board"), ("films.service", f"{self.home}/.config/systemd/user/films.service", "", "My films"),
                ("cards.service", "/run/user/1000/systemd/generator/cards.service", f"{self.home}/.config/containers/systemd/cards.container", "Cards"), ("pipewire.service", "/usr/lib/systemd/user/pipewire.service", "", "Sound")]
        for name, units in (("system", UNITS), ("user", user)):
            Path(tmp.name, name + ".list").write_text("".join(f"{u[0]} loaded active running {u[3][:9]}\n" for u in units))
            Path(tmp.name, name + ".show").write_text("\n".join(f"Id={i}\nDescription={d}\nFragmentPath={f}\nSourcePath={s}\n" for i, f, s, d in units))
        Path(tmp.name, "ss").write_text(SS)
        self.program("systemctl", f'which=system; [ "$1" = --user ] && {{ which=user; shift; }}; case $1 in list-units) case "$*" in *failed*) ;; *) exit 8;; esac; cat {tmp.name}/$which.list;; show) cat {tmp.name}/$which.show;; *) exit 9;; esac')
        self.program("ss", f"cat {tmp.name}/ss")
        self.program("systemd-detect-virt", "echo none; exit 1")
        self.docker(r"photos\timmich:v2\t0.0.0.0:2283->2283/tcp\tUp 3 days\nsystemd-notes\tn\t\tUp 1 hour\nmail\tm\t\tExited (1) 2 days ago\nonce\to\t\tExited (0) 1 year ago\n")
        self.program("podman", "echo asked; exit 1")

    def program(self, name, script):
        path = self.bin / name
        path.write_text(f'#!/bin/sh\necho "{name} $*" >> {self.log}\n{script}\n')
        path.chmod(path.stat().st_mode | stat.S_IXUSR)

    def docker(self, listed, version="Docker version 29"):
        self.program("docker", f"case \"$*\" in --version) echo '{version}';; *-a*) printf '{listed}';; esac")

    def look(self):
        return look.look(str(self.home), UID)

    def names(self, got):
        return [s["name"] for s in got["services"]]

    # @spec ONBOARD-014, ONBOARD-015, ONBOARD-016
    def test_what_it_asks_about(self):
        got = self.look()
        self.assertEqual(self.names(got), ["backup", "board", "cards", "cockpit", "films", "films (your account)", "mail", "media", "notes", "photos", "sync", "systemd-backup", "tunnel"])
        about = {s["name"]: s["about"] for s in got["services"]}
        self.assertEqual(about["films"], "service, Film server, udp 1900, tcp 8096")
        self.assertEqual(about["films (your account)"], "service, My films")
        self.assertEqual(about["mail"], "container, m, Exited (1) 2 days ago")
        self.assertEqual(about["cockpit"], "socket, Web console, tcp 9090")
        self.assertEqual(about["photos"], "container, immich:v2, 0.0.0.0:2283-?2283/tcp")
        self.assertEqual(about["tunnel"], "service, A ?(tunnel) ? ??2J, has failed")
        self.assertEqual(about["backup"], "timer, Nightly")
        self.assertEqual(got["ports"], ["tcp 8787: board, of your own account", "tcp 9090: cockpit", "udp 1900, tcp 8096: films", "tcp 8200: media", "tcp 22: sshd",
                                        "tcp 6666, tcp 6667: a program of the account nobody", "tcp 9999: a program of the account root"])
        self.assertEqual(got["unseen"], [])
        self.assertEqual(look.clean("x" * 200), "x" * 100)

    # @spec ONBOARD-011
    def test_it_only_reads(self):
        self.look()
        asked = self.log.read_text().splitlines()
        for line in asked:
            self.assertRegex(line, r"^(systemctl (--user )?(list-units|show) |ss -H |systemd-detect-virt|docker ps |docker --version)")
        self.assertFalse(any("podman" in line for line in asked))  # the owner has no containers there, and asking makes folders
        (self.home / ".local/share/containers/storage").mkdir(parents=True)
        self.program("podman", r"printf 'photos\tx\t\tUp\nweb\tnginx\t\tUp\n'")
        self.assertIn("web", self.names(self.look()))
        (self.home / ".local/share/containers/storage").rmdir()
        self.docker(r"photos\tx\t\tUp\n", "podman version 5")  # podman under docker's name
        self.log.unlink()
        self.look()
        self.assertNotIn("docker ps", self.log.read_text())

    # @spec ONBOARD-012
    def test_what_it_cannot_see(self):
        self.assertEqual(look.LIMIT, 10)
        self.program("docker", "echo 'permission denied \x1b[1m' >&2; exit 1")
        self.program("ss", "sleep 30")
        self.program("systemctl", '[ "$1" = --user ] && exit 1; echo "no systemd here" >&2; exit 1')
        began = time.monotonic()
        with mock.patch.object(look, "LIMIT", 0.5):
            got = self.look()
        self.assertLess(time.monotonic() - began, 5)
        self.assertEqual(got["services"], [])
        self.assertEqual(got["unseen"], ["open ports: ss did not answer within 0.5 seconds", "services: systemctl failed: no systemd here",
                                         "services of your own account: systemctl failed: status 1", "containers of docker: docker failed: permission denied ??1m"])
        with mock.patch.object(look, "LIMIT", 0.5), mock.patch.object(look, "disks", side_effect=ValueError("odd")):
            self.assertIn("disks: not understood (ValueError)", self.look()["unseen"])
        with mock.patch.dict(os.environ, {"PATH": str(self.home)}):
            self.assertIn("open ports: ss is not installed", self.look()["unseen"])

    # @spec ONBOARD-013
    def test_disks(self):
        asked = []

        def statvfs(place):
            asked.append(place)
            return os.statvfs_result((4096, 4096, 2 ** 20, 2 ** 19, 2 ** 18, 0, 0, 0, 0, 255))
        with mock.patch.object(look.os, "statvfs", statvfs):
            got = look.disks(UID, "/dev/sda1 / ext4 rw 0 0\n/dev/sda1 /var/x ext4 rw 0 0\nproc /proc proc rw 0 0\n/dev/loop3 /snap/x squashfs ro 0 0\n"
                             "tank/films /films zfs rw 0 0\nnas:/films /mnt/my\\040films nfs4 rw 0 0\n//nas/x /mnt/x cifs rw 0 0\ntmpfs /tmp tmpfs rw 0 0\n"
                             "/dev/sdz1 /srv/a\x0cb fuse.x rw,user_id=1001,group_id=1 0 0\nx:/y /srv/y fuse.sshfs rw,user_id=1001 0 0\nme:/y /mnt/own fuse.sshfs rw,user_id=1000 0 0\n"
                             "/dev/sdq1\x0c/forged\x0cext4\x0crw /srv/z fuse.x rw,user_id=1001 0 0\na:b /pool fuse.mergerfs rw,user_id=0 0 0\nodd\n")
        self.assertEqual(got, ["/: 4 GiB, 75% used", "/films: 4 GiB, 75% used", "/mnt/my films: a network share, nas:/films", "/mnt/x: a network share, //nas/x",
                               "/mnt/own: a network share, me:/y", "/pool: a pool of other disks, a:b"])
        self.assertEqual(asked, ["/", "/films"])
