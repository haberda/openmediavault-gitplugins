# openmediavault-gitplugins

Plugin for openmediavault 8 that builds and installs other plugins from their
Git repositories. User documentation is in `README.md`.

## Working rules

- Commit tested work locally on `main`; **ask before pushing**.
- The repository is meant to become public: no private hostnames, addresses or
  email addresses in code, documentation or defaults.
- Everything that comes from a repository is untrusted until the user installs
  it. Git, `dpkg-source`, `sbuild` and every read below `build/` run as the user
  `omv-gitplugins`, never as root (`as_builder`).
- Text from a repository goes through `plain()` before the web interface shows
  it in a table, because OMV evaluates templates in it.
- Versions start with the major version of openmediavault: 8.x.y for OMV 8. Push
  `main` and the version tag together (`git push --atomic`). Without a tag users
  follow the branch and get versions such as 8.0.0+git..., which are newer than 8.0.0.
- Every user-visible change gets a line in `debian/changelog`; update
  `README.md` when behaviour changes.

## Layout

| Path | What |
|---|---|
| `usr/sbin/omv-gitplugins` | Python 3, standard library only. Does everything |
| `usr/share/openmediavault/engined/rpc/gitplugins.inc` | RPC service `GitPlugins`: the list in the configuration database, starts the tool |
| `usr/share/openmediavault/engined/module/gitplugins.inc` | Only adds the switch to System > Notification |
| `etc/apt/update-post-invoke-success.d/` | Starts `omv-gitplugins-update.service` after `apt-get update` |
| `usr/share/openmediavault/workbench/` | Pages (YAML) |
| `install.sh` | Installs the latest release from GitHub. Users run it from `main`, so a push changes it for everybody at once. Not in the package |
| `tests/test_gitplugins.py` | Unit tests |
| `tests/test_install.py` | Unit tests of `install.sh`, with programs that only pretend |
| `tests/vm/updates.sh` | Life of a small plugin on a real OMV. Only for a throwaway VM |
| `tests/vm/own-repository.sh` | The entry of this plugin in its own list, with old and new packages. Only for a throwaway VM |

Data in `/var/lib/openmediavault-gitplugins`: `repo/` (the source of apt),
`store/<uuid>/` (the last versions), `state/<uuid>.json`, `build/` (belongs to
the build user: `git/`, the Debian to build in). Logs of the last job:
`/var/log/openmediavault-gitplugins/<uuid>.log`.

## Facts the code relies on

- Jobs run in units `omv-gitplugins-job-<uuid>`, because installing a plugin
  restarts omv-engined, and closing the page must not stop a build.
- *Update all* runs in the unit `omv-gitplugins-job-all` and starts the job of
  each plugin from there, this plugin last. An automatic build of the same plugin
  has the same unit name, so it waits for that first.
- A form page loads its saved values only if its route has `editing: true`.
  Otherwise it shows the defaults, and saving overwrites the settings with them.
- A page can enable a button only by the selected rows, or if the table has any
  rows (`hasData`). That is why *Update all* is on a tab whose table lists nothing
  but the updates.
- A build can not run inside the hook of `apt-get update`: it takes too long and
  apt holds its lock. The hook starts a unit; `OMV_GITPLUGINS_REFRESH` stops the
  hook from starting it again when the tool refreshes its own source.
- OMV pins local package folders to 995, so a package here wins over other
  sources, but is never a downgrade by itself. That is why the name of the
  package is stored when the repository is added.
- GitHub, Gitea and Forgejo describe a release at `repos/O/R/releases/tags/TAG`
  and serve its files at `O/R/releases/download/TAG/NAME`. The address of a file
  is made from the link of the user, never taken from the answer. GitHub writes
  `.` for `~` in file names, so only the contents tell the version.
- A download never makes a version fail: any problem leads to a build. It is not
  repeated for a version that is here already, so a file that is replaced later
  is not picked up by itself.
- `postinst` adds this repository to the list once and remembers that in
  `.own-repository-added` in the data folder. A version check would not do: going
  back to an older version and updating again would bring a removed entry back.
- This plugin is also built and installed by itself. What the unit tests need
  has to be in `Build-Depends`, because the clean Debian has nothing else;
  `build.sh` does not show what is missing. A job goes on while the package below
  it is replaced: it runs in its own unit, and Python has read the whole tool.
- `/tmp` is a small tmpfs on OMV. sbuild unpacks a whole Debian, so `TMPDIR`
  points to the system disk.
- debhelper compat 14 exists only in backports; the Debian to build in has it.
- `dpkg-source` refuses a version like 1.2-1 without an upstream archive. Plugins
  rarely notice, as they are built with `dpkg-buildpackage -b`. `export_source`
  makes one.
- The settings have a node and data model of their own
  (`services/gitplugins/settings`). OMV can not save an object that also
  contains the list: with exactly one repository in it, it takes the list for
  a single object and refuses.
- In YAML, `_("a: b")` without quotes around it is an error, because of the
  colon. OMV then shows none of the plugin's pages.

## Test and build

```
./build.sh                      # unit tests, package and lintian in a container; dist/
```

The unit tests do not prove that a page or a build works. Before a release,
install the package in a throwaway VM with the current and the newest
openmediavault, `touch /etc/omv-gitplugins-testvm`, and run
`tests/vm/updates.sh 1`, `2` and `3` (each in a VM of its own, about 90 seconds).
Add a copy of this repository with the new version tag to the list of the version
before, and let it update itself. Then try the buttons of the pages in a browser, and purge and install again.

## Package of a release

Pushing a version tag builds the `.deb` in a clean Debian and attaches it to
the release of the tag (`.github/workflows/release.yml`, `.github/release-deb.py`).
The tag has to match `debian/changelog`, with `_` for `~`; those versions
become pre-releases. For a tag without a package, run the workflow by hand on
`main` with the name of the tag. `release-deb.py` is the same file in all
plugins, so change it in all of them.
