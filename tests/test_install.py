# Unit tests of install.sh: python3 -m unittest discover -s tests
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../install.sh")
P = "openmediavault-gitplugins"

# The programs that install.sh must not really use here.
FAKES = {
    "id": 'echo "${FAKE_UID:-0}"',
    "dpkg-query": r'''for p; do :; done
cat "$FAKE/installed-$p" 2>/dev/null''',
    "curl": r'''while [ $# -gt 1 ]; do [ "$1" = --output ] && out=$2; shift; done
echo "$1" >>"$FAKE/asked"
case "$1" in *api.github.com*) f=release ;; *) f=package ;; esac
[ -e "$FAKE/$f" ] || { echo "curl: (22) 404" >&2; exit 22; }
cp "$FAKE/$f" "$out"''',
    "apt-get": r'''echo "$*" >>"$FAKE/apt"
[ -z "$(cat)" ] || echo "apt read the script" >>"$FAKE/apt"
case "$1" in
    update) exit "${FAKE_UPDATE:-0}" ;;
    install) [ -z "${FAKE_BROKEN:-}" ] || exit 100
        echo "installed 8.1.0" >"$FAKE/installed-openmediavault-gitplugins" ;;
esac''',
}


@unittest.skipUnless(shutil.which("dpkg-deb"), "needs dpkg-deb")
class Install(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        os.makedirs(self.tmp + "/bin")
        os.makedirs(self.tmp + "/work")
        for name, text in FAKES.items():
            with open("%s/bin/%s" % (self.tmp, name), "w") as f:
                f.write("#!/bin/sh\n" + text + "\n")
            os.chmod("%s/bin/%s" % (self.tmp, name), 0o755)
        self.have("openmediavault", "8.9.6-1")
        self.release(self.deb())

    def write(self, name, data):
        with open("%s/%s" % (self.tmp, name), "wb") as f:
            f.write(data)

    def have(self, package, version, status="installed"):
        self.write("installed-" + package, ("%s %s\n" % (status, version)).encode())

    def deb(self, package=P, version="8.1.0"):
        root = tempfile.mkdtemp(dir=self.tmp)
        os.chmod(root, 0o755)
        os.mkdir(root + "/DEBIAN")
        with open(root + "/DEBIAN/control", "w") as f:
            f.write("Package: %s\nVersion: %s\nArchitecture: all\nMaintainer: a <a@example.org>\n"
                    "Description: x\n" % (package, version))
        subprocess.check_call(["dpkg-deb", "-b", root, root + ".deb"], stdout=subprocess.DEVNULL)
        with open(root + ".deb", "rb") as f:
            return f.read()

    def release(self, data, **more):
        asset = {"name": P + "_8.1.0_all.deb", "size": len(data),
                 "digest": "sha256:" + hashlib.sha256(data).hexdigest(), **more}
        self.write("release", json.dumps({"tag_name": "v8.1.0", "assets": [asset]}).encode())
        self.write("package", data)

    def run_script(self, script=None, **env):
        """As in the README: the script comes from standard input."""
        if script is None:
            with open(SCRIPT, "rb") as f:
                script = f.read()
        p = subprocess.run(["sh"], input=script, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           env={"PATH": self.tmp + "/bin:" + os.environ["PATH"], "FAKE": self.tmp,
                                "TMPDIR": self.tmp + "/work", **env})
        self.assertEqual(os.listdir(self.tmp + "/work"), [], "temporary files are left")
        return p.returncode, p.stdout.decode()

    def apt(self):
        try:
            with open(self.tmp + "/apt") as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def refused(self, why, **env):
        code, output = self.run_script(**env)
        self.assertEqual(code, 1, output)
        self.assertIn("Not installed: ", output)
        self.assertIn(why, output)
        self.assertEqual(self.apt(), "")

    def test_install_and_again(self):
        code, output = self.run_script()
        self.assertEqual(code, 0, output)
        self.assertIn(P + " 8.1.0 is installed.", output)
        self.assertIn("install -y", self.apt())
        self.assertNotIn("apt read the script", self.apt())
        os.unlink(self.tmp + "/apt")
        code, output = self.run_script()
        self.assertEqual((code, self.apt()), (0, ""), output)
        self.assertIn("installed already", output)

    def test_update(self):
        self.have(P, "8.0.0")
        self.assertEqual(self.run_script()[0], 0)
        self.assertIn("install -y", self.apt())

    def test_no_downgrade(self):
        self.have(P, "8.1.0+git20270101000000.abcdef0")
        self.assertEqual((self.run_script()[0], self.apt()), (0, ""))

    def test_half_installed_is_repaired(self):
        self.have(P, "8.1.0", "half-configured")
        self.assertEqual(self.run_script()[0], 0)
        self.assertIn("install -y", self.apt())

    def test_wrong_system(self):
        self.refused("as root", FAKE_UID="1000")
        self.have("openmediavault", "7.7.24-7")
        self.refused("version 7.7.24-7 is installed")
        self.have("openmediavault", "8.9.6-1", "config-files")
        self.refused("not openmediavault 8")
        os.unlink(self.tmp + "/installed-openmediavault")
        self.refused("not openmediavault 8")

    def test_bad_downloads(self):
        good = self.deb()
        self.write("package", good[:-10])
        self.refused("incomplete")
        self.write("package", good[:-1] + b"x")
        self.refused("checksum")
        self.release(b"<html>" * 100)
        self.refused("not a Debian package")
        self.release(self.deb("openmediavault-other"))
        self.refused("wrong package: openmediavault-other 8.1.0")
        self.release(self.deb(version="8.0.9"))
        self.refused("wrong package: " + P + " 8.0.9")
        os.unlink(self.tmp + "/package")
        self.refused("could not be downloaded")

    def test_bad_releases(self):
        self.release(self.deb(), name="other.deb")
        self.refused("no package yet")
        self.release(self.deb(), digest=None)
        self.refused("no package yet")
        for text in (b"", b"<html>", b"[]", b'{"tag_name": "v1; reboot", "assets": []}'):
            self.write("release", text)
            self.refused("no package yet")
        os.unlink(self.tmp + "/release")
        self.refused("GitHub could not be reached")

    def test_apt_problems(self):
        code, output = self.run_script(FAKE_UPDATE="100")
        self.assertEqual(code, 0, output)
        os.unlink("%s/installed-%s" % (self.tmp, P))
        code, output = self.run_script(FAKE_BROKEN="1")
        self.assertEqual(code, 1)
        self.assertIn("safe to run this again", output)

    def test_part_of_the_script_does_nothing(self):
        with open(SCRIPT, "rb") as f:
            lines = f.read().splitlines(keepends=True)
        for count in range(5, len(lines)):
            self.run_script(b"".join(lines[:count]))
        self.assertFalse(os.path.exists(self.tmp + "/asked"))
        self.assertEqual(self.apt(), "")


if __name__ == "__main__":
    unittest.main()
