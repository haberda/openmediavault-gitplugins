#!/usr/bin/python3
"""Build the package of a version tag and attach it to the release of the tag.

    release-deb.py build TAG OUT      build TAG of this repository into OUT
    release-deb.py publish TAG OUT    make the release and attach OUT/*.deb

Runs as root in a fresh Debian container; see the workflow next to this file.
The same file is used in all openmediavault plugins, on Gitea and GitHub.
"""
import glob
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import urllib.error
import urllib.parse
import urllib.request

# debhelper is often needed in the version of backports.
BACKPORTS = "deb http://deb.debian.org/debian %s-backports main\n"
PIN = "Package: src:debhelper\nPin: release n=%s-backports\nPin-Priority: 990\n"


def output(*args, **kwargs):
    return subprocess.check_output(args, text=True, **kwargs).strip()


def tag_of(version):
    """git allows neither "~" nor ":" in a tag."""
    return "v" + version.replace("~", "_").replace(":", "%")


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


def build(tag, out):
    repo = output("git", "rev-parse", "--show-toplevel")
    commit = output("git", "-C", repo, "rev-parse", "--verify", "refs/tags/%s^{commit}" % tag)
    work = tempfile.mkdtemp()
    src = work + "/src"
    os.mkdir(src)
    archive = subprocess.Popen(["git", "-C", repo, "archive", commit], stdout=subprocess.PIPE)
    subprocess.check_call(["tar", "-x", "-C", src], stdin=archive.stdout)
    if archive.wait():
        sys.exit("The files of %s can not be read." % tag)

    codename = output("sh", "-c", ". /etc/os-release; echo $VERSION_CODENAME")
    write("/etc/apt/sources.list.d/backports.list", BACKPORTS % codename)
    write("/etc/apt/preferences.d/debhelper", PIN % codename)
    apt = ["apt-get", "-q", "-y", "--no-install-recommends"]
    subprocess.check_call(["apt-get", "-q", "update"])
    subprocess.check_call([*apt, "install", "build-essential"])

    version = output("dpkg-parsechangelog", "-S", "Version", cwd=src)
    if tag != tag_of(version):
        sys.exit("The tag is %s, but debian/changelog has %s. Its tag is %s."
                 % (tag, version, tag_of(version)))
    subprocess.check_call([*apt, "build-dep", "./"], cwd=src)
    subprocess.check_call(["dpkg-buildpackage", "-us", "-uc", "-b"], cwd=src)

    debs = glob.glob(work + "/*.deb")
    if not debs:
        sys.exit("The build gave no package.")
    os.makedirs(out, exist_ok=True)
    for deb in debs:
        name, built = output("dpkg-deb", "-W", "--showformat=${Package} ${Version}", deb).split()
        if built != version or not name.startswith("openmediavault-"):
            sys.exit("The build gave %s %s instead of version %s of a plugin."
                     % (name, built, version))
        subprocess.check_call(["cp", deb, out])
    # The first line names the version, the rest are the changes.
    changes = output("dpkg-parsechangelog", "-S", "Changes", cwd=src).split("\n")[1:]
    changes = "\n".join("" if x.strip() == "." else x for x in changes)
    write(out + "/notes.md", textwrap.dedent(changes).strip() + "\n")
    print("Built %s from %s:" % (tag, commit), flush=True)
    subprocess.check_call("sha256sum -- *.deb", shell=True, cwd=out)


def request(method, url, data=None, kind="application/json"):
    """The answer of the server, or None for "not found" when reading."""
    if isinstance(data, dict):
        data = json.dumps(data).encode()
    req = urllib.request.Request(url, data, method=method, headers={
        "Authorization": "token " + os.environ["TOKEN"], "Content-Type": kind,
        "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        if e.code == 404 and method == "GET":
            return None
        sys.exit("%s %s: %s %s" % (method, url, e, e.read().decode(errors="replace")[:500]))


def publish(tag, out):
    github = os.environ["GITHUB_SERVER_URL"] == "https://github.com"
    releases = "%s/repos/%s/releases" % (os.environ["GITHUB_API_URL"],
                                         os.environ["GITHUB_REPOSITORY"])
    with open(out + "/notes.md") as f:
        notes = f.read()
    release = request("GET", "%s/tags/%s" % (releases, urllib.parse.quote(tag, safe="")))
    if not release:
        # A draft that an earlier, failed run left behind.
        drafts = [x for x in request("GET", releases + "?limit=50&per_page=50") or []
                  if x["draft"] and x["tag_name"] == tag]
        release = drafts[0] if drafts else request("POST", releases, {
            "tag_name": tag, "name": tag, "body": notes, "draft": True,
            "prerelease": "_" in tag})
    # A draft until the package is there, so that nobody sees a release without.
    there = {x["name"] for x in release["assets"]}
    for deb in sorted(glob.glob(out + "/*.deb")):
        name = os.path.basename(deb)
        if github:
            name = name.replace("~", ".")       # GitHub does it anyway
        if name in there:
            # Somebody may have installed it already.
            print("%s is there already and stays as it is." % name)
            continue
        with open(deb, "rb") as f:
            data = f.read()
        url = "%s/%d/assets" % (releases, release["id"])
        if github:
            url = release["upload_url"].partition("{")[0]
        request("POST", url + "?name=" + urllib.parse.quote(name), data,
                "application/octet-stream")
        print("Attached %s." % name)
    if release["draft"]:
        release = request("PATCH", "%s/%d" % (releases, release["id"]), {
            "tag_name": tag, "draft": False, "prerelease": "_" in tag})
    print(release["html_url"])


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] not in ("build", "publish"):
        sys.exit(__doc__)
    {"build": build, "publish": publish}[sys.argv[1]](*sys.argv[2:])
