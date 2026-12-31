# openmediavault-gitplugins

Install openmediavault plugins straight from their Git repositories. Add a
plugin by its link; its package is taken from the release or built on your
system, and installed like any other plugin. New versions show up together with the normal updates.

It needs openmediavault 8 and works with every public Git server. Building
takes about 300 MB on the system disk, and 2 GB must be free for it. Ready-made
packages need neither.

> **Only add repositories whose author you trust.** A plugin has full control
> over your system and all data on it, and nobody has reviewed the plugins you
> add here. The sandbox described below protects the system from the build, not
> from the plugin once it is installed.

## Install

Log in to openmediavault 8 as root, over SSH or at its screen, and run:

```sh
wget -qO- https://raw.githubusercontent.com/haberda/openmediavault-gitplugins/main/install.sh | sh
```

[The script](install.sh) downloads the package of the latest release, checks it
and installs it with `apt`. It can be run again at any time, but does not have
to be: the plugin updates itself. You can also download the package from the
[releases](https://github.com/haberda/openmediavault-gitplugins/releases/latest)
and install it with `apt install ./openmediavault-gitplugins_*_all.deb`.

## Use

Everything is under **System > Git Plugins**.

1. **Add**: paste the link that `git clone` uses, and confirm that you trust
   the author. The repository is read at once, and refused with the reason if it
   can not work.
2. **Install**: gets the newest version and installs it. If the author
   attached a package to the release, that one is used. Otherwise it is built
   here; the first build also downloads a small Debian system, which takes about
   a minute. *Download or build only* adds the plugin to **System > Plugins** instead.

**Update** installs the newest version of the selected plugin. The **Updates** tab
lists only the installed plugins that have a newer version, and **Update all**
there installs all of them, one after the other. If one fails, the others are
still updated, and the result names both; it is also kept under *Log of the last
Update all*. A version that you went back from is left out.

Other buttons: *Check for new versions*, *Details and changes*, *Log of the
last job*, *Go back to the previous version* and *Remove from the list*,
which keeps an installed plugin.

Options of a repository:

| Option | What |
|---|---|
| Pre-releases | Also offer versions such as 1.0~beta1. Off by default |
| Always build from source | Do not use ready-made packages. Applies from the next version on |
| Network access during the build | For plugins that download something while they are built. The build can then also reach your local network |
| Branch | Follow every change of a branch instead of released versions |
| Folder | For a plugin that is not at the top of its repository |

## Updates

Every time the system updates its package lists (`apt-get update`, daily on
openmediavault, or *Check* on the Updates page), the repositories are checked in
the background. New versions of **installed** plugins are downloaded or built and then
listed under **System > Update Management** a minute or so later, and
`omv-upgrade` or `apt-get upgrade` installs them. *Update all* on the **Updates** tab
of **System > Git Plugins** does the same for the plugins of this list only.

Under *Settings* you can turn off the automatic downloads and builds, or the check. Emails
about new versions are turned on under **System > Notification**.

This plugin updates itself in the same way: its own repository is in the list
from the start. If you remove it there, it stays removed, and the plugin gets no
more updates until you add
`https://github.com/haberda/openmediavault-gitplugins` again.

A version is not built by itself if its tag suddenly points to another commit,
or if you went back from it to an older one. For a changed tag, look at the
repository and then use *Accept changed version*.

## How it works

- The newest version tag counts (`v1.2`, `1.2-3`, `v1.3_beta1`). The version
  itself is read from `debian/changelog`. Without version tags the default
  branch is used, with the date and commit added to the version.
- A ready-made package is a `.deb` file attached to the release of the version
  tag on GitHub, Gitea or Forgejo. It is used only if its name, version and
  architecture are the expected ones, it is complete, and this system has
  everything it needs. Otherwise the log says why, and the version is built
  from source. Whether the file really was made from the source can not be
  checked; use *Always build from source* if that matters to you. The list shows
  *Downloaded* or *Built here*, and *Details* the checksum.
- Packages are built by `sbuild` as the unprivileged user `omv-gitplugins`, in a
  fresh Debian of the same release with backports of debhelper. The build has
  no network and does not see your system.
- Only the package named when the repository was added is taken from a build, and
  only if its name starts with `openmediavault-`.
- Packages are offered to apt from `/var/lib/openmediavault-gitplugins/repo`.
  The last three versions are kept.

`omv-gitplugins --help` shows the commands for the shell. For a proxy or another
Debian mirror, create `/etc/default/openmediavault-gitplugins`:

```
https_proxy=http://proxy.example.org:3128
http_proxy=http://proxy.example.org:3128
GITPLUGINS_MIRROR=http://ftp.example.org/debian
GITPLUGINS_SECURITY_MIRROR=http://ftp.example.org/debian-security
```

## For plugin authors

A repository works if it has a `debian/` folder that `dpkg-buildpackage` can
build on Debian 13, and a package named `openmediavault-...`. Then:

- Tag each release with its version from `debian/changelog`, `v1.2` or `1.2`.
  Write `_` for `~`: 1.3~beta1 is `v1.3_beta1`.
- You can attach the built `.deb` to the release of the tag, with its usual name
  (`openmediavault-example_1.2_all.deb`). Users then do not have to build it. Its
  version must be the one in `debian/changelog` at the tag.
- Do not move a tag after it was published. Release a new version instead.
- List everything the build needs in `Build-Depends`, and download nothing.

## Build

```
./build.sh                                # in a container, result in dist/
python3 -m unittest discover -s tests     # unit tests
```

## License

MIT
