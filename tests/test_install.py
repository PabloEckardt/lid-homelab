"""The installer's decisions that need no root and no real machine. tests/system covers what it does to one."""
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from lid_homelab import config, install, root

ROOT = Path(__file__).resolve().parent.parent


STOPPED = """
import sys, threading, time, types
from lid_homelab import cli

def say():
    while True:
        print("x" * 99, file=sys.stderr, flush=True)

def main(cfg):
    for _ in range(3):
        threading.Thread(target=say, daemon=True).start()
    time.sleep(0.05)
    sys.exit(0)
cli.service(types.SimpleNamespace(main=main))(None, None)
"""


class Services(unittest.TestCase):
    # @spec INSTALL-089
    def test_one_that_is_stopped_while_it_writes_to_its_log(self):
        """Python 3.11 aborts otherwise, nine times in ten."""
        for _ in range(8):
            self.assertEqual(subprocess.run([sys.executable, "-c", STOPPED], cwd=ROOT, stderr=subprocess.DEVNULL, timeout=60).returncode, 0)

    # @spec INSTALL-089
    def test_its_log(self):
        said = subprocess.run([sys.executable, "-c", "import sys, types\nfrom lid_homelab import cli\n"
                               "cli.service(types.SimpleNamespace(main=lambda cfg: print('one', '\u2026', '\\udc80', file=sys.stderr)))(None, None)"], cwd=ROOT, capture_output=True, timeout=60)
        self.assertEqual((said.returncode, said.stderr.decode()), (0, "one \u2026 \\udc80\n"))


    # @spec INSTALL-090
    def test_the_desk_runs_as_a_program_of_the_owners(self):
        """With SELinux on, sshd may take the owner to the page only then."""
        units, made = {}, mock.Mock(settings={"reader.account": "lidreader"})
        with mock.patch.multiple(install, folder=mock.DEFAULT, put=units.__setitem__, BOOTED="/nowhere"), mock.patch("builtins.print"):
            install.write_services(made, "alex", "lidagent", "lidreader")
        self.assertEqual(set(units), {install.DESK, install.HANDS, install.READER, install.ROOT})
        asked = {path: [line for line in text.splitlines() if "SELinuxContext" in line] for path, text in units.items()}
        # The minus lets it start where there is no such context.
        self.assertEqual(asked.pop(install.DESK), ["SELinuxContext=-unconfined_u:unconfined_r:unconfined_t:s0-s0:c0.c1023"])
        self.assertEqual(set(map(tuple, asked.values())), {()})
        self.assertIn("SELinuxContext", units[install.DESK].partition("[Service]")[2].partition("[Install]")[0])


class Processes(unittest.TestCase):
    # @spec INSTALL-064
    def test_what_a_process_has_started(self):
        p = subprocess.Popen(["sh", "-c", "sh -c 'sleep 30 & echo $!; wait' & wait"], stdout=subprocess.PIPE, text=True, start_new_session=True)
        try:
            inner = p.stdout.readline().strip()
            found = install.below(str(p.pid))
            self.assertIn(inner, found)
            self.assertEqual(len(found), 3)
            self.assertNotIn(str(os.getpid()), found)
            self.assertEqual((install.below("0"), install.below("")), (set(), set()))  # what systemd says of a service that is stopped
        finally:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            p.stdout.close()


class Decisions(unittest.TestCase):
    # @spec INSTALL-091
    def test_a_folder_that_others_can_write(self):
        def said(mode, uid=0):
            with mock.patch("os.lstat", return_value=mock.Mock(st_mode=mode, st_uid=uid)):
                return install.not_only_roots("/a b", "It")
        has_to = "It has to be a real folder that belongs to root and that only root can write"
        for mode in (0o040775, 0o040757, 0o041777):
            self.assertEqual(said(mode), f"{has_to}. This takes it from the others: sudo chmod go-w '/a b'")
        for mode, uid in ((0o040755, 1000), (0o040777, 1000), (0o120777, 0), (0o100666, 0)):  # someone else's, a link, a file
            self.assertEqual(said(mode, uid), has_to)

    # @spec INSTALL-002
    def test_supported_systems(self):
        def os_release(name, version):
            return f'PRETTY_NAME="x"\nID={name}\nVERSION_ID="{version}"\nID_LIKE=debian\n'
        for name, version, machine, family in (("debian", "12", "x86_64", "debian"), ("debian", "13", "aarch64", "debian"),
                                               ("fedora", "43", "x86_64", "fedora"), ("fedora", "44", "aarch64", "fedora")):
            self.assertEqual(install.system_family(os_release(name, version), machine), family)
        for name, version, machine in (("debian", "11", "x86_64"), ("fedora", "42", "x86_64"), ("ubuntu", "24.04", "x86_64"),
                                       ("arch", "", "x86_64"), ("debian", "13", "riscv64"), ("debian", "sid", "x86_64")):
            with self.subTest(name=name, version=version, machine=machine), self.assertRaises(install.Refused):
                install.system_family(os_release(name, version), machine)
        with self.assertRaises(install.Refused):
            install.system_family("", "x86_64")

    # @spec INSTALL-004
    def test_the_config_it_writes_is_accepted(self):
        for name in ("Alex", 'Al "the\\ex" O\'Hara', "Zoë 王"):
            got = config.parse(install.config_text("alex", name).encode())
            self.assertEqual((got["owner.name"], got["owner.account"]), (name, "alex"))
            self.assertEqual(got.given, {"format", "owner.name", "owner.account"})

    # @spec INSTALL-022
    def test_the_key_is_the_published_one(self):
        # The file whose fingerprint was compared with https://code.claude.com/docs/en/setup.md on 2026-12-23.
        key = (ROOT / "lid_homelab/claude-code.asc").read_bytes()
        self.assertEqual(hashlib.sha256(key).hexdigest(), "bd70a5e4a268002704024ceba7f8446024114e94f3f0bdd11c23a9e592be81c6")
        for text in (install.APT_SOURCE, install.DNF_REPO):
            self.assertIn("https://downloads.claude.ai/claude-code/", text)
        self.assertIn("signed-by=", install.APT_SOURCE)
        self.assertIn("gpgcheck=1", install.DNF_REPO)

    # @spec INSTALL-031
    def test_the_package_manager_is_not_stopped(self):
        ran = []

        def package_manager(*command, **kw):
            ran.append(command[0])
            for s in (signal.SIGINT, signal.SIGHUP):  # Ctrl-C, and a lost terminal
                os.kill(os.getpid(), s)
        before = [signal.getsignal(s) for s in (signal.SIGINT, signal.SIGHUP)]
        with mock.patch.object(install, "run", package_manager):
            install.install_packages("fedora", ["git"])
            install.install_packages("debian", ["git"])
        self.assertEqual(set(ran), {"dnf", "apt-get"})
        self.assertEqual([signal.getsignal(s) for s in (signal.SIGINT, signal.SIGHUP)], before)

    # @spec INSTALL-034
    def test_agent_commands_have_a_limit(self):
        with mock.patch.object(install, "run") as run:
            install.as_account("lidagent", "true")
        self.assertEqual(run.call_args.kwargs["timeout"], 180)

    # @spec INSTALL-056
    def test_mount_places(self):
        lines = (b"1 2 0:1 / /srv/B\xc3\xbcro/a\\040b\\134 rw - ext4 x rw\n"
                 b"1 2 0:1 / /srv/\xff\x0c\x0c rw - ext4 x rw\n1 2 0:1 / /srv/plain rw - ext4 x rw\n")
        self.assertEqual(root.mount_places(lines), ["/srv/Büro/a b\\", os.fsdecode(b"/srv/\xff\x0c\x0c"), "/srv/plain"])

    # @spec INSTALL-034
    def test_a_command_that_never_ends(self):
        start = time.monotonic()
        with self.assertRaises(install.Failed):
            install.run("sh", "-c", "sleep 50 & sleep 50", timeout=0.5)
        self.assertLess(time.monotonic() - start, 5)

    # @spec INSTALL-024
    def test_lid_is_the_version_this_repo_follows(self):
        self.assertIn(f"- Version: {install.LID_VERSION}\n", (ROOT / "AGENTS.md").read_text())
        self.assertRegex(install.LID_COMMIT, r"^[0-9a-f]{40}$")
        settings = json.loads(install.settings_text())
        self.assertEqual(set(settings["enabledPlugins"].values()), {True})


if __name__ == "__main__":
    unittest.main()
