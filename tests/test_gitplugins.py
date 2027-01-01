# Unit tests: python3 -m unittest discover -s tests
import contextlib
import glob
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True
TOOL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../usr/sbin/omv-gitplugins")
loader = importlib.machinery.SourceFileLoader("gitplugins", TOOL)
gp = importlib.util.module_from_spec(importlib.util.spec_from_loader("gitplugins", loader))
loader.exec_module(gp)

UUID = "11111111-2222-4333-8444-555555555555"
CONTROL = """Source: openmediavault-example
Homepage: https://example.org

Package: openmediavault-example
Architecture: all
Depends: openmediavault (>= 8.0),
         python3,
         ${misc:Depends}
Description: Example {{ 7*7 }} <b>plugin</b>
 Longer text.
 .
 End.
"""


def changelog(version, dist="unstable", package="openmediavault-example"):
    return ("%s (%s) %s; urgency=low\n\n  * Change in %s.\n\n -- A <a@example.org>  "
            "Wed, 30 Dec 2026 12:00:00 +0000\n\n" % (package, version, dist, version))


class Versions(unittest.TestCase):
    def test_order(self):
        ordered = ["0.9", "1.0~alpha2", "1.0~rc1", "1.0", "1.0-1", "1.0+git20261230.abc",
                   "1.0.1", "1.9", "1.10", "1:0.1"]
        for i, a in enumerate(ordered):
            for j, b in enumerate(ordered):
                self.assertEqual(gp.compare(a, b), (i > j) - (i < j), (a, b))

    def test_tags(self):
        for tag, version in {
                "v0.4.0_alpha2": "0.4.0~alpha2", "v8.2.2-1": "8.2.2-1", "8.0.11": "8.0.11",
                "v8.0.0_phase3.7": "8.0.0~phase3.7", "v1.0-rc1": "1.0~rc1", "1.0rc1": "1.0~rc1",
                "v1.0.0-beta.2": "1.0.0~beta.2", "debian/1%2.0-1": "1:2.0-1",
                "release-1.2": "1.2", "latest": None, "v": None, "vault": None}.items():
            self.assertEqual(gp.tag_version(tag), version, tag)

    def test_prerelease(self):
        self.assertTrue(gp.is_prerelease("0.4.0~alpha2"))
        self.assertTrue(gp.is_prerelease("8.0.0~phase3.7"))
        for version in ("1.0", "8.2.2-1", "1.0~deb13u1", "1.0~bpo13+1"):
            self.assertFalse(gp.is_prerelease(version))


class Choose(unittest.TestCase):
    TAGS = {"v1.9": "a", "v1.10": "b", "v2.0_alpha1": "c", "nightly": "d"}

    def choose(self, tags, heads=None, **repo):
        return gp.choose_ref(gp.Repo(**repo), ("main", heads or {"main": "m"}, tags))

    def test_newest_release(self):
        self.assertEqual(self.choose(self.TAGS), ("refs/tags/v1.10", "b", False))

    def test_prerelease_only_when_wanted(self):
        self.assertEqual(self.choose(self.TAGS, prerelease=True)[1], "c")
        with self.assertRaisesRegex(gp.Error, "only pre-releases"):
            self.choose({"v2.0_alpha1": "c"})

    def test_branches(self):
        self.assertEqual(self.choose({}), ("refs/heads/main", "m", True))
        self.assertEqual(self.choose(self.TAGS, {"main": "m", "dev": "x"}, branch="dev"),
                         ("refs/heads/dev", "x", True))
        with self.assertRaisesRegex(gp.Error, "no branch"):
            self.choose(self.TAGS, branch="gone")


class Releases(unittest.TestCase):
    def test_addresses(self):
        for url, expected in {
                "https://github.com/a/b.git": (
                    "https://api.github.com/repos/a/b/releases/tags/v1%2F2",
                    "https://github.com/a/b/releases/download/v1%2F2/"),
                "https://git.example.org:3000/sub/a/b": (
                    "https://git.example.org:3000/sub/api/v1/repos/a/b/releases/tags/v1%2F2",
                    "https://git.example.org:3000/sub/a/b/releases/download/v1%2F2/"),
                "https://example.org/b.git": None}.items():
            self.assertEqual(gp.release_urls(url, "v1/2"), expected)

    def test_files(self):
        names = ["openmediavault-example_1.0.beta1_arm64.deb", "openmediavault-example.deb",
                 "openmediavault-example_1.0.beta1_amd64.deb", "openmediavault-example-extra_1.deb",
                 "openmediavault-example_1.0.tar.gz", "../openmediavault-example_1.deb",
                 "openmediavault-example_1 {{ 7 }}.deb", "openmediavault-example-dbgsym_1_amd64.deb"]
        release = {"assets": [{"name": n, "size": 1} for n in names] + [{"name": None}]}
        self.assertEqual([x[0] for x in gp.release_files(release, "openmediavault-example", "amd64")],
                         ["openmediavault-example_1.0.beta1_amd64.deb", "openmediavault-example.deb"])
        self.assertEqual(gp.release_files({"assets": None}, "openmediavault-example", "amd64"), [])


class Metadata(unittest.TestCase):
    def test_package(self):
        package = gp.pick_package(gp.paragraphs(CONTROL))
        self.assertEqual(package["package"], "openmediavault-example")
        self.assertIn("python3", package["depends"])

    def test_refused_names(self):
        for name in ("samba", "openmediavault", "openmediavault-keyring", "openmediavault-salt"):
            with self.assertRaises(gp.Error):
                gp.pick_package(gp.paragraphs("Source: x\n\nPackage: %s\n" % name))

    def test_branch_version_sorts_between_releases(self):
        entries = gp.changelog_entries(changelog("0.3.1"))
        version = gp.build_version(entries, True, "abc1234def", 1798660000)
        self.assertTrue(gp.newer(version, "0.3.1") and gp.newer("0.3.2", version))
        later = gp.build_version(entries, True, "0000000def", 1798660001)
        self.assertTrue(gp.newer(later, version))

    def test_unreleased_branch_sorts_before_the_release(self):
        entries = gp.changelog_entries(changelog("0.4.0", "UNRELEASED") + changelog("0.3.1"))
        version = gp.build_version(entries, True, "abc1234def", 1798660000)
        self.assertTrue(gp.newer("0.4.0", version) and gp.newer(version, "0.3.1"))

    def test_text_can_not_be_a_template(self):
        self.assertEqual(gp.plain("a {{ 7*7 }} <b>c</b>\n"), "a 7*7 b c /b")

    def test_git_problem(self):
        self.assertIn("private", gp.git_problem("fatal: could not read Username for 'https://x'"))


class Pages(unittest.TestCase):
    ROOT = os.path.join(os.path.dirname(TOOL), "../share/openmediavault")

    def test_pages(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("needs python3-yaml")
        components, used = set(), set()
        for path in glob.glob(self.ROOT + "/workbench/*/*.yaml"):
            with self.subTest(path=os.path.basename(path)), open(path) as f:
                page = yaml.safe_load(f)
                if page["type"] == "component":
                    components.add(page["data"]["name"])
                elif page["type"] == "route":
                    used.add(page["data"]["component"])
        self.assertEqual(components, used)
        self.assertEqual(len(used), 6)

    def test_forms_load_their_values(self):
        """Without "editing" a form shows its defaults, and saves them."""
        try:
            import yaml
        except ImportError:
            self.skipTest("needs python3-yaml")
        found = {}
        for path in glob.glob(self.ROOT + "/workbench/route.d/*.yaml"):
            with open(path) as f:
                route = yaml.safe_load(f)["data"]
            if route["component"].endswith("-form-page"):
                found[route["url"]] = route.get("editing", False)
        self.assertEqual(found, {"/system/gitplugins/create": False,
                                 "/system/gitplugins/edit/:uuid": True,
                                 "/system/gitplugins/settings": True})

    def test_buttons(self):
        """What enables the buttons, and that a method exists for each."""
        try:
            import yaml
        except ImportError:
            self.skipTest("needs python3-yaml")
        with open(self.ROOT + "/workbench/component.d/omv-system-gitplugins-tabs-page.yaml") as f:
            tabs = yaml.safe_load(f)["data"]["config"]["tabs"]
        with open(self.ROOT + "/engined/rpc/gitplugins.inc") as f:
            rpc = f.read()
        found = {}
        for tab in tabs:
            for action in tab["config"]["actions"]:
                execute = action["execute"]
                request = execute.get("request") or \
                    execute.get("taskDialog", {}).get("config", {}).get("request")
                if request:
                    self.assertIn('registerMethod("%s")' % request["method"], rpc)
                    text = (action.get("text") or action["tooltip"])[3:-2]
                    found[tab["label"][3:-2], request["method"], text] = action.get("enabledConstraints")

        def selected(prop):
            return {"minSelected": 1, "maxSelected": 1,
                    "constraint": [{"operator": "truthy", "arg0": {"prop": prop}}]}
        self.assertEqual(found["Plugins", "install", "Install"], selected("caninstall"))
        self.assertEqual(found["Plugins", "install", "Update"], selected("canupdate"))
        self.assertEqual(found["Updates", "install", "Update"], selected("canupdate"))
        self.assertEqual(found["Updates", "updateAll", "Update all"], {"hasData": True})
        self.assertEqual(tabs[1]["config"]["store"]["proxy"]["get"]["method"], "getUpdates")

    def test_data_models(self):
        for path in glob.glob(self.ROOT + "/datamodels/*.json"):
            with self.subTest(path=os.path.basename(path)), open(path) as f:
                json.load(f)


def gp_publish(repo, state, version):
    gp.save(repo.uuid, {**state, "published": version})


class Files(unittest.TestCase):
    """With folders of its own, git instead of a server, and no root."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        for name in ("REPO", "STORE", "STATE", "BUILD", "LOGS"):
            path = os.path.join(self.tmp, name.lower())
            os.mkdir(path)
            self.patch(gp, name, path)
        self.patch(gp, "USER", None)
        self.patch(gp, "CONFIG", self.tmp + "/config.xml")
        self.patch(gp, "LOCK", self.tmp + "/lock")
        self.installed = ""
        self.patch(gp, "installed_version", lambda package: self.installed)
        self.patch(gp, "missing_dependencies", lambda depends: "")
        self.patch(gp, "other_sources", lambda package: [])
        self.patch(gp, "is_active", lambda unit: False)
        self.origin = self.tmp + "/origin"
        subprocess.check_call(["git", "init", "-q", "-b", "main", self.origin])
        # The server is a folder here.
        real = gp.clean_env
        self.patch(gp, "clean_env", lambda **more: real(**{**more, "GIT_ALLOW_PROTOCOL": "file"}))
        self.config()

    def patch(self, *args):
        p = mock.patch.object(*args)
        p.start()
        self.addCleanup(p.stop)

    def config(self, mail=False, **options):
        fields = {"uuid": UUID, "url": "file://" + self.origin, "package": "openmediavault-example",
                  **options}
        with open(self.tmp + "/config.xml", "w") as f:
            f.write("<config><system><email><enable>%d</enable></email><notification><notifications>"
                    "<notification><id>gitplugins</id><enable>1</enable></notification>"
                    "</notifications></notification></system><services><gitplugins><repositories>"
                    "<repository>%s</repository></repositories></gitplugins></services></config>"
                    % (mail, "".join("<%s>%s</%s>" % (k, v, k) for k, v in fields.items())))

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=a", "-c", "user.email=a@example.org", *args],
            cwd=self.origin, text=True).strip()

    def release(self, version, tag=None, control=CONTROL):
        os.makedirs(self.origin + "/debian", exist_ok=True)
        old = ""
        if os.path.exists(self.origin + "/debian/changelog"):
            with open(self.origin + "/debian/changelog") as f:
                old = f.read()
        for name, text in {"control": control, "changelog": changelog(version) + old,
                           "rules": "x"}.items():
            with open(self.origin + "/debian/" + name, "w") as f:
                f.write(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", version)
        self.git("tag", "-a", "-f", "-m", "x", tag or "v" + version.replace("~", "_"))
        return self.git("rev-parse", "HEAD")

    def check(self):
        return gp.check(gp.repos()[0])

    def row(self):
        return gp.row(gp.repos()[0])

    def test_check_and_update(self):
        self.assertEqual(self.row()["status"], "unchecked")
        commit = self.release("1.0")
        available = self.check()["available"]
        self.assertEqual((available["version"], available["commit"]), ("1.0", commit))
        self.assertEqual(self.row()["status"], "new")
        self.installed = "1.0"
        self.assertEqual(self.row()["status"], "ok")
        self.release("1.1")
        self.check()
        self.assertEqual((self.row()["status"], self.row()["available"]), ("update", "1.1"))
        text = gp.details(gp.repos()[0])
        self.assertIn("Change in 1.1.", text)
        self.assertNotIn("Change in 1.0.", text)

    def test_prerelease_option(self):
        self.release("1.0")
        self.release("1.1~beta1")
        self.assertEqual(self.check()["available"]["version"], "1.0")
        self.config(prerelease=1)
        self.assertEqual(self.check()["available"]["version"], "1.1~beta1")
        self.assertTrue(self.row()["prerelease"])

    def test_repository_can_not_turn_into_another_plugin(self):
        self.release("1.0")
        self.check()
        self.release("1.1", control=CONTROL.replace("-example", "-other"))
        self.assertIn("openmediavault-other", self.check()["error"])
        self.assertEqual(self.row()["status"], "error")
        self.assertFalse(self.row()["caninstall"])

    # A ready-made package instead of a build

    def deb(self, version="1.0", package="openmediavault-example", arch="all"):
        if not shutil.which("dpkg-deb"):
            self.skipTest("needs dpkg-deb")
        root = tempfile.mkdtemp(dir=self.tmp)
        os.mkdir(root + "/DEBIAN")
        with open(root + "/DEBIAN/control", "w") as f:
            f.write("Package: %s\nVersion: %s\nArchitecture: %s\nMaintainer: a <a@example.org>\n"
                    "Description: x\n" % (package, version, arch))
        subprocess.check_call(["dpkg-deb", "-b", root, root + ".deb"], stdout=subprocess.DEVNULL)
        with open(root + ".deb", "rb") as f:
            return f.read()

    def build_with(self, data, name="openmediavault-example_1.0_all.deb", **asset):
        """Run a build with a release that has this file. Returns the kept
        item and whether it was built."""
        asked = []

        def curl(url, *args, **_):
            asked.append(url)
            if "/api/" in url:
                if data is None:
                    raise gp.NoPackage("The requested URL returned error: 404")
                return json.dumps({"tag_name": "v1.0", "assets": [{
                    "name": name, "size": len(data), **asset,
                    "browser_download_url": "http://elsewhere.example.org/x.deb"}]}).encode()
            with open(args[args.index("--output") + 1], "wb") as f:
                f.write(data)
            return b""
        built = self.tmp + "/openmediavault-example_1.0_all.deb"
        with mock.patch.object(gp, "curl", curl), mock.patch.object(gp, "publish", gp_publish), \
                mock.patch.object(gp, "architecture", lambda: "amd64"), \
                mock.patch.object(gp, "release_urls", lambda url, tag: ("http://x/api/", "http://x/")), \
                mock.patch.object(gp, "build_package", return_value=built) as build:
            item = gp.do_build(gp.repos()[0])
        self.assertFalse([x for x in asked if "elsewhere" in x])
        return item, build.called

    def test_ready_made_package(self):
        self.release("1.0")
        data = self.deb()
        item, built = self.build_with(data)
        self.assertEqual((item["origin"], built), ("release", False))
        with open("%s/%s/%s" % (gp.STORE, UUID, item["file"]), "rb") as f:
            self.assertEqual(f.read(), data)
        self.assertEqual(self.row()["availableorigin"], "release")
        self.assertIn(item["sha256"], gp.details(gp.repos()[0]))
        self.assertIn("1.0", gp.load(UUID)["pins"])
        # Turned off afterwards: built from source, although it is here.
        self.config(buildonly=1)
        item, built = self.build_with(data)
        self.assertEqual((item["origin"], built), ("build", True))

    def test_unsuitable_packages_are_built(self):
        self.release("1.0")
        good = self.deb()
        for why, data, asset in (
                ("no suitable", None, {}),
                ("contains openmediavault-other 1.0", self.deb(package="openmediavault-other"), {}),
                ("contains openmediavault-example 1.1", self.deb("1.1"), {}),
                ("for arm64 systems", self.deb(arch="arm64"), {}),
                ("not a valid", good[:-20], {}),
                ("damaged or incomplete", good, {"size": len(good) + 1}),
                ("damaged", good, {"digest": "sha256:" + "0" * 64}),
                ("larger than", good, {"size": gp.MAX_PACKAGE + 1}),
                ("not a valid Debian", b"<html>", {})):
            with self.subTest(why):
                gp.save(UUID, {})
                with mock.patch.object(gp, "say") as say:
                    item, built = self.build_with(data, **asset)
                self.assertEqual((item["origin"], built), ("build", True))
                self.assertIn(why, " ".join(str(x) for x in say.call_args_list))

    def test_package_with_missing_dependencies_is_built(self):
        self.release("1.0")
        data = self.deb()
        with mock.patch.object(gp, "missing_dependencies", lambda depends: "libold"):
            self.assertTrue(self.build_with(data)[1])

    def test_branch_is_always_built(self):
        self.assertIsNone(gp.download_package(gp.Repo(url="https://example.org/a/b"),
                                              {"ref": "refs/heads/main"}))

    def test_moved_tag_blocks_builds(self):
        commit = self.release("1.0")
        state = self.check()
        state["pins"] = {"1.0": commit}
        gp.save(UUID, state)
        self.installed = "0.9"
        self.assertTrue(gp.auto_build_wanted(gp.repos()[0], state, 0))
        self.release("1.0")     # the same version again
        state = self.check()
        self.assertEqual(self.row()["status"], "changed")
        self.assertFalse(gp.auto_build_wanted(gp.repos()[0], state, 0))
        with mock.patch.object(gp, "build_package") as build, self.assertRaises(gp.Blocked):
            gp.do_build(gp.repos()[0])
        build.assert_not_called()
        # Accepted: the installed 1.0 is the one of the commit before.
        self.installed = "1.0"
        state["built"] = [{"version": "1.0", "commit": commit}]
        state["pins"] = {"1.0": state["available"]["commit"]}
        state["job"] = {"result": "failed", "blocked": True, "message": "",
                        "commit": state["available"]["commit"]}
        gp.save(UUID, state)
        self.assertEqual(self.row()["status"], "update")

    def test_automatic_builds(self):
        self.release("1.0")
        state, repo = self.check(), gp.repos()[0]
        self.assertFalse(gp.auto_build_wanted(repo, state, 0), "not installed")
        self.installed = "0.9"
        self.assertTrue(gp.auto_build_wanted(repo, state, 0))
        failed = dict(state, job={"result": "failed", "ended": 1000,
                                  "commit": state["available"]["commit"]})
        self.assertFalse(gp.auto_build_wanted(repo, failed, 2000), "just failed")
        self.assertTrue(gp.auto_build_wanted(repo, failed, 1000 + gp.RETRY))
        self.assertFalse(gp.auto_build_wanted(repo, dict(state, skip="1.0"), 0), "rolled back")
        self.installed = "1.0"
        self.assertFalse(gp.auto_build_wanted(repo, state, 0), "up to date")

    def test_rollback_target(self):
        state = {"built": [{"version": v} for v in ("1.2", "1.1", "1.0")]}
        self.assertEqual(gp.rollback_target(state, "1.2")["version"], "1.1")
        self.assertIsNone(gp.rollback_target(state, "1.0"))
        self.assertIsNone(gp.rollback_target(state, ""))

    def test_email_once(self):
        self.release("1.0")
        self.installed = "0.9"
        self.check()
        sent = []
        run = subprocess.run

        def fake(args, **kwargs):
            if args[0] == gp.SENDMAIL:
                sent.append(kwargs["input"].decode())
                return None
            return run(args, **kwargs)
        with mock.patch.object(subprocess, "run", fake):
            gp.notify()
            self.assertEqual(sent, [], "emails are off")
            self.config(mail=True)
            gp.notify()
            gp.notify()
            self.assertEqual(len(sent), 1)
            self.assertIn("version 1.0 is available", sent[0])
            self.release("1.1")
            self.check()
            gp.notify()
        self.assertEqual(len(sent), 2)

    def test_interrupted_job(self):
        self.release("1.0")
        state = self.check()
        state["job"] = {"result": "running"}
        gp.save(UUID, state)
        self.assertEqual(self.row()["status"], "failed")
        self.assertIn("interrupted", self.row()["notes"])

    def test_install_and_update_buttons(self):
        def can():
            row = self.row()
            return row["status"], row["caninstall"], row["canupdate"], row["hasupdate"]
        self.assertEqual(can(), ("unchecked", False, False, False))
        self.installed = "0.5"
        self.assertEqual(can(), ("unchecked", False, False, False))
        self.installed = ""
        commit = self.release("1.0")
        state = self.check()
        self.assertEqual(can(), ("new", True, False, False))
        self.installed = "0.9"
        self.assertEqual(can(), ("update", False, True, True))
        gp_publish(gp.repos()[0], state, "1.0")
        self.assertEqual(can(), ("updateready", False, True, True))
        failed = {"result": "failed", "message": "x", "commit": commit}
        gp.save(UUID, {**state, "job": failed})
        self.assertEqual(can(), ("failed", False, True, True))
        gp.save(UUID, {**state, "skip": "1.0"})
        self.assertEqual(can(), ("skipped", False, True, False), "only when asked for it")
        gp.save(UUID, {**state, "skip": "1.0", "job": failed})
        self.assertEqual(can(), ("failed", False, True, False))
        gp.save(UUID, {**state, "error": "no answer"})
        self.assertEqual(can(), ("error", False, False, False))
        gp.save(UUID, {**state, "pins": {"1.0": "0" * 40}})
        self.assertEqual(can(), ("changed", False, False, False))
        gp.save(UUID, {**state, "built": [{"version": "1.0", "commit": "0" * 40}]})
        self.installed = "1.0"
        self.assertEqual(can(), ("update", False, True, True), "from another commit")
        gp.save(UUID, {**state, "job": failed})
        self.assertEqual(can(), ("failed", False, False, False), "nothing newer")
        gp.save(UUID, state)
        self.assertEqual(can(), ("ok", False, False, False))
        self.installed = "1.1"
        self.assertEqual(can(), ("ok", False, False, False))
        self.installed = ""
        gp.save(UUID, {**state, "job": failed})
        self.assertEqual(can(), ("failed", True, False, False))

    def update_all(self, plugins, install, active=lambda unit: False):
        """plugins: {name: [installed, newest]}. install changes them."""
        repos = [gp.Repo(uuid=name, package=name) for name in plugins]
        out = io.StringIO()
        with mock.patch.multiple(
                gp, repos=lambda: repos, is_active=active, run_job=install,
                installed_version=lambda name: plugins[name][0],
                row=lambda repo: {"hasupdate": plugins[repo.package][0] not in
                                  ("", plugins[repo.package][1])}), \
                mock.patch.object(gp.time, "sleep"), contextlib.redirect_stdout(out):
            return gp.update_all(), out.getvalue()

    def test_update_all(self):
        plugins = {gp.PLUGIN: ["8.0.0", "8.1.0"], "z": ["1", "2"], "broken": ["1", "2"],
                   "current": ["2", "2"], "absent": ["", "2"], "a": ["1", "2"]}
        order = []

        def install(action, uuid):
            self.assertEqual(action, "install")
            order.append(uuid)
            if uuid == "broken":
                raise gp.Error("no {{ 7*7 }}")
            plugins[uuid][0] = plugins[uuid][1]
        ok, text = self.update_all(plugins, install)
        self.assertEqual(order, ["a", "broken", "z", gp.PLUGIN])
        self.assertFalse(ok)
        result = text.split("=== Result ===")[1]
        self.assertEqual(result, "\nUpdated:\n  a: 1 -> 2\n  z: 1 -> 2\n  %s: 8.0.0 -> 8.1.0\n"
                         "FAILED:\n  broken: %s\n" % (gp.PLUGIN, gp.plain("no {{ 7*7 }}")))
        self.assertEqual(gp.load(gp.ALL)["result"], "failed")
        del plugins["broken"]
        order.clear()
        ok, text = self.update_all(plugins, install)
        self.assertEqual((ok, order), (True, []))
        self.assertIn("up to date", text)
        self.assertEqual(gp.load(gp.ALL)["result"], "ok")

    def test_result_of_update_all(self):
        for state, code in (({"result": "ok"}, 0), ({"result": "failed"}, 2), ({}, None)):
            with mock.patch.object(gp, "start_job", lambda *args: gp.save(gp.ALL, state)), \
                    mock.patch.object(gp, "follow"):
                gp.save(gp.ALL, {"result": "ok"})
                if code is None:
                    self.assertRaisesRegex(gp.Error, "interrupted", gp.run_update_all)
                else:
                    self.assertEqual(gp.run_update_all(), code)

    def test_update_all_waits_for_another_job(self):
        """An automatic build of the same plugin must not count as its update."""
        for updated in (False, True):
            plugins, busy, order = {"a": ["1", "2"]}, [True, True, False], []

            def active(unit):
                if len(busy) == 1 and updated:
                    plugins["a"][0] = "2"
                return busy.pop(0) if busy else False

            def install(action, uuid):
                self.assertEqual(busy, [])
                order.append(uuid)
                plugins[uuid][0] = "2"
            ok, text = self.update_all(plugins, install, active)
            self.assertTrue(ok)
            self.assertEqual(order, [] if updated else ["a"])
            self.assertIn("a: 1 -> 2", text)

    def test_list_is_json(self):
        self.release("1.0")
        self.check()
        self.assertNotIn("{{", json.dumps(self.row()))


if __name__ == "__main__":
    unittest.main()
