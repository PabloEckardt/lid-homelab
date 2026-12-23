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
tcp LISTEN 0 128 0.0.0.0:9999 0.0.0.0:* uid:1000 ino:8 sk:8 cgroup:/user.slice/user-1000.slice/session-3.scope <->
"""
UNITS = [("sshd.service", "/usr/lib/systemd/system/sshd.service", "", "OpenSSH"), ("films.service", "/usr/lib/systemd/system/films.service", "", "Film server"),
         ("postgresql@15-main.service", "/usr/lib/systemd/system/postgresql@.service", "", "PostgreSQL"), ("tunnel.service", "/etc/systemd/system/tunnel.service", "", "A $(tunnel) = \x1b[2J\nActiveState=failed"),
         ("backup.timer", "/etc/systemd/system/backup.timer", "", "Nightly\nActiveState=active"), ("logrotate.timer", "/usr/lib/systemd/system/logrotate.timer", "", "Logs"),
         ("sync.timer", "/etc/systemd/system/sync.timer", "", "t"), ("sync.service", "/etc/systemd/system/sync.service", "", "s"),
         ("notes.service", "/run/systemd/generator/notes.service", "/etc/containers/systemd/notes.container", "Notes"),
         ("lid-homelab-desk.service", "/etc/systemd/system/lid-homelab-desk.service", "", "desk")]


class Look(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bin, self.home, self.log = Path(tmp.name, "bin"), Path(tmp.name, "home"), Path(tmp.name, "log")
        self.bin.mkdir()
        self.home.mkdir()
        patch = mock.patch.dict(os.environ, {"PATH": f"{self.bin}:/usr/bin:/bin"})
        patch.start()
        self.addCleanup(patch.stop)
        user = [("board.service", f"{self.home}/.config/systemd/user/board.service", "", "Board"), ("pipewire.service", "/usr/lib/systemd/user/pipewire.service", "", "Sound")]
        for name, units in (("system", UNITS), ("user", user)):
            Path(tmp.name, name + ".list").write_text("".join(f"{u[0]} loaded active running {u[3][:9]}\n" for u in units))
            Path(tmp.name, name + ".show").write_text("\n".join(f"Id={i}\nDescription={d}\nFragmentPath={f}\nSourcePath={s}\n" for i, f, s, d in units))
        Path(tmp.name, "ss").write_text(SS)
        self.program("systemctl", f'which=system; [ "$1" = --user ] && {{ which=user; shift; }}; case $1 in list-units) case "$*" in *failed*) ;; *) exit 8;; esac; cat {tmp.name}/$which.list;; show) cat {tmp.name}/$which.show;; *) exit 9;; esac')
        self.program("ss", f"cat {tmp.name}/ss")
        self.program("systemd-detect-virt", "echo none; exit 1")
        self.program("docker", r"printf 'photos\timmich:v2\t0.0.0.0:2283->2283/tcp\nsystemd-notes\tn\t\n'")
        self.program("podman", "echo asked; exit 1")

    def program(self, name, script):
        path = self.bin / name
        path.write_text(f'#!/bin/sh\necho "{name} $*" >> {self.log}\n{script}\n')
        path.chmod(path.stat().st_mode | stat.S_IXUSR)

    def names(self, got):
        return [s["name"] for s in got["services"]]

    # @spec ONBOARD-014, ONBOARD-015
    def test_what_it_asks_about(self):
        got = look.look(str(self.home))
        self.assertEqual(self.names(got), ["backup", "board", "films", "notes", "photos", "sync", "tunnel"])
        about = {s["name"]: s["about"] for s in got["services"]}
        self.assertEqual(about["films"], "service, Film server, udp 1900, tcp 8096")
        self.assertEqual(about["photos"], "container, immich:v2, 0.0.0.0:2283-?2283/tcp")
        self.assertEqual(about["tunnel"], "service, A ?(tunnel) ? ??2J, has failed")
        self.assertEqual(about["backup"], "timer, Nightly")
        self.assertEqual(got["ports"], ["tcp 8787: board", "udp 1900, tcp 8096: films", "tcp 22: sshd", "tcp 9999: by something that could not be named"])
        self.assertEqual(got["unseen"], [])
        self.assertEqual(look.clean("x" * 200), "x" * 100)

    # @spec ONBOARD-011
    def test_it_only_reads(self):
        look.look(str(self.home))
        asked = self.log.read_text().splitlines()
        for line in asked:
            self.assertRegex(line, r"^(systemctl (--user )?(list-units|show) |ss -H |systemd-detect-virt|docker ps )")
        self.assertFalse(any("podman" in line for line in asked))  # the owner has no containers there, and asking makes folders
        (self.home / ".local/share/containers/storage").mkdir(parents=True)
        self.program("podman", r"printf 'photos\tx\t\nweb\tnginx\t\n'")
        self.assertIn("web", self.names(look.look(str(self.home))))

    # @spec ONBOARD-012
    def test_what_it_cannot_see(self):
        self.program("docker", "echo 'permission denied \x1b[1m' >&2; exit 1")
        self.program("ss", "sleep 30")
        self.program("systemctl", '[ "$1" = --user ] && exit 1; echo "no systemd here" >&2; exit 1')
        began = time.monotonic()
        with mock.patch.object(look, "LIMIT", 0.5):
            got = look.look(str(self.home))
        self.assertLess(time.monotonic() - began, 5)
        self.assertEqual(got["services"], [])
        self.assertEqual(got["unseen"], ["open ports: ss did not answer within 0.5 seconds", "services: systemctl failed: no systemd here",
                                         "services of your own account: systemctl failed: status 1", "containers of docker: docker failed: permission denied ??1m"])
        with mock.patch.dict(os.environ, {"PATH": str(self.home)}):
            self.assertIn("open ports: ss is not installed", look.look(str(self.home))["unseen"])

    # @spec ONBOARD-013
    def test_disks(self):
        asked = []

        def statvfs(place):
            asked.append(place)
            return os.statvfs_result((4096, 4096, 2 ** 20, 2 ** 19, 2 ** 18, 0, 0, 0, 0, 255))
        with mock.patch.object(look.os, "statvfs", statvfs):
            got = look.disks("/dev/sda1 / ext4 rw 0 0\n/dev/sda1 /var/x ext4 rw 0 0\nproc /proc proc rw 0 0\n/dev/loop3 /snap/x squashfs ro 0 0\n"
                             "tank/films /films zfs rw 0 0\nnas:/films /mnt/my\\040films nfs4 rw 0 0\n//nas/x /mnt/x cifs rw 0 0\ntmpfs /tmp tmpfs rw 0 0\n")
        self.assertEqual(got, ["/: 4 GiB, 75% used", "/films: 4 GiB, 75% used", "/mnt/my films: a network share, nas:/films", "/mnt/x: a network share, //nas/x"])
        self.assertEqual(asked, ["/", "/films"])
